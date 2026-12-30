"""动作执行器：把 ActionPlan 落成真实的窗口/语音/QQ 动作。

失败策略：单个动作失败只记日志并降低该动作的「已完成」标记，绝不让异常冒到事件线程。
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable, Iterable, Sequence

from .core.config import Config
from .core.layout import columns, fit_count
from .core.models import ActionPlan, Rect, WindowInfo
from .services import placement, windows as win_svc
from .services.apps import EntertainmentManager
from .services.speech import SpeechService
from .services.store import Store
from .services.qq import QQNotifier

log = logging.getLogger(__name__)

WindowResolver = Callable[[str], WindowInfo | None]


class Controller:
    def __init__(
        self,
        config: Config,
        store: Store,
        entertainment: EntertainmentManager,
        speech: SpeechService,
        qq: QQNotifier,
        resolve_window: WindowResolver,
        hud: Callable[[str, str], None] | None = None,
        on_action: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.config = config
        self.store = store
        self.entertainment = entertainment
        self.speech = speech
        self.qq = qq
        self.resolve_window = resolve_window
        self._hud = hud
        self._on_action = on_action
        self._last_focus_at = 0.0
        self._before_agents: list[dict[str, Any]] = []

    # ------------------------------------------------------------ 对外
    def execute(self, plan: ActionPlan, agent_order: Sequence[str], done_count: int, summary: str = "") -> dict[str, Any]:
        """执行一次动作计划，返回可展示的结构化结果。"""
        report: dict[str, Any] = {"actions": [], "errors": []}
        agent_windows = self._collect_windows(agent_order)
        log.info(
            "执行动作: plan=%s agents=%s windows=%d",
            plan.reason,
            ",".join(agent_order) or "-",
            len(agent_windows),
        )

        if plan.minimize_apps:
            report["actions"].append(
                self._minimize_entertainment(report, exclude_hwnds={w.hwnd for w in agent_windows})
            )

        if plan.layout and agent_windows:
            # 每个窗口只记「第一次被分屏前」的位置：后面再分屏不能覆盖，否则放回的是中间态
            known = {int(record.get("hwnd") or 0) for record in self._before_agents}
            self._before_agents.extend(
                record for record in placement.snapshot(agent_windows) if int(record.get("hwnd") or 0) not in known
            )

        if plan.layout:
            report["actions"].append(self._layout(agent_windows, report))

        if plan.focus_agents:
            if agent_windows:
                report["actions"].append(self._focus(agent_windows, report))
            else:
                report["actions"].append("focus:none")
                report["errors"].append("未定位到智能体窗口：到「设置 → 智能体」用 --probe-agents 核对进程名")

        if plan.show_hud and self._hud is not None:
            focus_results = report.get("focus_results") or []
            if plan.reason == "test_notification":
                ok_count = sum(1 for item in focus_results if item.get("restored"))
                primary_ok = bool(focus_results) and bool(focus_results[0].get("focused"))
                passed = bool(focus_results) and ok_count == len(focus_results) and primary_ok
                text = f"联动测试{'通过' if passed else '未通过'}：恢复了 {ok_count}/{len(agent_windows)} 个智能体窗口，主窗口置前={primary_ok}"
            else:
                text = self._hud_text(plan, done_count)
            try:
                self._hud(text, plan.HUD_level)
                report["actions"].append("hud")
            except Exception as exc:  # noqa: BLE001
                report["errors"].append(f"横幅失败: {exc}")

        if plan.speak_text:
            focus_results = report.get("focus_results") or []
            failed_focus = bool(focus_results) and not any(item.get("focused") for item in focus_results)
            text = "AI 任务已完成，但智能体窗口未能置前，请打开 AIWatch 查看。" if failed_focus else plan.speak_text
            self.speech.speak(text)
            report["actions"].append("speech")

        if plan.notify_qq:
            message = self._qq_text(plan, done_count, summary)
            if self.qq.configured():
                self.qq.notify(message)
                report["actions"].append("qq")
            else:
                report["errors"].append("QQ 通道未配置")

        if self._on_action is not None:
            try:
                self._on_action(report)
            except Exception:  # noqa: BLE001
                pass
        return report

    def restore_previous(self) -> int:
        """把智能体窗口放回分屏前的位置，并放回被收起的娱乐 App。"""
        restored = 0
        if self._before_agents:
            restored += placement.restore_snapshot(self._before_agents)
            self._before_agents = []
        restored += self.entertainment.restore_last()
        return restored

    # ------------------------------------------------------------ 各动作
    def _collect_windows(self, agent_order: Sequence[str]) -> list[WindowInfo]:
        found: list[WindowInfo] = []
        seen: set[int] = set()
        for agent_id in agent_order:
            window = self.resolve_window(agent_id)
            if window is None or window.hwnd in seen:
                continue
            if not win_svc.exists(window.hwnd):
                continue
            seen.add(window.hwnd)
            found.append(window)
        return found

    def _minimize_entertainment(self, report: dict[str, Any], *, exclude_hwnds: set[int] | None = None) -> str:
        try:
            presets = self.config.selected_apps()
            if not presets:
                return "minimize:skipped(未选择娱乐 App)"
            result = self.entertainment.minimize_all(presets, exclude_hwnds=exclude_hwnds)
            report["minimized_count"] = int(result.get("minimized", 0) or 0)
            records = result.get("records") or []
            if records and self.config.behavior.restore_previous:
                self.store.save_recovery({"windows": records, "ts": time.time()})
            return f"minimize:{result.get('minimized', 0)}/{result.get('targets', 0)}"
        except Exception as exc:  # noqa: BLE001
            log.exception("收起娱乐窗口失败")
            report["errors"].append(f"收起娱乐窗口失败: {exc}")
            return "minimize:error"

    def _layout(self, agent_windows: list[WindowInfo], report: dict[str, Any]) -> str:
        if not agent_windows:
            return "layout:no-window"
        try:
            work = win_svc.work_area()
            cap = min(self.config.behavior.max_split, len(agent_windows))
            count = fit_count(work, cap, self.config.behavior.min_column_width)
            chosen = agent_windows[:count]
            rects = columns(work, count)
            for window, rect in zip(chosen, rects):
                result = placement.move_to(window.hwnd, rect)
                if not result.ok:
                    report["errors"].append(f"摆位失败 {window.exe_name}: {result.detail}")
            log.info("分屏完成: %d 栏 %s", count, [r.as_tuple() for r in rects])

            # 超出的窗口（比栏位多）不去挤已有分屏：放回它原来的位置，保持“不参与分屏”
            extra = agent_windows[count:]
            if extra:
                origin = {int(r["hwnd"]): r for r in self._before_agents if r.get("hwnd")}
                for window in extra:
                    record = origin.get(int(window.hwnd))
                    rect = record.get("rect") if record else None
                    if rect:
                        placement.move_to(window.hwnd, Rect.from_tuple(tuple(int(v) for v in rect)))
            return f"layout:{count}"
        except Exception as exc:  # noqa: BLE001
            log.exception("分屏失败")
            report["errors"].append(f"分屏失败: {exc}")
            return "layout:error"

    def _focus(self, agent_windows: list[WindowInfo], report: dict[str, Any]) -> str:
        target = agent_windows[0]  # agent_order 已把本次触发的智能体放在首位
        try:
            results: list[dict[str, Any]] = []
            for index, window in enumerate(agent_windows):
                if index == 0:
                    result = win_svc.ensure_restored_and_focused(window.hwnd, timeout_ms=2400, stable_ms=320)
                else:
                    # 其余分屏窗口只恢复可见，不抢主窗口的前台焦点
                    passive = win_svc.ensure_restored_and_focused(
                        window.hwnd, timeout_ms=700, stable_ms=60, allow_activation=False
                    )
                    result = win_svc.FocusResult(
                        hwnd=window.hwnd,
                        restored=passive.restored,
                        focused=False,
                        foreground_hwnd=passive.foreground_hwnd,
                        detail="passive_restored" if passive.restored else passive.detail,
                    )
                results.append(
                    {
                        "hwnd": result.hwnd,
                        "agent_id": "",
                        "restored": result.restored,
                        "focused": result.focused,
                        "detail": result.detail,
                        "foreground_hwnd": result.foreground_hwnd,
                    }
                )
                if index == 0 and not result.restored:
                    report["errors"].append(f"智能体窗口恢复失败: {result.detail}")
                elif index == 0 and not result.focused:
                    report["errors"].append(f"智能体窗口已恢复但未置前: {result.detail}")
            report["focus_results"] = results
            if results and results[0]["focused"]:
                self._last_focus_at = time.monotonic()
                return f"focus:ok({sum(1 for r in results if r['restored'])}/{len(results)} restored)"
            if results and results[0]["restored"]:
                win_svc.flash_taskbar(target.hwnd)
                return "focus:restored_not_foreground"
            return "focus:restore_failed"
        except Exception as exc:  # noqa: BLE001
            report["errors"].append(f"切前台异常: {exc}")
            return "focus:error"

    # ------------------------------------------------------------ 文案
    @staticmethod
    def _hud_text(plan: ActionPlan, done_count: int) -> str:
        if plan.HUD_level == "alert":
            if done_count <= 1:
                return "AI 任务已完成，等待下一条指令"
            return f"{done_count} 个 AI 任务已完成，等待下一条指令"
        return "AI 可能已完成，按 Ctrl+Alt+F9 确认"

    def _qq_text(self, plan: ActionPlan, done_count: int, summary: str) -> str:
        from .core.constants import QQ_TEXT_SINGLE, QQ_TEXT_SUMMARY

        if summary:
            return QQ_TEXT_SUMMARY.format(agent=plan.agent_ids[0] if plan.agent_ids else "AI", summary=summary[:200])
        return QQ_TEXT_SINGLE.format(agent=plan.agent_ids[0] if plan.agent_ids else "AI")
