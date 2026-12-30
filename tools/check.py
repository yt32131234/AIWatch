"""验收脚本（M0/M2/M3/M5/M6）。

原则：每个子命令都真做一遍再断言，失败返回非 0。
    python tools/check.py env
    python tools/check.py loopback
    python tools/check.py windows --fixture
    python tools/check.py resilience
    python tools/check.py release
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import time as _time
import zipfile
from pathlib import Path
from typing import Any
from urllib import error, request

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".work"
sys.path.insert(0, str(ROOT))


def _say(kind: str, message: str) -> None:
    print(f"{kind} {message}", flush=True)


def _fail(message: str) -> int:
    _say("FAIL", message)
    return 1


def _prepare(name: str) -> Path:
    WORK.mkdir(parents=True, exist_ok=True)
    home = WORK / name
    if home.exists():
        shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True, exist_ok=True)
    os.environ["AIWATCH_HOME"] = str(home)
    return home


# ---------------------------------------------------------------- env
def cmd_env(args: list[str]) -> int:
    import platform

    _say("ENV", f"Python={platform.python_version()} {'x64' if struct.calcsize('P') == 8 else 'x86'}")
    _say("ENV", f"OS={platform.platform()}")

    problems: list[str] = []
    for name in ("win32api", "win32gui", "PIL", "pystray", "uiautomation", "PyInstaller"):
        try:
            __import__(name)
            _say("ENV", f"package {name}=OK")
        except Exception as exc:  # noqa: BLE001
            level = "WARN" if name in ("pystray", "uiautomation", "PyInstaller") else "FAIL"
            _say(level, f"package {name}={type(exc).__name__}")
            if level == "FAIL":
                problems.append(name)

    from aiwatch.services import windows as win_svc

    work = win_svc.work_area()
    _say("ENV", f"rcWork=({work.left},{work.top},{work.width}x{work.height})")
    if work.width < 800 or work.height < 600:
        problems.append("工作区太小")

    from aiwatch.services import zcode_hook

    _say("ENV", f"node={zcode_hook.find_node() or 'MISSING'}")
    iscc = _find_iscc()
    _say("ENV", f"ISCC={iscc or 'MISSING'}")
    if not zcode_hook.find_node():
        problems.append("缺 node.exe")

    try:
        from aiwatch.services import speech

        voices = speech.list_voices_static()
        _say("ENV", f"voices={len(voices)} {voices[:3]}")
        if not voices:
            _say("WARN", "SAPI 没有可用语音")
    except Exception as exc:  # noqa: BLE001
        _say("WARN", f"SAPI 枚举失败（沙箱内正常，真实桌面复测）：{type(exc).__name__}: {exc}")

    from aiwatch.services import uia

    _say("ENV", f"uia={uia.info()}")
    if problems:
        return _fail("环境缺项: " + ", ".join(problems))
    _say("OK", "ENV PASS")
    return 0


def _find_iscc() -> str:
    candidates = [
        r"C:\Program Files\Inno Setup 7\ISCC.exe",
        r"C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    ]
    found = shutil.which("ISCC.exe")
    if found:
        return found
    for item in candidates:
        if Path(item).exists():
            return item
    return ""


# ---------------------------------------------------------------- loopback
def cmd_loopback(args: list[str]) -> int:
    home = _prepare("loopback")
    from aiwatch.core.config import load as load_config, save as save_config
    from aiwatch.runtime import Runtime
    from aiwatch.services.paths import resolve
    from aiwatch.services.store import Store

    paths = resolve()
    paths.ensure()
    cfg = load_config(paths.root)
    cfg.signal.weak_requires_confirm = False
    save_config(cfg, paths.root)
    cfg = load_config(paths.root)
    token = cfg.signal.token
    if not token:
        return _fail("配置里没有 token")

    store = Store(paths.db).open()
    runtime = Runtime(cfg, paths, store, hud=lambda *a, **k: None)
    if not runtime.start():
        store.close()
        return _fail("端点没起来")

    url = f"http://127.0.0.1:{runtime.http.port}/event"
    body = json.dumps(
        {"source": "hook", "agent_id": "zcode", "kind": "done", "session_id": "loop-sess", "summary": "loopback"},
        ensure_ascii=False,
    ).encode()

    def post(auth: str) -> int:
        req = request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "Authorization": auth},
        )
        try:
            with request.urlopen(req, timeout=5) as resp:
                return resp.status
        except error.HTTPError as exc:
            return exc.code

    try:
        codes = [post("Bearer wrong"), post(f"Bearer {token}"), post(f"Bearer {token}")]
        _say("LOOPBACK", f"codes={codes}")
        time.sleep(0.6)
        snap = runtime.snapshot()
        sessions = snap.get("sessions") or []
        _say("LOOPBACK", f"sessions={len(sessions)} done_count={snap.get('done_count')}")
        if codes[0] != 401:
            return _fail(f"坏 token 返回 {codes[0]}，期望 401")
        if codes[1] != 202 or codes[2] != 202:
            return _fail(f"好 token 返回 {codes[1:]}, 期望 202/202")
        if len(sessions) != 1:
            return _fail(f"重复事件被拆成 {len(sessions)} 个会话")
        rows = store.recent_events(limit=20)
        done_rows = [r for r in rows if r.get("kind") == "done" and r.get("session_id") == "loop-sess"]
        _say("LOOPBACK", f"done_events={len(done_rows)}")
        if len(done_rows) > 2:
            return _fail("数据库里出现了多余的完成记录")
        _say("OK", "LOOPBACK PASS")
        return 0
    finally:
        runtime.stop()
        store.close()


# ---------------------------------------------------------------- windows
def _tk_window(root: Any, title: str, x: int, y: int, w: int = 640, h: int = 420) -> Any:
    import tkinter as tk

    win = tk.Toplevel(root)
    win.title(title)
    win.geometry(f"{w}x{h}+{x}+{y}")
    tk.Label(win, text=title, font=("Segoe UI", 18)).pack(expand=True)
    win.update_idletasks()
    win.update()
    return win


def cmd_windows(args: list[str]) -> int:
    fixture = "--fixture" in args or True  # 目前只有 fixture 这一种做法
    home = _prepare("windows")
    if not fixture:
        return _fail("只支持 --fixture")
    import tkinter as tk

    from aiwatch.core.config import AgentConfig, AppPreset, load as load_config, save as save_config
    from aiwatch.core.layout import columns
    from aiwatch.core.models import TaskEvent
    from aiwatch.runtime import Runtime
    from aiwatch.services import windows as win_svc
    from aiwatch.services.paths import resolve
    from aiwatch.services.store import Store

    paths = resolve()
    paths.ensure()
    cfg = load_config(paths.root)
    cfg.agents = [
        AgentConfig(id="trae", name="TRAE", exe="python.exe", process=["python.exe"], title_re="TRAE-FIX"),
        AgentConfig(id="zcode", name="ZCode", exe="python.exe", process=["python.exe"], title_re="ZCODE-FIX"),
        AgentConfig(id="dsh", name="DSH", exe="python.exe", process=["python.exe"], title_re="DSH-FIX"),
    ]
    cfg.apps = [AppPreset(id="fake", name="假娱乐窗", selected=True, process=["python.exe"], title_re="FAKE-ENT")]
    cfg.behavior.restore_previous = True
    cfg.behavior.focus_on_complete = False
    cfg.signal.weak_requires_confirm = False
    save_config(cfg, paths.root)
    cfg = load_config(paths.root)

    root = tk.Tk()
    root.withdraw()
    ents = [
        _tk_window(root, "TRAE-FIX", 40, 60),
        _tk_window(root, "ZCODE-FIX", 40, 520),
        _tk_window(root, "DSH-FIX", 40, 980),
        _tk_window(root, "FAKE-ENT", 1200, 60),
    ]
    root.update()

    store = Store(paths.db).open()
    runtime = Runtime(cfg, paths, store, hud=lambda *a, **k: None)
    problems: list[str] = []
    try:
        before = {win.title(): win_svc.window_rect(_hwnd(win)) for win in ents}
        _say("WINDOWS", f"fixture hwnds={[ _hwnd(w) for w in ents ]}")

        work = win_svc.work_area()
        for agent in cfg.agents:
            runtime.handle(
                TaskEvent(source="manual", agent_id=agent.id, kind="done", session_id=f"win-{agent.id}", summary="fixture")
            )
            time.sleep(0.35)
            root.update()

        cols = columns(work, min(len(cfg.agents), cfg.behavior.max_split))
        got = []
        for agent in cfg.agents:
            window = runtime.resolve_window(agent.id)
            if window is None:
                problems.append(f"{agent.id} 找不到窗口")
                continue
            rect = win_svc.window_rect(window.hwnd)
            if rect is None:
                problems.append(f"{agent.id} rect 取不到")
                continue
            got.append(rect)
            _say("WINDOWS", f"{agent.id} rect=({rect.left},{rect.top},{rect.width}x{rect.height})")

        # 三个槽位必须被铺满、互不重叠、宽度一致（分配顺序不参与判定）
        if len(got) == len(cols):
            want_lefts = sorted(c.left for c in cols)
            got_lefts = sorted(r.left for r in got)
            _say("WINDOWS", f"lefts got={got_lefts} want={want_lefts}")
            if got_lefts != want_lefts:
                problems.append(f"槽位不匹配 got={got_lefts} want={want_lefts}")
            widths = [c.width for c in cols]
            for rect in got:
                if rect.width < min(widths) - 2:
                    problems.append(f"窗口宽度 {rect.width} < 最小列宽 {min(widths)}")
                if rect.top != work.top or rect.bottom != work.bottom:
                    problems.append(f"窗口未铺满高度: {rect}")
            for i in range(len(got)):
                for j in range(i + 1, len(got)):
                    a, b = got[i], got[j]
                    if a.left < b.right and b.left < a.right:
                        problems.append(f"窗口重叠 {a} / {b}")

        ent_result = runtime.entertainment.last_result()
        _say("WINDOWS", f"entertainment={ent_result}")
        pending = runtime.entertainment.pending_records()
        if not any(r.get("title") == "FAKE-ENT" for r in pending):
            problems.append(f"收起记录里没有 FAKE-ENT: {pending}")

        restored = runtime.restore_previous()
        _say("WINDOWS", f"restored={restored}")
        time.sleep(0.5)
        root.update()
        for win in ents[:3]:
            rect = win_svc.window_rect(_hwnd(win))
            orig = before[win.title()]
            if rect is None or orig is None:
                problems.append(f"{win.title()} 恢复后取不到 rect")
                continue
            if abs(rect.left - orig.left) > 2 or abs(rect.top - orig.top) > 2:
                problems.append(f"{win.title()} 恢复位置偏移")
        ent_rect = win_svc.window_rect(_hwnd(ents[3]))
        orig_ent = before["FAKE-ENT"]
        if ent_rect is None or orig_ent is None:
            problems.append("娱乐窗恢复后取不到 rect")
        else:
            _say("WINDOWS", f"ent restored rect=({ent_rect.left},{ent_rect.top}) orig=({orig_ent.left},{orig_ent.top})")
            if abs(ent_rect.left - orig_ent.left) > 2 or abs(ent_rect.top - orig_ent.top) > 2:
                problems.append("娱乐窗没有被放回原位")
        _say("WINDOWS", "restore checked")

        if problems:
            return _fail("; ".join(problems))
        _say("OK", "WINDOWS PASS")
        return 0
    finally:
        runtime.stop()
        store.close()
        root.destroy()


def _hwnd(win: Any) -> int:
    from aiwatch.services import windows as win_svc

    hwnd = int(win.wm_frame(), 16)
    # wm_frame 是 top-level frame；用 pid+title 反查更稳
    for item in win_svc.enumerate_windows():
        if item.title == win.title():
            return item.hwnd
    return hwnd


# ---------------------------------------------------------------- resilience
def cmd_resilience(args: list[str]) -> int:
    home = _prepare("resilience")
    from aiwatch.core.config import load as load_config, save as save_config
    from aiwatch.core.models import TaskEvent
    from aiwatch.runtime import Runtime
    from aiwatch.services.instance import SingleInstance
    from aiwatch.services.paths import resolve
    from aiwatch.services.qq import QQNotifier
    from aiwatch.services.store import Store

    paths = resolve()
    paths.ensure()
    cfg = load_config(paths.root)
    cfg.signal.weak_requires_confirm = False
    save_config(cfg, paths.root)
    cfg = load_config(paths.root)

    problems: list[str] = []

    # 1) 去重：同一轮重复 done 只算一次
    store = Store(paths.db).open()
    runtime = Runtime(cfg, paths, store, hud=lambda *a, **k: None)
    try:
        event = TaskEvent(source="hook", agent_id="zcode", kind="done", session_id="res-sess", summary="resilience")
        runtime.handle(event)
        runtime.handle(event)
        time.sleep(0.4)
        snap = runtime.snapshot()
        sessions = snap.get("sessions") or []
        dedupe_ok = len(sessions) == 1 and snap.get("done_count") == 1 and sessions[0].get("state") == "done"
        _say("RESILIENCE", f"dedupe={'PASS' if dedupe_ok else 'FAIL'} sessions={len(sessions)} done={snap.get('done_count')}")
        if not dedupe_ok:
            problems.append("dedupe")

        # 2) 崩溃重开：同一个库重新打开还能看到会话
        session_id = sessions[0].get("session_id") if sessions else ""
    finally:
        runtime.stop()
        store.close()

    store2 = Store(paths.db).open()
    try:
        rows = store2.recent_events(limit=50)
        recovery_ok = any(
            r.get("agent_id") in ("zcode", "zcode-main") and r.get("kind") == "done" for r in rows
        )
        _say("RESILIENCE", f"recovery={'PASS' if recovery_ok else 'FAIL'} rows={len(rows)}")
        if not recovery_ok:
            problems.append("recovery")
    finally:
        store2.close()

    # 3) 单实例
    inst1 = SingleInstance()
    inst2 = SingleInstance()
    singleton_ok = (not inst1.already_running) and inst2.already_running
    inst1.release()
    inst2.release()
    _say("RESILIENCE", f"singleton={'PASS' if singleton_ok else 'FAIL'}")
    if not singleton_ok:
        problems.append("singleton")

    # 4) QQ 没凭据时不出网、不异常
    try:
        qq = QQNotifier(cfg.qq)
        result = qq.send_now("AIWatch 自检：QQ 未配置")
        ok = not result.ok
        _say("RESILIENCE", f"qq-no-secret={'PASS' if ok else 'FAIL'} err={result.detail}")
        if not ok:
            problems.append("qq-no-secret")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"qq 异常 {type(exc).__name__}")
        _say("RESILIENCE", f"qq-no-secret=FAIL {type(exc).__name__}: {exc}")

    if problems:
        return _fail("、".join(problems))
    _say("OK", "RESILIENCE PASS")
    return 0


def _http_json(url: str, token: str, timeout: float = 5.0) -> dict | None:
    import json as _json
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return {"status": response.status, "body": _json.loads(response.read() or b"{}")}
    except urllib.error.HTTPError as exc:
        return {"status": exc.code, "body": None}
    except (urllib.error.URLError, OSError, ValueError):
        return None


def _http_post(url: str, token: str, payload: dict, timeout: float = 5.0) -> dict | None:
    import json as _json
    import urllib.error
    import urllib.request

    data = _json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return {"status": response.status}
    except urllib.error.HTTPError as exc:
        return {"status": exc.code}
    except (urllib.error.URLError, OSError):
        return None


# ---------------------------------------------------------------- release
# ---------------------------------------------------------------- zcode hook
def cmd_hook(args: list[str]) -> int:
    """M3 验收：真实 node 钩子脚本 → 本机 HTTP → 状态机 DONE（含 agent_id 归一）。"""
    import json
    import os
    import subprocess
    import time as _time

    from aiwatch.core import config as cfgmod
    from aiwatch.runtime import Runtime
    from aiwatch.services import zcode_hook
    from aiwatch.services.paths import resolve as resolve_paths
    from aiwatch.services.store import Store

    home = _prepare("hook")
    os.environ["AIWATCH_HOME"] = str(home)
    node = zcode_hook.find_node()
    script = zcode_hook.hook_source()
    if not node:
        return _fail("找不到 node.exe")
    if not script.exists():
        return _fail(f"钩子脚本不存在: {script}")

    paths = resolve_paths()
    paths.ensure()
    cfg = cfgmod.load(paths.root)
    cfg.speech.enabled = False
    cfg.qq.enabled = False
    cfg.behavior.focus_on_complete = False
    for app in cfg.apps:
        app.selected = False
    cfgmod.save(cfg, paths.root)
    cfg = cfgmod.load(paths.root)

    store = Store(paths.db).open()
    runtime = Runtime(cfg, paths, store, hud=lambda *a, **k: None)
    problems: list[str] = []
    try:
        if not runtime.start():
            return _fail("HTTP 接口没起来")
        _say("HOOK", f"node={node}")
        payload = {
            "hook_event_name": "Stop",
            "session_id": "check-zcode-001",
            "cwd": str(paths.root),
            "stop_hook_active": False,
            "last_assistant_message": "工具检查：这一轮改完了",
        }
        proc = subprocess.run(
            [node, str(script)],
            input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            capture_output=True,
            env={
                **os.environ,
                "AIWATCH_URL": f"http://127.0.0.1:{runtime.http.port}/event",
                "AIWATCH_TOKEN": cfg.signal.token,
            },
            timeout=60,
        )
        if proc.returncode != 0:
            problems.append(f"node 退出码 {proc.returncode}: {proc.stderr.decode('utf-8', 'replace')[:200]}")
        deadline = _time.time() + 5
        sessions: list[dict] = []
        while _time.time() < deadline:
            sessions = runtime.sessions()
            if sessions and str(sessions[0].get("state", "")).lower() in ("done", "pending_confirm"):
                break
            _time.sleep(0.1)
        _say("HOOK", f"sessions={sessions}")
        if not sessions:
            problems.append("钩子事件没有落到任何会话")
        else:
            first = sessions[0]
            if first.get("agent_id") != "zcode-main":
                problems.append(f"agent_id 没有归一成 zcode-main: {first.get('agent_id')}")
            if str(first.get("state", "")).lower() not in ("done", "pending_confirm"):
                problems.append(f"状态不是完成: {first.get('state')}")
            if int(first.get("turn_no", 0)) < 1:
                problems.append(f"轮次没有推进: {first.get('turn_no')}")
            if str(first.get("last_source")) != "hook":
                problems.append(f"来源不是 hook: {first.get('last_source')}")
        if problems:
            return _fail("; ".join(problems))
        _say("OK", "HOOK PASS")
        return 0
    finally:
        runtime.stop()
        store.close()


def cmd_release(args: list[str]) -> int:
    release = ROOT / "release"
    if not release.exists():
        return _fail(f"没有 {release}，先跑 build.ps1 -Mode All")
    zips = sorted(release.glob("AIWatch-*.zip"))
    # 排除 Inno 打的 setup zip 名字冲突
    zips = [z for z in zips if "setup" not in z.name.lower()]
    setups = sorted(release.glob("*Setup*.exe")) + sorted(release.glob("AIWatch-*.exe"))
    _say("RELEASE", f"files={[p.name for p in sorted(release.iterdir())]}")
    if not zips:
        return _fail("没有绿色版 zip")
    problems: list[str] = []

    work = WORK / "release-extract"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    with zipfile.ZipFile(zips[-1]) as zf:
        zf.extractall(work)
    exe = next(iter(work.rglob("AIWatch.exe")), None)
    if exe is None:
        return _fail(f"zip 里没有 AIWatch.exe：{zips[-1].name}")

    data = WORK / "release-data"
    if data.exists():
        shutil.rmtree(data, ignore_errors=True)
    proc = subprocess.run(
        [str(exe), "--self-test", "--data-dir", str(data)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    _say("RELEASE", f"exe self-test rc={proc.returncode} out={proc.stdout.strip()[-200:]}")
    if proc.returncode != 0:
        problems.append("exe 自检失败")

    # 解压后的 exe 里必须带 ZCode 钩子脚本，否则打包版注册钩子会找不到源文件
    hook_in_zip = [p for p in work.rglob("aiwatch-stop.js")]
    if not hook_in_zip:
        problems.append("zip 里没有 hooks/aiwatch-stop.js")
    else:
        _say("RELEASE", f"hook bundled={hook_in_zip[0]}")

    # 真跑一次打包版：起托盘进程 → 等它写出 config.json → /health 鉴权 → 真事件 → 杀掉
    data2 = WORK / "release-runtime"
    if data2.exists():
        shutil.rmtree(data2, ignore_errors=True)
    data2.mkdir(parents=True)
    cfg_path = data2 / "config.json"
    # 先塞一份端口=0 的配置：让打包版自己挑空闲端口，
    # 避免和用户正在跑的实例抢 17860 造成「health=None」的假失败。
    try:
        from aiwatch.core.config import load as _load_cfg
        from aiwatch.core import config as _cfg_mod

        seeded = _load_cfg(data2)
        seeded.signal.port = 0
        _cfg_mod.save(seeded, data2)
    except Exception as exc:  # noqa: BLE001
        _say("RELEASE", f"seed config 失败(忽略): {exc}")
    smoke_env = dict(os.environ)
    smoke_env["AIWATCH_MUTEX_SUFFIX"] = "-smoke"
    proc2 = subprocess.Popen(
        [str(exe), "--minimized", "--data-dir", str(data2)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=smoke_env,
    )
    ok_runtime = False
    try:
        deadline = _time.time() + 45
        cfg_payload: dict = {}
        while _time.time() < deadline:
            if cfg_path.exists():
                try:
                    cfg_payload = json.loads(cfg_path.read_text(encoding="utf-8"))
                    # 端口 0 = 应用还没把真实端口回写；继续等，别急着按 0 去连
                    if int((cfg_payload.get("signal") or {}).get("port") or 0) > 0:
                        break
                except (OSError, ValueError):
                    pass
            if proc2.poll() is not None:
                break
            _time.sleep(0.3)
        if not cfg_payload:
            problems.append("打包版没写出 config.json（可能启动即崩）")
        else:
            port = int(cfg_payload["signal"]["port"])
            token = str(cfg_payload["signal"]["token"])
            health = None
            for _ in range(20):  # 端口刚同步时可能还在启动中
                health = _http_json(f"http://127.0.0.1:{port}/health", token, timeout=2)
                if health is not None:
                    break
                _time.sleep(0.5)
            _say("RELEASE", f"runtime port={port} health={health}")
            if health is None:
                problems.append("打包版 /health 不可用")
            else:
                event = _http_post(
                    f"http://127.0.0.1:{port}/event",
                    token,
                    {
                        "source": "hook",
                        "agent_id": "zcode",
                        "kind": "done",
                        "session_id": "release-smoke",
                        "summary": "打包版冒烟",
                    },
                )
                _say("RELEASE", f"runtime event={event}")
                if event is None:
                    problems.append("打包版 /event 不可用")
                else:
                    ok_runtime = event.get("status") == 202
                    if not ok_runtime:
                        problems.append(f"打包版 /event 状态异常: {event.get('status')}")
    finally:
        proc2.terminate()
        try:
            proc2.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc2.kill()
    _say("RELEASE", "runtime smoke=" + ("PASS" if ok_runtime else "FAIL"))

    if not setups:
        _say("WARN", "没有安装包（ISCC 缺失时只能 ZIP ONLY）")
    else:
        _say("RELEASE", f"setup={setups[-1].name}")
    sums = release / "SHA256SUMS.txt"
    if not sums.exists():
        problems.append("缺 SHA256SUMS.txt")

    if problems:
        return _fail("、".join(problems))
    _say("OK", "RELEASE PASS")
    return 0


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    command, rest = argv[0], argv[1:]
    table = {
        "env": cmd_env,
        "loopback": cmd_loopback,
        "windows": cmd_windows,
        "resilience": cmd_resilience,
        "hook": cmd_hook,
        "release": cmd_release,
    }
    func = table.get(command)
    if func is None:
        print(f"未知子命令: {command}")
        return 2
    return func(rest)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
