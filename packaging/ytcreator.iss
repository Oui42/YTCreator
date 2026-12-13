; Inno Setup script: installer for the packaged program (dist\YTCreator from PyInstaller).
; Built by scripts\build.ps1, which passes the version: ISCC /DAppVersion=0.1.0 packaging\ytcreator.iss
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6D4AFF00-7C5C-4F2A-9B1E-59544352454F}
AppName=YTCreator
AppVersion={#AppVersion}
AppPublisher=YTCreator
DefaultDirName={localappdata}\Programs\YTCreator
DefaultGroupName=YTCreator
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=YTCreator-{#AppVersion}-setup
SetupIconFile=..\backend\app\desktop\assets\ytcreator.ico
UninstallDisplayIcon={app}\YTCreator.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "polish"; MessagesFile: "compiler:Languages\Polish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\YTCreator\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\YTCreator"; Filename: "{app}\YTCreator.exe"
Name: "{userdesktop}\YTCreator"; Filename: "{app}\YTCreator.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\YTCreator.exe"; Description: "{cm:LaunchProgram,YTCreator}"; Flags: nowait postinstall skipifsilent

; User data (database, models, logs) stays in %LOCALAPPDATA%\YTCreator — uninstalling keeps it.
