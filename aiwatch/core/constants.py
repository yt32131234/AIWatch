"""全局常量：默认端口、时间阈值、默认配置值。

业务常量集中在这里，其他模块不得散落魔数。
"""

from __future__ import annotations

# ---------------------------------------------------------------- 版本与身份
SCHEMA_VERSION = 1
VERSION = "2.0.3"
APP_ID = "AIWatch.Desktop.2"
MUTEX_NAME = "Global\\AIWatch2.SingleInstance.{user}"

# ---------------------------------------------------------------- 网络与端口
DEFAULT_PORT = 17870
MAX_EVENT_BYTES = 4096
HTTP_READ_TIMEOUT_S = 3.0
HTTP_MAX_CONNECTIONS = 16
QUEUE_MAX = 512

# ---------------------------------------------------------------- 信号可信级别
#: 强信号：可以直接把会话判成「本轮完成」
STRONG_SOURCES = frozenset({"hook", "dsh_plugin", "manual", "demo"})
#: 弱信号：只能把会话推进到「候选完成」，需要人工确认或二次证据
WEAK_SOURCES = frozenset({"poll", "uia", "activity"})
ALL_SOURCES = STRONG_SOURCES | WEAK_SOURCES

EVENT_KINDS = ("start", "progress", "done")

# ---------------------------------------------------------------- 去抖与节流
DEDUPE_WINDOW_S = 10.0        # 同一会话同一轮重复 done 的合并窗口
SPEECH_MERGE_WINDOW_S = 1.0   # 语音播报合并窗口
QQ_MIN_INTERVAL_S = 5.0       # 本应用侧 QQ 发送节流（非平台配额）
WEAK_STABLE_SAMPLES = 2       # 弱信号判定完成所需连续稳定采样次数
WEAK_STABLE_SECONDS = 2.0     # 弱信号稳定持续时间

# ---------------------------------------------------------------- 窗口与布局
MAX_SPLIT = 3                 # 最多三分屏；第 4 个只提示
MIN_COLUMN_WIDTH = 420        # 单栏最小可读宽度；低于则降级为更少栏数
ICONIC_CHECK_TIMEOUT_S = 0.6  # 最小化后等待 IsIconic 生效
RESTORE_SNAPSHOT_LIMIT = 200  # 恢复快照最多保留条数

# ---------------------------------------------------------------- 语音
DEFAULT_VOICE = "Microsoft Huihui Desktop"
DEFAULT_RATE = 0
DEFAULT_VOLUME = 85
SPEECH_TEXT_SINGLE = "{agent} 的任务已完成，等待下一条指令"
SPEECH_TEXT_MULTI = "{n} 个 AI 任务已完成，等待下一条指令"

# ---------------------------------------------------------------- QQ
QQ_OFFICIAL_TOKEN_URL = "https://bots.qq.com/app/getAppAccessToken"
QQ_OFFICIAL_API_BASE = "https://api.sgroup.qq.com"
QQ_OFFICIAL_TOKEN_AHEAD_S = 120  # 提前刷新秒数
QQ_SEND_RETRY_DELAYS = (1.0, 2.0, 4.0)
QQ_TEXT_SINGLE = "AI 任务已完成，等待下一条指令。\n智能体：{agent}"
QQ_TEXT_SUMMARY = "AI 任务已完成，等待下一条指令。\n智能体：{agent}\n任务：{summary}"

# ---------------------------------------------------------------- 历史与日志
LOG_MAX_BYTES = 2 * 1024 * 1024
LOG_BACKUP_COUNT = 5
HISTORY_DEFAULT_DAYS = 30
SUMMARY_MAX_CHARS = 256

# ---------------------------------------------------------------- 内置娱乐 App 预设
# 说明：path_hint 只是线索，绝不当作可执行文件直接启动；launch_exe 必须由用户核验。
BUILTIN_APPS: tuple[dict, ...] = (
    {
        "id": "douyin",
        "name": "抖音",
        "selected": True,
        "path_hint": "F:\\Program Files (x86)\\ByteDance\\douyin",
        "launch_exe": None,
        "process": ["douyin.exe", "douyinapp.exe"],
        "class_re": ".+",
        "title_re": "(抖音|Douyin)",
    },
    {
        "id": "weixin",
        "name": "微信",
        "selected": False,
        "path_hint": "C:\\Program Files\\Tencent\\Weixin",
        "launch_exe": None,
        "process": ["weixin.exe", "wechat.exe"],
        "class_re": ".+",
        "title_re": "(微信|WeChat|Weixin)",
    },
    {
        "id": "qq",
        "name": "QQ",
        "selected": False,
        "path_hint": "%APPDATA%\\QQ",
        "launch_exe": None,
        "process": ["qq.exe", "qqnt.exe"],
        "class_re": ".+",
        "title_re": "(QQ|腾讯QQ)",
    },
    {
        "id": "bilibili",
        "name": "哔哩哔哩",
        "selected": False,
        "path_hint": "%APPDATA%\\bilibili",
        "launch_exe": None,
        "process": ["bilibili.exe"],
        "class_re": ".+",
        "title_re": "(哔哩哔哩|哔哩|Bilibili|bilibili)",
    },
    {
        "id": "xiaohongshu",
        "name": "小红书",
        "selected": False,
        "path_hint": "",
        "launch_exe": None,
        "process": ["xiaohongshu.exe", "rednote.exe"],
        "class_re": ".+",
        "title_re": "(小红书|RED)",
    },
    {
        "id": "browser",
        "name": "浏览器（会收起整个窗口）",
        "selected": False,
        "path_hint": "",
        "launch_exe": None,
        "process": ["chrome.exe", "msedge.exe", "firefox.exe", "quark.exe", "360se.exe", "360chrome.exe"],
        "class_re": ".+",
        "title_re": "(哔哩哔哩|抖音|小红书|微博|YouTube|Bilibili|bilibili|douyin)",
    },
)

# ---------------------------------------------------------------- 内置智能体预设
#: adapter: hook / external / hotkey
BUILTIN_AGENTS: tuple[dict, ...] = (
    {
        "id": "zcode-main",
        "name": "ZCode",
        "exe": "",
        "adapter": "hook",
        "process": ["zcode.exe"],
        "title_re": "(ZCode|zcode)",
    },
    {
        "id": "dsh-main",
        "name": "DeepSeek Harness",
        "exe": "",
        "adapter": "external",
        "process": ["DeepSeek Harness.exe", "deepseek-harness.exe"],
        "title_re": "(DeepSeek Harness|DeepSeek)",
    },
    {
        "id": "trae-main",
        "name": "TRAE",
        "exe": "",
        "adapter": "external",
        "process": ["Trae CN.exe", "trae.exe"],
        "title_re": "(TRAE|Trae)",
    },
    {
        "id": "chatgpt-main",
        "name": "ChatGPT",
        "exe": "",
        "adapter": "external",
        "process": ["ChatGPT.exe", "chatgpt.exe"],
        "title_re": "(ChatGPT|Chat GPT|chatgpt)",
    },
    {
        "id": "claude-main",
        "name": "Claude",
        "exe": "",
        "adapter": "external",
        "process": ["claude.exe"],
        "title_re": "(Claude)",
    },
)
