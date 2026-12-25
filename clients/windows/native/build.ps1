param([string]$Repo=(Resolve-Path "$PSScriptRoot\..\..\..").Path,
      [string]$Work=(Join-Path $env:TEMP "freefall-native-build"),
      [string]$Output=$Work, [switch]$Runtime, [switch]$Installer, [switch]$Smoke)
$ErrorActionPreference="Stop"
$stage=Join-Path $Work stage
$cache=Join-Path $Work cache
New-Item -ItemType Directory -Force -Path $stage,$cache,$Output | Out-Null
$py=Join-Path $Repo ".venv\Scripts\python.exe"
if ($Runtime) {
    if (!(Test-Path "$cache\tr.zip")) {
        Invoke-WebRequest "https://alphacephei.com/vosk/models/vosk-model-small-tr-0.3.zip" -OutFile "$cache\tr.zip"
    }
    if (!(Test-Path "$cache\vosk-0.3.45-py3-none-win_amd64.whl")) {
        # pip writes notices to stderr; under Stop, PowerShell 5.1 would treat them as a failure.
        $ErrorActionPreference="Continue"
        & $py -m pip download vosk==0.3.45 --no-deps --only-binary=:all: -d $cache 2>$null
        $ErrorActionPreference="Stop"
        if($LASTEXITCODE){throw "pip download failed"}
    }
    $fish="stockfish-windows-x86-64-universal.zip"
    if (!(Test-Path "$cache\$fish")) {
        Invoke-WebRequest "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/$fish" -OutFile "$cache\$fish"
    }
    & $py "$PSScriptRoot\package.py" $Repo $stage $cache
    if($LASTEXITCODE){throw "Runtime failed"}
}
foreach ($name in "bridge.py","speech.py","ear.py","keys.py","pen.py","board.py","strong.py","tetris.py","files.py","alarms.py","maker.py","art.py","music.py","apps.py","tone.py","doctor.py","routines.py","desks.py","papers.py","ooxml.py","photo.py","video.py","captions.py","winapps.py","uia.py","quick.py","puzzles.py","memory.py","chess_play.py","finger.py","signin.py","reading.py","pcinfo.py","webpage.py") {
    Copy-Item -LiteralPath "$PSScriptRoot\$name" -Destination "$stage\engine\$name"
}
New-Item -ItemType Directory -Force -Path "$stage\fonts" | Out-Null
Copy-Item -Path "$PSScriptRoot\fonts\*" -Destination "$stage\fonts"
$fw="$env:windir\Microsoft.NET\Framework64\v4.0.30319"
$ref="mscorlib","System","System.Core","System.Drawing","System.Windows.Forms","System.Web.Extensions","System.Xaml","System.Xml","WPF\PresentationCore","WPF\PresentationFramework","WPF\WindowsBase"
$refs=$ref | ForEach-Object {"/r:$fw\$_.dll"}
$sdk=(dotnet --version).Trim()
$compiler="$env:ProgramFiles\dotnet\sdk\$sdk\Roslyn\bincore\csc.dll"
$sources=Get-ChildItem -Path "$PSScriptRoot\*.cs" | ForEach-Object FullName
& dotnet $compiler /nologo /nostdlib /target:winexe /platform:x64 /optimize+ /utf8output $refs $sources "/win32icon:$PSScriptRoot\Kuzgun.ico" "/resource:$PSScriptRoot\Composer.xaml,Composer.xaml" "/resource:$PSScriptRoot\Kuzgun.ico,Kuzgun.ico" "/out:$stage\Kuzgun.exe"
if($LASTEXITCODE){throw "Build failed"}
# The UI Automation reader the engine runs (uia.py): its own small console exe.
$uiaRefs="mscorlib","System","System.Core","System.Web.Extensions","WPF\WindowsBase","WPF\UIAutomationClient","WPF\UIAutomationTypes" | ForEach-Object {"/r:$fw\$_.dll"}
& dotnet $compiler /nologo /nostdlib /target:exe /platform:x64 /optimize+ /utf8output $uiaRefs "$PSScriptRoot\uia\Uia.cs" "$PSScriptRoot\uia\Sound.cs" "/out:$stage\engine\kuzgun-uia.exe"
if($LASTEXITCODE){throw "UIA helper build failed"}
# The video helper (video.py): Windows' own editor.
$winmd="Windows.Foundation","Windows.Media","Windows.Storage","Windows.Graphics","Windows.UI" | ForEach-Object {"/r:$env:windir\System32\WinMetadata\$_.winmd"}
$videoRefs="mscorlib","System","System.Core","System.Web.Extensions","System.Runtime","System.Runtime.WindowsRuntime","System.Runtime.InteropServices.WindowsRuntime","System.Threading.Tasks","System.ObjectModel","System.Collections" | ForEach-Object {"/r:$fw\$_.dll"}
& dotnet $compiler /nologo /nostdlib /target:exe /platform:x64 /optimize+ /utf8output $videoRefs $winmd "$PSScriptRoot\video\Video.cs" "/out:$stage\engine\kuzgun-video.exe"
if($LASTEXITCODE){throw "Video helper build failed"}
if ($Smoke) {
    & dotnet $compiler /nologo /nostdlib /target:exe /main:Smoke /platform:x64 /optimize+ /utf8output $refs $sources "$PSScriptRoot\tests\Smoke.cs" "/win32icon:$PSScriptRoot\Kuzgun.ico" "/resource:$PSScriptRoot\Composer.xaml,Composer.xaml" "/resource:$PSScriptRoot\Kuzgun.ico,Kuzgun.ico" "/out:$Work\Smoke.exe"
    if($LASTEXITCODE){throw "Smoke build failed"}
}
if ($Installer) {
    & "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" /Qp "/DStage=$stage" "/O$Output" "$PSScriptRoot\setup.iss"
    if($LASTEXITCODE){throw "Inno Setup failed"}
}
