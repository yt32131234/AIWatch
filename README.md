# AIWatch · Quiet Orbit

> 去做你的事。完成的那一刻，我们叫你回来。

Windows 桌面托盘应用：AI 智能体任务完成后，自动把你打开的娱乐/IM 窗口最小化并记住位置，把完成的智能体带回前台（多个同时完成时自动 1/2/3 分屏），同时用中文语音和微信消息提醒你。

> 当前版本：AIWatch 2.0.3。本仓库以源码形式开源，不提交构建产物（exe、安装包、ZIP）、用户配置、登录态或运行日志。

![AIWatch 总览界面](docs/screenshot.png)

## 功能一览

| 模块 | 说明 |
| --- | --- |
| 娱乐 App 保护 | 自定义清单（默认抖音、微信、QQ、哔哩哔哩、小红书、浏览器）；可从「运行中的程序」一键添加；完成后最小化，不结束进程、不丢草稿；支持「恢复上次收起」 |
| 智能体会话 | 5 个默认智能体（ZCode / DeepSeek Harness / TRAE / ChatGPT / Claude）；按进程名 + 标题正则识别窗口；完成时按 1/2/3 栏分屏（第 4 个仅提示） |
| 完成信号 | DeepSeek Harness：官方插件监听 `turn/end` 自动回调；ZCode：Stop Hook 回调；其他智能体：外部信号（HTTP `/event`）、托盘/快捷键手动标记（Ctrl+Alt+F10）、弱信号轮询 |
| 语音播报 | Windows SAPI 中文音色（默认 Microsoft Huihui Desktop），可选蓝牙/指定输出设备，可调语速/音量/合并窗口 |
| 微信提醒 | 扫码登录个人微信（本机桥接，不经第三方服务器），任务完成/待确认时发消息给你；登录凭据保存在本机 `wechat/state` |
| 后台常驻 | 系统托盘；支持开机自启、启动时最小化、暂不打扰（暂停期间完成事件会延后重放） |
| 记录 | 会话历史、动作审计、运行日志（最近 160 行）、配置导出 |
| 界面 | 本地回环 HTTP 服务 + Microsoft Edge `--app` 无边框窗口（PowerShell/Chrome 无关，无需 .NET）；6 个页面：总览 / 智能体 / 娱乐清单 / 提醒与微信 / 记录 / 设置 |

## 快速开始

### 直接从源码运行（Windows 10/11 x64）

需要 Python 3.12、Node.js 与 Microsoft Edge。在 PowerShell 中执行：

```powershell
python -m pip install -r requirements.txt
cd wechat_bridge
npm ci
cd ..
python run.pyw
```

也可以按下文「构建」生成自己的绿色版或安装包。

### 首次使用

1. 启动后，右下角托盘出现盾牌图标；Edge 应用窗口打开「总览」。
2. 首次配置：
   - **娱乐清单**：勾选你希望完成时收起的 App；不认识的点「从运行中的程序选择」。
   - **智能体**：按需调整进程名/标题正则/启动程序。
   - **提醒与微信**：开启语音（可「试听语音」）；点「生成登录二维码」用手机微信扫码 → 在手机上确认登录。
3. 点「发送测试通知」验证：娱乐窗口被最小化、HUD 浮窗提示、语音播报、微信收到消息。
4. 到「设置」可开启开机自启。

> 扫码登录使用的是本机微信桥接（`wechat_bridge`，基于 `@tencent-weixin/openclaw-weixin`），不需要公众号/开放平台。请遵守微信使用规范；若账号被限制登录，请停用该通道，语音与桌面提醒不受影响。

## ZCode 完成钩子

ZCode 的 Stop 事件会执行 `hooks/aiwatch-stop.js`（只依赖 Node 内置模块、3 秒超时、始终 exit 0，不会卡住 ZCode）。脚本会依次在 `AIWATCH2_HOME` / `AIWATCH_HOME` / **脚本自身所在的数据目录**（`hooks` 的上一级）/ `%LOCALAPPDATA%\AIWatch2` / `%LOCALAPPDATA%\AIWatch` 查找 `config.json`，用其中的 `signal.token` 与 `signal.port`（默认 17870）向 `http://127.0.0.1:<port>/event` 上报 `agent_id: zcode` 的完成事件。

