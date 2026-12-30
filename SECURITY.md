# 安全与隐私

AIWatch 是一个本地桌面工具，会读取窗口标题、保存任务摘要，并可能连接到你的个人微信账号。请不要在 Issue、Pull Request、截图或日志中公开以下内容：

- `%LOCALAPPDATA%\AIWatch2\config.json`、`plugin.json`、`ui.json`；
- `signal.token`、QQ/OneBot `access_token`、`app_secret` 等任何凭据；
- `data/`、`wechat/state/`、`edge-profile/`、`aiwatch.db`、运行日志和导出配置；
- 含个人路径、姓名、二维码、真实任务内容的屏幕截图。

## 报告漏洞

请通过本仓库 GitHub 页面上的 **Security → Report a vulnerability** 私密提交，不要先公开 Issue。报告中请写清受影响版本、复现条件和潜在影响，使用测试 token 或脱敏日志。

## 设计边界

- HTTP 事件接口与 UI API 只应监听回环地址，并使用本机随机 token；不要把端口、token 或反向代理暴露到公网。
- 微信桥接依赖第三方 npm 包与微信侧登录态，不属于官方开放平台；使用前请阅读其许可证与风险说明。
- 娱乐 App 只会被最小化，不会被结束进程；系统权限、UAC、安全软件可能限制窗口控制、开机自启或热键。
- 本仓库不会请求或代替你上传真实任务内容、账号或身份材料。

