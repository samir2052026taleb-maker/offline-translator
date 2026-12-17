; Inno Setup script: builds OfflineTranslator-Setup.exe from dist\OfflineTranslator
#define AppVersion GetEnv("APP_VERSION")
[Setup]
AppName=Offline Translator
AppVersion={#AppVersion}
AppPublisher=Samir
DefaultDirName={localappdata}\Programs\OfflineTranslator
DefaultGroupName=Offline Translator
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=OfflineTranslator-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\OfflineTranslator.exe

[Files]
Source: "..\dist\OfflineTranslator\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Offline Translator"; Filename: "{app}\OfflineTranslator.exe"
Name: "{userdesktop}\Offline Translator"; Filename: "{app}\OfflineTranslator.exe"; Tasks: desktopicon

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"

[Run]
Filename: "{app}\OfflineTranslator.exe"; Description: "Start Offline Translator"; Flags: nowait postinstall skipifsilent