在 Python 中注册：

```powershell
python -c "from aiwatch.services import zcode_hook; print(zcode_hook.install())"
```

注册前会在 `~\.zcode\cli\` 生成带时间戳的备份；改完需重启 ZCode。卸载：`zcode_hook.uninstall()`。

## 外部信号（Trae / DeepSeek Harness / 其他）

### DeepSeek Harness 自动通知（2.0.3）

`hooks/dsh-aiwatch` 是 AIWatch 自带的 DSH 通知插件包（无第三方依赖）。用 DSH 的插件安装器安装后，它会监听普通用户会话的 `turn/end`，只在任务成功完成时向本机 AIWatch 上报一次；并按 `session.id + turn_id` 去重。配置路径在 `hooks/dsh-aiwatch/cordis.patch.yml` 的 `configPath`，换目录部署后请同步更新。

插件只接受本机回环地址，1200ms 超时，不写任务内容。将 `hooks/dsh-aiwatch/` 作为本地 bundle 安装到 DSH profile，并通过官方配置界面把 `configPath` 改成你自己的 AIWatch `config.json` 绝对路径；仓库里的 `cordis.patch.yml` 只有示例占位路径。安装后需重启 DSH，使新插件的 `turn/start` / `turn/end` 监听器随 profile 加载。详见 [插件说明](hooks/dsh-aiwatch/README.md)。

如果插件安装时 DSH 已在运行，仅修改 `configPath` 不会自动刷新到已加载的插件：请重启 DSH，或在插件管理里停用再启用一次。验证方法：在 DSH 完成一轮普通对话后，查看 `%LOCALAPPDATA%\AIWatch2\logs\aiwatch.log`，应出现 `dsh_plugin:done`，随后是控制器动作和语音日志。不同 DSH 版本的事件结构可能不同，升级后请重新运行契约测试。

### 通用 HTTP 信号

任何程序都可以向本机 `http://127.0.0.1:17870/event` 发 POST，需带 `Authorization: Bearer <config.json 的 signal.token>`：

```json
{"source":"external","agent_id":"trae-main","kind":"done","session_id":"my-task","summary":"首页改完了"}
```

`agent_id` 填「智能体」配置里的 id 或显示名均可。`source=external` 属于弱信号，默认会先进入「待确认」，可在行为设置中调整自动确认策略；托盘「本轮完成」/ Ctrl+Alt+F10 为强信号。

## 数据与隐私

