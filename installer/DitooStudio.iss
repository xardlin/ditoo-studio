; Ditoo Studio Windows x64 Setup Script (Inno Setup 6)
; Per-user install ({localappdata}\Programs\DitooStudio), no admin required.
; Keeps mutable data/versions/logs/webview2 safely in {localappdata}\DitooStudio.

#ifndef MyAppVersion
  #define MyAppVersion "1.4.0"
#endif

#ifndef SourceDir
  #define SourceDir "..\..\..\out\ditoo_desktop\stage_installed"
#endif

#ifndef OutputDir
  #define OutputDir "..\..\..\out\ditoo_releases\v1.4.0"
#endif

[Setup]
AppId={{C94A2F7B-5E12-4F8B-A10E-D170057AD100}
AppName=Ditoo Studio
AppVersion={#MyAppVersion}
AppVerName=Ditoo Studio {#MyAppVersion}
AppPublisher=Ditoo Studio
AppPublisherURL=https://github.com/xardlin/ditoo-studio
AppSupportURL=https://t.me/Divolesyabot
DefaultDirName={localappdata}\Programs\DitooStudio
DefaultGroupName=Ditoo Studio
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename=DitooStudio-Setup-v{#MyAppVersion}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
AppMutex=DitooStudioShellMutex
CloseApplications=yes
RestartApplications=no
SetupIconFile=..\docs\assets\ditoo-studio.ico
UninstallDisplayIcon={app}\DitooStudio.exe

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce
Name: "autostart"; Description: "Запускать Ditoo Studio автоматически (тихо в трее)"; GroupDescription: "Дополнительные параметры:"; Flags: checkedonce

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
Name: "{localappdata}\DitooStudio\data"; Flags: uninsneveruninstall

[Icons]
Name: "{group}\Ditoo Studio"; Filename: "{app}\DitooStudio.exe"; IconFilename: "{app}\docs\assets\ditoo-studio.ico"
Name: "{group}\Удалить Ditoo Studio"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Ditoo Studio"; Filename: "{app}\DitooStudio.exe"; IconFilename: "{app}\docs\assets\ditoo-studio.ico"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "DitooStudio"; ValueData: """{app}\DitooStudio.exe"" --minimized"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\DitooStudio.exe"; Description: "{cm:LaunchProgram,Ditoo Studio}"; Flags: nowait postinstall skipifsilent

[Code]
procedure StopRunningDitoo();
var
  ResultCode: Integer;
  ExePath: String;
begin
  ExePath := ExpandConstant('{app}\DitooStudio.exe');
  if FileExists(ExePath) then
    Exec(ExePath, '--exit', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(500);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  NeedsRestart := False;
  StopRunningDitoo();
end;

function InitializeUninstall(): Boolean;
begin
  StopRunningDitoo();
  Result := True;
end;
