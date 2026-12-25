[Setup]
AppId=FreefallNativeWindows
AppName=Kuzgun
AppVersion=0.6.0
AppPublisher=Kuzgun (local Windows build)
DefaultDirName={localappdata}\Programs\FreefallNative
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
OutputBaseFilename=Kuzgun-Windows-x64-Setup
SetupIconFile=Kuzgun.ico
UninstallDisplayIcon={app}\Kuzgun.exe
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
; What the program was called before: its files and shortcuts go when the new one comes
[InstallDelete]
Type: files; Name: "{app}\Freefall.exe"; Check: not IsVerification
Type: files; Name: "{app}\engine\freefall-uia.exe"; Check: not IsVerification
Type: files; Name: "{app}\engine\freefall-video.exe"; Check: not IsVerification
Type: files; Name: "{userprograms}\Freefall.lnk"; Check: not IsVerification
Type: files; Name: "{userdesktop}\Freefall.lnk"; Check: not IsVerification
[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{userprograms}\Kuzgun"; Filename: "{app}\Kuzgun.exe"; Check: not IsVerification
Name: "{userdesktop}\Kuzgun"; Filename: "{app}\Kuzgun.exe"; Check: not IsVerification
[Run]
Filename: "{app}\Kuzgun.exe"; Description: "Kuzgun"; Flags: nowait postinstall skipifsilent
; The Windows task that opens Kuzgun for a timed task (routines.py)
[UninstallRun]
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /F /TN ""Kuzgun zamanli isler"""; Flags: runhidden; RunOnceId: "zamanli"
[Code]
function IsVerification: Boolean;
begin
  Result := ExpandConstant('{param:VerifyOnly|0}') = '1';
end;
