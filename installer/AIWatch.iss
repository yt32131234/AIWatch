; AIWatch 2.0 Quiet Orbit 安装包（Inno Setup 7）
; 由 build.ps1 调用：ISCC.exe /DMyAppVersion=2.0.0 installer\AIWatch.iss
; 依赖 build\dist\AIWatch\ 里 PyInstaller 的 onedir 产物。

#ifndef MyAppVersion
  #define MyAppVersion "2.0.0"
#endif

#define MyAppName "AIWatch"
#define MyAppExe "AIWatch.exe"
#define MyAppPublisher "AIWatch"

[Setup]
AppId={{7E1B6A52-9C3F-4F0E-9B7A-2D6C41F0A8C1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion} Quiet Orbit
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\AIWatch
DefaultGroupName=AIWatch
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=AIWatch-{#MyAppVersion}-Setup
SetupIconFile=..\assets\aiwatch.ico
UninstallDisplayIcon={app}\{#MyAppExe}
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"
Name: "autostart"; Description: "开机自动启动（静默运行，不打扰）"; GroupDescription: "启动选项:"

[Files]
Source: "..\build\dist\AIWatch\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\AIWatch"; Filename: "{app}\{#MyAppExe}"
Name: "{group}\卸载 AIWatch"; Filename: "{uninstallexe}"
Name: "{userdesktop}\AIWatch"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "AIWatch"; ValueData: """{app}\{#MyAppExe}"" --minimized"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "立即运行 AIWatch"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

; ---- Inno Setup 不带简体中文语言文件，这里覆盖关键文案 ----
[Messages]
SetupAppTitle=安装 - %1
SetupWindowTitle=安装 - %1
WelcomeLabel1=欢迎安装 [name]
WelcomeLabel2=将把 [name/ver] 安装到你的电脑。%n%nAIWatch 监视 AI 智能体的完成事件：任务一完成就收起你正在刷的娱乐 App、把智能体带回前台，并通过语音和微信叫你回来。
SelectDirLabel3=选择 AIWatch 的安装位置。
SelectDirBrowseLabel=点「下一步」继续，或点「浏览」换个目录。
SelectStartMenuFolderLabel3=选择开始菜单文件夹。
ReadyLabel1=准备就绪，可以开始安装了。
ReadyLabel2a=点「安装」开始复制文件；想改点什么就点「上一步」。
InstallingLabel=正在安装 [name]，请稍等…
FinishedHeadingLabel=[name] 安装完成
FinishedLabelNoIcons=安装完成。从开始菜单或桌面图标启动 AIWatch，它会缩在托盘里。
FinishedLabel=安装完成。点「完成」退出；建议保持勾选「立即运行 AIWatch」。
ButtonNext=下一步(&N) >
ButtonBack=< 上一步(&B)
ButtonInstall=安装(&I)
ButtonCancel=取消
ButtonFinish=完成(&F)
ButtonBrowse=浏览(&B)...
ButtonYes=&是
ButtonNo=&否
ButtonOK=确定
ExitSetupMessage=还没安装完。确定要退出吗？
ConfirmUninstall=确定要卸载 %1 吗？
UninstalledAll=AIWatch 已卸载。
StatusUninstalling=正在卸载 %1...
