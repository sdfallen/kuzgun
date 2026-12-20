[Setup]
AppId=FreefallNativeWindows
AppName=Freefall
AppVersion=0.3.0.3
AppPublisher=Freefall contributors (local Windows build)
DefaultDirName={localappdata}\Programs\FreefallNative
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
OutputBaseFilename=Freefall-Windows-x64-Setup
SetupIconFile=Freefall.ico
UninstallDisplayIcon={app}\Freefall.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
Uninstallable=not IsVerification
CreateUninstallRegKey=not IsVerification
UsePreviousAppDir=no
UsePreviousTasks=no
[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{userprograms}\Freefall"; Filename: "{app}\Freefall.exe"; Check: not IsVerification
Name: "{userdesktop}\Freefall"; Filename: "{app}\Freefall.exe"; Check: not IsVerification
[Run]
Filename: "{app}\Freefall.exe"; Description: "Freefall"; Flags: nowait postinstall skipifsilent
[Code]
function IsVerification: Boolean;
begin
  Result := ExpandConstant('{param:VerifyOnly|0}') = '1';
end;
