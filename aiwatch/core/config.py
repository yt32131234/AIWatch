"""配置模型：数据类 + 默认值 + 原子读写 + 校验。

- 读不到的字段一律取默认值；
- 坏文件不会被静默覆盖：先备份成 config.corrupt-<ts>.json；
- 未知字段读入后保留（存在 `Config.unknown`），保存时写回，避免手改配置被吃掉。
"""

from __future__ import annotations

import copy
import json
import logging
import secrets
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import schema as schema_mod
from .constants import (
    BUILTIN_AGENTS,
    BUILTIN_APPS,
    DEFAULT_PORT,
    DEFAULT_RATE,
    DEFAULT_VOICE,
    DEFAULT_VOLUME,
    HISTORY_DEFAULT_DAYS,
    MAX_SPLIT,
    MIN_COLUMN_WIDTH,
    QQ_MIN_INTERVAL_S,
    SCHEMA_VERSION,
)

log = logging.getLogger(__name__)

CONFIG_FILENAME = "config.json"


# ---------------------------------------------------------------- 原子写
def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """先写同目录临时文件再 os.replace，避免半截文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False)
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


# ---------------------------------------------------------------- 子配置
@dataclass
class SignalConfig:
    http_enabled: bool = True
    port: int = DEFAULT_PORT
    token: str = ""
    poll_enabled: bool = False
    poll_interval_s: float = 3.0
    uia_enabled: bool = False
    weak_requires_confirm: bool = True


@dataclass
class AppPreset:
    id: str = ""
    name: str = ""
    selected: bool = False
    process: list[str] = field(default_factory=list)
    class_re: str = ".+"
    title_re: str = ".+"
    path_hint: str = ""
    launch_exe: str | None = None

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "AppPreset":
        processes = data.get("process") or []
        if isinstance(processes, str):
            processes = [processes]
        exe = data.get("launch_exe")
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            selected=bool(data.get("selected", False)),
            process=[str(item) for item in processes],
            class_re=str(data.get("class_re") or ".+"),
            title_re=str(data.get("title_re") or ".+"),
            path_hint=str(data.get("path_hint") or ""),
            launch_exe=(str(exe) if exe else None),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "selected": self.selected,
            "process": list(self.process),
            "class_re": self.class_re,
            "title_re": self.title_re,
            "path_hint": self.path_hint,
            "launch_exe": self.launch_exe,
        }


@dataclass
class AgentConfig:
    id: str = ""
    name: str = ""
    exe: str = ""
    process: list[str] = field(default_factory=list)
    title_re: str = ".+"
    adapter: str = "external"
    enabled: bool = True

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "AgentConfig":
        processes = data.get("process") or []
        if isinstance(processes, str):
            processes = [processes]
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            exe=str(data.get("exe") or ""),
            process=[str(item) for item in processes],
            title_re=str(data.get("title_re") or ".+"),
            adapter=str(data.get("adapter") or "external"),
            enabled=bool(data.get("enabled", True)),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "exe": self.exe,
            "process": list(self.process),
            "title_re": self.title_re,
            "adapter": self.adapter,
            "enabled": self.enabled,
        }


def resolve_agent_id(agents: Sequence[AgentConfig], agent_id: str) -> str:
    """把外部送来的 agent_id 归一成配置里的 id。

    钩子/脚本里人习惯写 ``zcode``/``trae``/``dsh``，而配置里是 ``zcode-main`` 之类；
    精确匹配优先，其次按「配置 id 以它开头、它包含在配置 id 里、配置 name 相同」宽松匹配，
    匹配不到就原样返回（允许临时接一个没配置过的智能体）。
    """
    raw = (agent_id or "").strip()
    if not raw:
        return raw
    usable = [agent for agent in agents if agent.enabled and agent.id]
    for agent in usable:
        if agent.id == raw:
            return agent.id
    low = raw.lower()
    for agent in usable:
        candidate = agent.id.lower()
        if candidate.startswith(low) or low in candidate:
            return agent.id
    for agent in usable:
        if agent.name and agent.name.strip().lower() == low:
            return agent.id
    return raw


@dataclass
class BehaviorConfig:
    minimize_on_complete: bool = True
    restore_previous: bool = True
    max_split: int = MAX_SPLIT
    min_column_width: int = MIN_COLUMN_WIDTH
    focus_on_complete: bool = True
    focus_debounce_s: float = 2.0
    hud_seconds: float = 6.0
    hotkey_accept: str = "Ctrl+Alt+F9"
    hotkey_done: str = "Ctrl+Alt+F10"
    auto_confirm_weak: bool = False
    # 测试通知默认置前的智能体；空字符串表示自动（优先 dsh-main）
    test_primary_agent_id: str = ""


@dataclass
class SpeechConfig:
    enabled: bool = True
    voice: str = DEFAULT_VOICE
    rate: int = DEFAULT_RATE
    volume: int = DEFAULT_VOLUME
    bluetooth_device: str = ""
    speak_on_pending: bool = False
    speech_text: str = ""
    speech_text_multi: str = ""


@dataclass
class OneBotConfig:
    enabled: bool = True
    base_url: str = "http://127.0.0.1:3000"
    access_token: str = ""
    target_qq: str = ""
    target_type: str = "private"  # private / group
    auto_detect_snowluma: bool = True


@dataclass
class OfficialQQConfig:
    enabled: bool = False
    app_id: str = ""
    app_secret: str = ""
    target_type: str = "group"  # group / c2c
    target_id: str = ""


@dataclass
class QQConfig:
    enabled: bool = False
    dedupe_window_s: float = QQ_MIN_INTERVAL_S
    onebot: OneBotConfig = field(default_factory=OneBotConfig)
    official: OfficialQQConfig = field(default_factory=OfficialQQConfig)


@dataclass
class WeChatConfig:
    enabled: bool = True
    notify_on_complete: bool = True
    notify_on_pending: bool = False
    message_template: str = "AI 任务已完成，等待下一条指令。\n智能体：{agent}\n摘要：{summary}"
    dedupe_window_s: float = 8.0


@dataclass
class PrivacyConfig:
    log_titles: bool = False
    store_summaries: bool = True
    history_days: int = HISTORY_DEFAULT_DAYS


@dataclass
class StartupConfig:
    autorun: bool = False
    start_minimized: bool = False
    language: str = "zh-CN"


@dataclass
class Config:
    schema_version: int = SCHEMA_VERSION
    signal: SignalConfig = field(default_factory=SignalConfig)
    apps: list[AppPreset] = field(default_factory=list)
    agents: list[AgentConfig] = field(default_factory=list)
    behavior: BehaviorConfig = field(default_factory=BehaviorConfig)
    speech: SpeechConfig = field(default_factory=SpeechConfig)
    qq: QQConfig = field(default_factory=QQConfig)
    wechat: WeChatConfig = field(default_factory=WeChatConfig)
    privacy: PrivacyConfig = field(default_factory=PrivacyConfig)
    startup: StartupConfig = field(default_factory=StartupConfig)
    unknown: dict[str, Any] = field(default_factory=dict)
    load_error: str = ""

    # ------------------------------------------------------------ 构造
    @classmethod
    def defaults(cls) -> "Config":
        return cls(
            apps=[AppPreset.from_mapping(item) for item in BUILTIN_APPS],
            agents=[AgentConfig.from_mapping(item) for item in BUILTIN_AGENTS],
        )

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "Config":
        base = cls.defaults()
        known: set[str] = {
            "schema_version",
            "signal",
            "apps",
            "agents",
            "behavior",
            "speech",
            "qq",
            "wechat",
            "privacy",
            "startup",
        }
        base.schema_version = int(data.get("schema_version") or SCHEMA_VERSION)
        base._merge_section(base.signal, data.get("signal"))
        base._merge_section(base.behavior, data.get("behavior"))
        base._merge_section(base.speech, data.get("speech"))
        base._merge_section(base.privacy, data.get("privacy"))
        base._merge_section(base.startup, data.get("startup"))
        base._merge_section(base.wechat, data.get("wechat"))

        qq_data = data.get("qq")
        if isinstance(qq_data, Mapping):
            base._merge_section(base.qq, {key: value for key, value in qq_data.items() if key not in ("onebot", "official")})
            base._merge_section(base.qq.onebot, qq_data.get("onebot"))
            base._merge_section(base.qq.official, qq_data.get("official"))

        apps = data.get("apps")
        if isinstance(apps, list):
            base.apps = [AppPreset.from_mapping(item) for item in apps if isinstance(item, Mapping)]
        agents = data.get("agents")
        if isinstance(agents, list):
            base.agents = [AgentConfig.from_mapping(item) for item in agents if isinstance(item, Mapping)]

        base.unknown = {key: copy.deepcopy(value) for key, value in data.items() if key not in known}
        return base

    @staticmethod
    def _merge_section(target: Any, incoming: Any) -> None:
        if not isinstance(incoming, Mapping):
            return
        for key, value in incoming.items():
            if hasattr(target, key) and not key.startswith("_"):
                current = getattr(target, key)
                if isinstance(current, bool):
                    setattr(target, key, bool(value))
                elif isinstance(current, int) and not isinstance(value, bool):
                    try:
                        setattr(target, key, int(value))
                    except (TypeError, ValueError):
                        pass
                elif isinstance(current, float):
                    try:
                        setattr(target, key, float(value))
                    except (TypeError, ValueError):
                        pass
                elif isinstance(current, str) and value is not None:
                    setattr(target, key, str(value))
                else:
                    setattr(target, key, value)

    # ------------------------------------------------------------ 导出
    def to_mapping(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": self.schema_version,
            "signal": _asdict_simple(self.signal),
            "apps": [app.to_mapping() for app in self.apps],
            "agents": [agent.to_mapping() for agent in self.agents],
            "behavior": _asdict_simple(self.behavior),
            "speech": _asdict_simple(self.speech),
            "qq": {
                **_asdict_simple(self.qq),
                "onebot": _asdict_simple(self.qq.onebot),
                "official": _asdict_simple(self.qq.official),
            },
            "wechat": _asdict_simple(self.wechat),
            "privacy": _asdict_simple(self.privacy),
            "startup": _asdict_simple(self.startup),
        }
        for key, value in self.unknown.items():
            payload.setdefault(key, value)
        return payload

    # ------------------------------------------------------------ 校验
    def validate(self) -> list[str]:
        return schema_mod.validate(self.to_mapping(), config_schema())

    def selected_apps(self) -> list[AppPreset]:
        return [app for app in self.apps if app.selected and app.process]


def _asdict_simple(instance: Any) -> dict[str, Any]:
    return {key: copy.deepcopy(value) for key, value in vars(instance).items()}


# ---------------------------------------------------------------- 读写
def config_path(data_root: Path) -> Path:
    return Path(data_root) / CONFIG_FILENAME


def load(data_root: Path) -> Config:
    """读配置；不存在或损坏都返回可用默认值，绝不抛异常。"""
    path = config_path(data_root)
    if not path.exists():
        cfg = Config.defaults()
    else:
        try:
            payload = read_json(path)
            if not isinstance(payload, Mapping):
                raise ValueError("根节点不是对象")
            cfg = Config.from_mapping(payload)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            backup = path.with_name(f"config.corrupt-{time.strftime('%Y%m%d-%H%M%S')}.json")
            try:
                os.replace(path, backup)
            except OSError:
                pass
            cfg = Config.defaults()
            cfg.load_error = f"{exc}（已备份为 {backup.name}）"
            log.error("配置损坏，已重建默认配置: %s", cfg.load_error)
    # 第一次启动没有 config.json 时也必须生成事件接口 token，
    # 否则 ZCode 等外部钩子拿不到 token，所有完成事件都会被 401 拒绝。
    if not cfg.signal.token.strip():
        cfg.signal.token = secrets.token_urlsafe(24)
    try:
        save(cfg, data_root)
    except OSError as exc:  # 只读介质等情况
        log.warning("配置文件写入失败: %s", exc)
    return cfg


def save(cfg: Config, data_root: Path) -> None:
    atomic_write_json(config_path(data_root), cfg.to_mapping())


# ---------------------------------------------------------------- JSON Schema
def config_schema() -> dict[str, Any]:
    """与 config 数据类一一对应的 JSON Schema（供校验与文档复用）。"""
    rule = {
        "type": "object",
        "properties": {
            "process": {"type": "array", "items": {"type": "string"}},
            "class_re": {"type": "string"},
            "title_re": {"type": "string"},
        },
    }
    return {
        "type": "object",
        "required": ["schema_version", "signal", "apps", "agents", "behavior"],
        "properties": {
            "schema_version": {"type": "integer", "minimum": 1, "maximum": SCHEMA_VERSION},
            "signal": {
                "type": "object",
                "properties": {
                    "http_enabled": {"type": "boolean"},
                    "port": {"type": "integer", "minimum": 1024, "maximum": 65535},
                    "token": {"type": "string", "maxLength": 200},
                    "poll_enabled": {"type": "boolean"},
                    "poll_interval_s": {"type": "number", "minimum": 1.0, "maximum": 60.0},
                    "uia_enabled": {"type": "boolean"},
                    "weak_requires_confirm": {"type": "boolean"},
                },
            },
            "apps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "name"],
                    "properties": {
                        "id": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,40}$"},
                        "name": {"type": "string", "minLength": 1, "maxLength": 80},
                        "selected": {"type": "boolean"},
                        "process": {"type": "array", "items": {"type": "string", "maxLength": 120}},
                        "class_re": {"type": "string", "maxLength": 200},
                        "title_re": {"type": "string", "maxLength": 200},
                        "path_hint": {"type": "string", "maxLength": 500},
                        "launch_exe": {"type": ["string", "null"], "maxLength": 500},
                    },
                },
            },
            "agents": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "name"],
                    "properties": {
                        "id": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,40}$"},
                        "name": {"type": "string", "minLength": 1, "maxLength": 80},
                        "exe": {"type": "string", "maxLength": 500},
                        "process": {"type": "array", "items": {"type": "string"}},
                        "title_re": {"type": "string", "maxLength": 200},
                        "adapter": {"type": "string", "enum": ["hook", "external", "hotkey"]},
                        "enabled": {"type": "boolean"},
                    },
                },
            },
            "behavior": {
                "type": "object",
                "properties": {
                    "minimize_on_complete": {"type": "boolean"},
                    "restore_previous": {"type": "boolean"},
                    "max_split": {"type": "integer", "minimum": 1, "maximum": 3},
                    "min_column_width": {"type": "integer", "minimum": 200, "maximum": 1200},
                    "focus_on_complete": {"type": "boolean"},
                    "focus_debounce_s": {"type": "number", "minimum": 0.0, "maximum": 30.0},
                    "hud_seconds": {"type": "number", "minimum": 1.0, "maximum": 60.0},
                    "hotkey_accept": {"type": "string", "maxLength": 60},
                    "hotkey_done": {"type": "string", "maxLength": 60},
                    "auto_confirm_weak": {"type": "boolean"},
                    "test_primary_agent_id": {"type": "string", "maxLength": 60},
                },
            },
            "speech": {
                "type": "object",
                "properties": {
                    "enabled": {"type": "boolean"},
                    "voice": {"type": "string", "maxLength": 120},
                    "rate": {"type": "integer", "minimum": -10, "maximum": 10},
                    "volume": {"type": "integer", "minimum": 0, "maximum": 100},
                    "bluetooth_device": {"type": "string", "maxLength": 200},
                    "speak_on_pending": {"type": "boolean"},
                    "speech_text": {"type": "string", "maxLength": 200},
                    "speech_text_multi": {"type": "string", "maxLength": 200},
                },
            },
            "qq": {
                "type": "object",
                "properties": {
                    "enabled": {"type": "boolean"},
                    "dedupe_window_s": {"type": "number", "minimum": 1.0, "maximum": 600.0},
                    "onebot": {
                        "type": "object",
                        "properties": {
                            "enabled": {"type": "boolean"},
                            "base_url": {"type": "string", "pattern": "^https?://"},
                            "access_token": {"type": "string", "maxLength": 200},
                            "target_qq": {"type": "string", "pattern": "^$|^[0-9]{5,12}$"},
                            "target_type": {"type": "string", "enum": ["private", "group"]},
                            "auto_detect_snowluma": {"type": "boolean"},
                        },
                    },
                    "official": {
                        "type": "object",
                        "properties": {
                            "enabled": {"type": "boolean"},
                            "app_id": {"type": "string", "maxLength": 60},
                            "app_secret": {"type": "string", "maxLength": 200},
                            "target_type": {"type": "string", "enum": ["group", "c2c"]},
                            "target_id": {"type": "string", "maxLength": 120},
                        },
                    },
                },
            },
            "wechat": {
                "type": "object",
                "properties": {
                    "enabled": {"type": "boolean"},
                    "notify_on_complete": {"type": "boolean"},
                    "notify_on_pending": {"type": "boolean"},
                    "message_template": {"type": "string", "maxLength": 300},
                    "dedupe_window_s": {"type": "number", "minimum": 1.0, "maximum": 600.0},
                },
            },
            "privacy": {
                "type": "object",
                "properties": {
                    "log_titles": {"type": "boolean"},
                    "store_summaries": {"type": "boolean"},
                    "history_days": {"type": "integer", "minimum": 0, "maximum": 3650},
                },
            },
            "startup": {
                "type": "object",
                "properties": {
                    "autorun": {"type": "boolean"},
                    "start_minimized": {"type": "boolean"},
                    "language": {"type": "string", "enum": ["zh-CN", "en-US"]},
                },
            },
        },
        "additionalProperties": True,
    }
