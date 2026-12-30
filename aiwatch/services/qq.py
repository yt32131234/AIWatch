"""QQ 通知：双通道（OneBot v11 / QQ 官方机器人）+ 发送队列。

通道选择：
1. OneBot（本机 SnowLuma/NapCat 一类协议端，`POST /send_private_msg`），零申请、即开即用；
2. 官方机器人（AppID/AppSecret → access_token → `/v2/groups|users/{id}/messages`）。

失败重试 3 次（1/2/4 秒退避），仍失败只记日志并由 UI 展示最近错误，不阻塞主流程。
"""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from ..core.config import QQConfig
from ..core.constants import (
    QQ_OFFICIAL_API_BASE,
    QQ_OFFICIAL_TOKEN_AHEAD_S,
    QQ_OFFICIAL_TOKEN_URL,
    QQ_SEND_RETRY_DELAYS,
)
from . import secrets

log = logging.getLogger(__name__)

_TIMEOUT = 5.0
_SNOWLUMA_DIR = Path(os.environ.get("SNOWLUMA_HOME", r"C:\Aurabot\snowluma"))


@dataclass(frozen=True, slots=True)
class QQSendResult:
    ok: bool
    channel: str
    detail: str = ""


def detect_snowluma() -> dict[str, Any] | None:
    """读取本机 SnowLuma 的 OneBot HTTP 配置，用于一键填充。"""
    config_dir = _SNOWLUMA_DIR / "config"
    if not config_dir.is_dir():
        return None
    for path in sorted(config_dir.glob("onebot_*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        servers = ((payload.get("networks") or {}).get("httpServers") or [])
        for server in servers:
            host = str(server.get("host") or "127.0.0.1")
            port = int(server.get("port") or 3000)
            token = str(server.get("accessToken") or "")
            uin = path.stem.replace("onebot_", "")
            return {
                "base_url": f"http://{host}:{port}",
                "port": port,
                "access_token": token,
                "bot_qq": uin,
                "config_path": str(path),
            }
    return None


def _qq_config(config: Any) -> QQConfig:
    """兼容传入整份 Config 或单独的 QQConfig。"""
    if hasattr(config, "qq"):
        return config.qq
    return config


class QQNotifier:
    def __init__(self, config: Any) -> None:
        self._config = _qq_config(config)
        self._queue: queue.Queue[str] = queue.Queue(maxsize=32)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._token = ""
        self._token_expire_at = 0.0
        self._last: QQSendResult | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------ 生命周期
    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="QQWorker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._queue.put_nowait("")
        except queue.Full:
            pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def notify(self, text: str) -> None:
        if not self._config.enabled:
            return
        text = (text or "").strip()
        if not text:
            return
        try:
            self._queue.put_nowait(text)
        except queue.Full:
            log.debug("QQ 队列已满，丢弃一条通知")

    @property
    def last_result(self) -> QQSendResult | None:
        with self._lock:
            return self._last

    def apply_config(self, config: Any) -> None:
        self._config = _qq_config(config)
        self._token = ""
        self._token_expire_at = 0.0

    def configured(self) -> bool:
        onebot = self._config.onebot
        official = self._config.official
        onebot_ok = bool(onebot.base_url and onebot.target_qq)
        official_ok = bool(official.app_id and official.app_secret and official.target_id)
        return onebot_ok or official_ok

    # ------------------------------------------------------------ 发送
    def send_now(self, text: str) -> QQSendResult:
        """同步发送一次（供「测试通道」按钮使用）。"""
        return self._send(text)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                text = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if not text:
                continue
            result = self._send(text)
            with self._lock:
                self._last = result
            if not result.ok:
                log.warning("QQ 通知失败(%s): %s", result.channel, result.detail)

    def _send(self, text: str) -> QQSendResult:
        onebot = self._config.onebot
        if onebot.enabled:
            result = self._send_onebot(text)
            if result.ok:
                return result
            log.info("OneBot 发送失败，尝试官方通道: %s", result.detail)
            official_result = result
        else:
            official_result = QQSendResult(False, "none", "OneBot 未启用")

        if self._config.official.enabled:
            result = self._send_official(text)
            if result.ok:
                return result
            return result
        return official_result

    # ------------------------------------------------------------ OneBot
    def _send_onebot(self, text: str) -> QQSendResult:
        cfg = self._config.onebot
        base = cfg.base_url.rstrip("/")
        if not base or not cfg.target_qq:
            return QQSendResult(False, "onebot", "未配置 base_url 或目标 QQ")
        action = "send_group_msg" if cfg.target_type == "group" else "send_private_msg"
        key = "group_id" if cfg.target_type == "group" else "user_id"
        body = {key: int(cfg.target_qq) if cfg.target_qq.isdigit() else cfg.target_qq, "message": [{"type": "text", "data": {"text": text}}]}
        headers = {"Content-Type": "application/json"}
        if cfg.access_token:
            headers["Authorization"] = f"Bearer {cfg.access_token}"
        detail = ""
        for attempt, delay in enumerate((0.0, *QQ_SEND_RETRY_DELAYS)):
            if delay:
                time.sleep(delay)
            try:
                response = requests.post(f"{base}/{action}", json=body, headers=headers, timeout=_TIMEOUT)
                if response.status_code < 400:
                    payload = response.json()
                    if payload.get("status") in ("ok", "async", None) or payload.get("retcode") == 0:
                        return QQSendResult(True, "onebot", f"HTTP {response.status_code}")
                    detail = f"retcode={payload.get('retcode')} {payload.get('message') or payload.get('wording') or ''}"
                else:
                    detail = f"HTTP {response.status_code}: {response.text[:120]}"
            except (requests.RequestException, ValueError) as exc:
                detail = f"{type(exc).__name__}: {exc}"
            log.debug("OneBot 第 %d 次发送失败: %s", attempt + 1, detail)
        return QQSendResult(False, "onebot", detail or "未知错误")

    # ------------------------------------------------------------ 官方机器人
    def _official_token(self) -> str:
        official = self._config.official
        now = time.time()
        if self._token and now < self._token_expire_at - QQ_OFFICIAL_TOKEN_AHEAD_S:
            return self._token
        secret = secrets.unprotect(official.app_secret)
        if not secret:
            raise RuntimeError("AppSecret 解密为空，请在设置里重新填写")
        response = requests.post(
            QQ_OFFICIAL_TOKEN_URL,
            json={"appId": official.app_id, "clientSecret": secret},
            timeout=_TIMEOUT,
        )
        if response.status_code >= 400:
            raise RuntimeError(f"获取 access_token 失败 HTTP {response.status_code}: {response.text[:120]}")
        payload = response.json()
        token = str(payload.get("access_token") or "")
        if not token:
            raise RuntimeError(f"access_token 响应异常: {payload}")
        expires_in = float(payload.get("expires_in") or 7200)
        self._token = token
        self._token_expire_at = now + expires_in
        return token

    def _send_official(self, text: str) -> QQSendResult:
        official = self._config.official
        if not (official.app_id and official.app_secret and official.target_id):
            return QQSendResult(False, "official", "官方通道未配置完整")
        path = "groups" if official.target_type == "group" else "users"
        detail = ""
        for attempt, delay in enumerate((0.0, *QQ_SEND_RETRY_DELAYS)):
            if delay:
                time.sleep(delay)
            try:
                token = self._official_token()
                response = requests.post(
                    f"{QQ_OFFICIAL_API_BASE}/v2/{path}/{official.target_id}/messages",
                    json={"content": text, "msg_type": 0},
                    headers={"Authorization": f"QQBot {token}", "Content-Type": "application/json"},
                    timeout=_TIMEOUT,
                )
                if response.status_code < 400:
                    return QQSendResult(True, "official", f"HTTP {response.status_code}")
                detail = f"HTTP {response.status_code}: {response.text[:160]}"
                if response.status_code in (401, 403):
                    self._token = ""  # token 失效，下一轮重取
            except (requests.RequestException, RuntimeError, ValueError) as exc:
                detail = f"{type(exc).__name__}: {exc}"
            log.debug("官方通道第 %d 次发送失败: %s", attempt + 1, detail)
        return QQSendResult(False, "official", detail or "未知错误")
