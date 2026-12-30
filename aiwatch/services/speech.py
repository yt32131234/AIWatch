"""语音播报：SAPI 独立工作线程 + 1 秒合并窗。

为什么单开线程：SpVoice.Speak 在调用线程同步播放，主线程冻结会让托盘/HTTP 卡死；
且 COM 对象必须在使用它的线程里 Dispatch。
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any

from ..core.config import SpeechConfig
from ..core.constants import SPEECH_MERGE_WINDOW_S, SPEECH_TEXT_MULTI

log = logging.getLogger(__name__)

_STOP = object()


def list_voices_static() -> list[str]:
    """枚举系统语音（无实例也可调用，独立初始化 COM）。"""
    try:
        pythoncom = __import__("pythoncom")
        pythoncom.CoInitialize()
        try:
            client = __import__("win32com.client", fromlist=["Dispatch"])
            voice = client.Dispatch("SAPI.SpVoice")
            return [token.GetDescription() for token in voice.GetVoices()]
        finally:
            pythoncom.CoUninitialize()
    except Exception as exc:  # noqa: BLE001 - 环境缺失时返回空列表
        log.info("枚举语音失败: %s", exc)
        return []


def _speech_config(config: Any) -> SpeechConfig:
    """兼容传入整份 Config 或单独的 SpeechConfig。"""
    return getattr(config, "speech", config)


class SpeechService:
    def __init__(self, config: Any) -> None:
        self._config = _speech_config(config)
        self._queue: queue.Queue[Any] = queue.Queue(maxsize=32)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._voice: Any = None
        self._last_error = ""
        self.last_fallback = False

    # ------------------------------------------------------------ 生命周期
    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="SpeechWorker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._queue.put_nowait(_STOP)
        except queue.Full:
            pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    @property
    def ready(self) -> bool:
        return self._ready.is_set()

    @property
    def last_error(self) -> str:
        return self._last_error

    # ------------------------------------------------------------ 对外
    def speak(self, text: str) -> None:
        text = (text or "").strip()
        if not text or not self._config.enabled:
            return
        try:
            self._queue.put_nowait(text)
        except queue.Full:
            log.debug("语音队列已满，丢弃: %s", text[:40])

    def voices(self) -> list[str]:
        """列出系统可用语音（需在 CLI/UI 线程调用，独立 Dispatch）。"""
        return list_voices_static()

    @staticmethod
    def list_voices() -> list[str]:
        return list_voices_static()

    def apply_config(self, config: Any) -> None:
        self._config = _speech_config(config)
        if self._ready.is_set():
            try:
                self._queue.put_nowait("__refresh__")
            except queue.Full:
                pass

    def shutdown(self) -> None:
        self.stop()

    # ------------------------------------------------------------ 工作线程
    def _run(self) -> None:
        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
        except Exception as exc:  # noqa: BLE001
            self._last_error = f"初始化 SAPI 失败: {exc}"
            log.error(self._last_error)
            self._beep_fallback()
            return
        try:
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            self._voice = voice
            self._apply_voice(voice)
            self._ready.set()
            log.info("语音服务就绪（%s）", self._config.voice)
            while not self._stop.is_set():
                item = self._queue.get()
                if item is _STOP:
                    break
                if item == "__refresh__":
                    self._apply_voice(voice)
                    continue
                batch = [str(item)]
                deadline = time.monotonic() + SPEECH_MERGE_WINDOW_S
                while time.monotonic() < deadline:
                    try:
                        extra = self._queue.get(timeout=max(0.01, deadline - time.monotonic()))
                    except queue.Empty:
                        break
                    if extra is _STOP:
                        self._stop.set()
                        break
                    if extra == "__refresh__":
                        self._apply_voice(voice)
                        continue
                    batch.append(str(extra))
                text = batch[0] if len(batch) == 1 else SPEECH_TEXT_MULTI.format(n=len(batch))
                self._speak(voice, text)
        except Exception as exc:  # noqa: BLE001 - 工作线程不允许崩掉进程
            self._last_error = f"语音线程异常: {exc}"
            log.error(self._last_error, exc_info=True)
            self._beep_fallback()
        finally:
            try:
                import pythoncom

                self._voice = None
                pythoncom.CoUninitialize()
            except Exception:  # noqa: BLE001
                pass

    def _apply_voice(self, voice: Any) -> None:
        try:
            wanted = (self._config.voice or "").strip().lower()
            if wanted:
                for token in voice.GetVoices():
                    if wanted in token.GetDescription().lower():
                        voice.Voice = token
                        break
            voice.Rate = int(self._config.rate)
            voice.Volume = int(self._config.volume)
        except Exception as exc:  # noqa: BLE001
            log.warning("应用语音设置失败: %s", exc)

    def _speak(self, voice: Any, text: str) -> None:
        try:
            log.info("语音播报: %s", text)
            voice.Speak(text)
        except Exception as exc:  # noqa: BLE001
            self._last_error = f"播报失败: {exc}"
            log.error(self._last_error)
            self._beep_fallback()

    def _beep_fallback(self) -> None:
        """SAPI/音频设备失败时用系统提示音兜底，并在状态里明确标记降级。"""
        self.last_fallback = True
        try:
            import winsound

            winsound.MessageBeep(winsound.MB_ICONASTERISK)
            log.warning("语音播报已降级为系统提示音: %s", self._last_error or "SAPI 不可用")
        except Exception as exc:  # noqa: BLE001
            log.error("提示音兜底也失败: %s", exc)

    def probe_speak(self, text: str, timeout_s: float = 8.0) -> dict[str, Any]:
        """同步试听：返回真实 SAPI 结果；失败时响系统提示音并说明降级。"""
        text = (text or "").strip() or "AI 任务已完成，等待下一条指令。"
        outcome: dict[str, Any] = {"ok": False, "fallback": False, "error": ""}

        def work() -> None:
            try:
                import pythoncom
                import win32com.client

                pythoncom.CoInitialize()
                try:
                    voice = win32com.client.Dispatch("SAPI.SpVoice")
                    cfg = self._config
                    wanted = (cfg.voice or "").strip().lower()
                    if wanted:
                        for token in voice.GetVoices():
                            if wanted in token.GetDescription().lower():
                                voice.Voice = token
                                break
                    voice.Rate = int(cfg.rate)
                    voice.Volume = int(cfg.volume)
                    voice.Speak(text)
                    outcome["ok"] = True
                finally:
                    pythoncom.CoUninitialize()
            except Exception as exc:  # noqa: BLE001
                outcome["error"] = str(exc)

        thread = threading.Thread(target=work, name="SpeechProbe", daemon=True)
        thread.start()
        thread.join(timeout_s)
        if thread.is_alive():
            outcome["error"] = "语音试听超时（音频设备可能被占用或无声卡）"
        if not outcome["ok"]:
            self._last_error = outcome["error"] or "语音播报失败"
            self._beep_fallback()
            outcome["fallback"] = True
        return outcome