- 首选数据目录：`%LOCALAPPDATA%\AIWatch2\`（`config.json`、`aiwatch.db`、`logs\`、`wechat\`、`hooks\`、`edge-profile\`）；若该目录不可写，便携版回退到 `AIWatch.exe` 同级的 `data\`。可用 `--data-dir` 或环境变量 `AIWATCH2_HOME` 覆盖；以界面「设置 → 数据目录」或启动日志为准。
- 所有监听仅绑定 `127.0.0.1`；UI API 需要一次性随机 token（`ui.json`，仅本机可读）。
- 不上传任务内容；微信消息只通过本机桥接发送到你的微信账号。
- 娱乐 App 仅**最小化**，不会结束进程；窗口恢复位置仅保存在本机数据库。

## 命令行

```text
AIWatch.exe            # 启动（托盘常驻 + 打开界面）
AIWatch.exe --minimized  # 启动后最小化到托盘
AIWatch.exe --data-dir <dir>  # 使用指定数据目录（便携模式）
AIWatch.exe --debug    # 调试日志
AIWatch.exe --version
```

快捷键：`Ctrl+Alt+F9` 打开面板；`Ctrl+Alt+F10` 手动标记本轮完成。

## 构建

环境：Windows 10/11 x64、Python 3.12、Node.js（钩子与微信桥接）、[Inno Setup 7](https://jrsoftware.org/isinfo.php)（可选，打安装包）。

```powershell
cd aiwatch-v2
python -m pip install -r requirements.txt pyinstaller
cd wechat_bridge; npm install; cd ..
.\build.ps1 -Mode All -Python <python.exe 路径>
```

产物在 `release\`：`AIWatch-<version>-portable.zip`、`AIWatch-<version>-Setup.exe`、`SHA256SUMS.txt`。`release/`、`build/` 等均为本地构建产物，已由 `.gitignore` 忽略，不会提交到仓库。

- `-Mode Zip` 只打绿色版；`-SkipBuild` 复用 `build\dist\AIWatch`。
- PyInstaller 采用 `--onedir --windowed`，静态资源（`aiwatch\web`、`assets`、`hooks`、`wechat_bridge` 含 `node_modules`）随包分发。
- `build.ps1` 为 UTF-8 with BOM，兼容 Windows PowerShell 5.1。

## 测试

```powershell
python -m pytest -q
node --test tests/dsh/bridge.test.mjs tests/dsh/lifecycle.test.mjs
```

覆盖：配置/存储/事件去抖/分屏布局/窗口恢复/语音/QQ/通知/钩子/运行时/微信桥接协议等（见 `tests\`）。

## 已知限制与说明

### 2.0.3 改进

- 修复「发送测试通知」一次点击触发 5 个智能体完成事件、语音重复播报的问题：测试通知现在只代表一轮演示完成，不影响真实会话轮次。
- 修复最小化中的智能体窗口被反复最小化而不是恢复的问题：选择目标窗口时优先匹配最小化/恢复中的窗口，并修正恢复后的置前逻辑；被收起的娱乐窗口恢复时不会覆盖智能体目标位置。
- 打包版使用 Edge `--app` 无边框窗口启动；修复打包后页面空白或无法加载的问题。
- DSH `turn/start`、`turn/end` 生命周期按真实事件格式接入，成功/失败/取消区分处理。
- 「自动监听」缺口：DSH 通过官方插件，ZCode 通过 Stop Hook；其他智能体不夸大能力，仍使用外部信号或手动完成标记。

- 微信通道为个人微信桥接（非官方开放平台），登录态、消息可达性与风控取决于微信侧；二维码登录需要手机微信真实扫码，无法自动化验证。当前未实现 QQ 语音电话/微信语音通话；提醒形式为桌面 HUD + 语音播报 + 微信文字消息。
- 多个智能体同时完成时按屏幕宽度最多三栏分屏；更多窗口只提示不排列。
- 语音依赖系统已安装的中文 SAPI 音色。
- **请把程序安装/解压到纯英文（ASCII）路径**，例如默认的 `%LOCALAPPDATA%\Programs\AIWatch`；放在含中文的路径下时，Windows SAPI 可能枚举不到音频输出，表现为试听报错或没有声音。
- 安装包由 Inno Setup 生成；部分系统受 TEMP 目录权限/安全软件限制时可能无法创建临时目录，此时请使用绿色版 ZIP。
- 娱乐 App 识别基于进程名 + 标题正则，默认清单可能需要按你的实际安装调整（例如抖音可能为 `douyin.exe`）。

## 目录结构

```text
aiwatch-v2/
  aiwatch/            # 源码（core / services / ui / runtime*.py / app_v2.py）
    web/              # 界面（index.html + styles.css + app.js，无外部依赖）
  assets/             # 图标
  hooks/              # ZCode Stop 钩子脚本
  wechat_bridge/      # Node 微信桥接（依赖由 npm ci 安装，不提交 node_modules）
  installer/          # Inno Setup 脚本
  tests/              # pytest 测试
  tools/              # 验收脚本
  build.ps1           # 一键构建
```

## 参与贡献

欢迎提交 Issue 和 Pull Request。提交前请先删除或脱敏 `config.json`、`plugin.json`、`data/`、Cookie、token、日志、安装包和个人路径；安全和隐私边界见 [SECURITY.md](SECURITY.md)。

## 许可证

本项目使用 [MIT License](LICENSE)。`wechat_bridge` 通过 npm 使用的第三方依赖（包括 `@tencent-weixin/openclaw-weixin`）遵循各自许可证；本项目不隶属于腾讯、微信、TRAE、DeepSeek、ZCode、OpenAI 或 Anthropic，相关名称仅用于说明兼容对象。
