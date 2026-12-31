; Inno Setup 6 script. Run it through packaging\build.ps1, which passes AppVersion.
; Installs for the current user, without an administrator password, unless someone chooses to install it for everyone.
#ifndef AppVersion
  #error Run packaging\build.ps1, or pass /DAppVersion=x.y.z
#endif

[Setup]
AppId={{CC21B44B-13EA-47D8-920F-F35B5C897D40}
AppName=WebInsights
AppVersion={#AppVersion}
AppVerName=WebInsights {#AppVersion}
AppPublisher=Uzair Jones
AppPublisherURL=https://github.com/UzairJones/WebInsights
AppSupportURL=https://github.com/UzairJones/WebInsights/issues
VersionInfoVersion={#AppVersion}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
DefaultDirName={autopf}\WebInsights
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=WebInsights-{#AppVersion}-setup
SetupIconFile=..\webinsights\webinsights.ico
WizardSmallImageFile=installer.png
UninstallDisplayIcon={app}\WebInsights.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Files of the version being replaced
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\WebInsights\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\WebInsights"; Filename: "{app}\WebInsights.exe"
Name: "{autodesktop}\WebInsights"; Filename: "{app}\WebInsights.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\WebInsights.exe"; Description: "{cm:LaunchProgram,WebInsights}"; Flags: nowait postinstall skipifsilent
