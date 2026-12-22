; TalliUpper Windows installer (RL-103). Built by installer\build.ps1, which
; prepares installer\build\python (with every package installed),
; installer\build\models (OCR models) and installer\build\constraints.txt first.
; The setup file is standalone: nothing is downloaded during setup (RL-137,
; Microsoft Store policy 10.2.9).
;
; Layout on the person's computer:
;   %LOCALAPPDATA%\Programs\TalliUpper\app      app code (replaced on update)
;   %LOCALAPPDATA%\Programs\TalliUpper\python   private Python 3.12 + packages
;   %LOCALAPPDATA%\Programs\TalliUpper\models   OCR models (RL-137)
;   %LOCALAPPDATA%\Programs\TalliUpper\tools    launch / stop / package scripts
;   %LOCALAPPDATA%\TalliUpper\data              receipts and settings (kept)
;   %LOCALAPPDATA%\TalliUpper\models            OCR models of setups before RL-137 (kept, unused)
;   %LOCALAPPDATA%\TalliUpper\logs              logs

#ifndef AppVersion
  #define AppVersion "0.0.0-dev"
#endif
#ifndef PythonVersion
  #define PythonVersion "3.12.10"
#endif

#define AppName "TalliUpper"
; Single-quoted so ISPP copies them as is. The doubled double quotes become
; one double quote when Inno Setup reads the Parameters value.
#define PowerShell '{sys}\WindowsPowerShell\v1.0\powershell.exe'
#define LaunchParams '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\tools\Launch-TalliUpper.ps1""'
#define StopParams '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\tools\Stop-TalliUpper.ps1""'
; Only the Start menu shortcut shows the "stopped / was not running" message (RL-113).
#define StopShortcutParams StopParams + ' -ShowMessage'

[Setup]
AppId={{5FAA10C1-4520-4B64-B34B-25449C3B9EC4}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=210 Imagination Works LLC
AppPublisherURL=https://talliupper.com
AppSupportURL=https://talliupper.com
; Per-user install: no administrator prompt.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#AppName}
; Fixed folder, so uninstall can never remove the receipts folder by mistake.
DisableDirPage=yes
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
InfoBeforeFile=setup-info.txt
OutputDir=Output
OutputBaseFilename=TalliUpper-Setup-{#AppVersion}
SetupIconFile=talliupper.ico
UninstallDisplayIcon={app}\talliupper.ico
UninstallDisplayName={#AppName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
Compression=lzma2/max
SolidCompression=yes
; About 1 GB of packages and models: compress in a separate 64-bit process
; so the compiler does not run out of memory (RL-137).
LZMAUseSeparateProcess=yes
WizardStyle=modern
; Setup stops TalliUpper itself (PrepareToInstall), only this installed copy.
CloseApplications=no
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
Name: "startup"; Description: "Start TalliUpper in the background when I sign in to Windows"; Flags: unchecked

[InstallDelete]
; Before 0.2.1 the start shortcut was named just "TalliUpper" (RL-113).
Type: files; Name: "{autoprograms}\{#AppName}\{#AppName}.lnk"
; Same for the optional desktop shortcut, replaced only when it is ticked again.
Type: files; Name: "{autodesktop}\{#AppName}.lnk"; Tasks: desktopicon
; Old app files are removed first, so files deleted in a newer version do not linger.
Type: filesandordirs; Name: "{app}\app"
; The private Python and its packages come whole from the setup file (RL-137),
; so replace them every time: packages dropped in a newer version do not linger.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\models"

[Files]
Source: "build\python\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "build\models\*"; DestDir: "{app}\models"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "build\constraints.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\app.py"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\requirements*.txt"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}\app"; Flags: ignoreversion
; The person may opt in to Streamlit usage statistics by editing this file; keep their choice on updates (RL-112).
Source: "..\.streamlit\config.toml"; DestDir: "{app}\app\.streamlit"; Flags: onlyifdoesntexist
Source: "..\receipt_reader\*"; DestDir: "{app}\app\receipt_reader"; Excludes: "__pycache__,*.pyc"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\assets\*"; DestDir: "{app}\app\assets"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\sample_data\*"; DestDir: "{app}\app\sample_data"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "Launch-TalliUpper.ps1"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "Stop-TalliUpper.ps1"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "Install-Packages.ps1"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "talliupper.ico"; DestDir: "{app}"; Flags: ignoreversion
; Shortcut icons with a Go / Stop badge, made by scripts\make_shortcut_icons.py (RL-113).
Source: "talliupper-start.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "talliupper-stop.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}\Start TalliUpper"; Filename: "{#PowerShell}"; Parameters: "{#LaunchParams}"; WorkingDir: "{app}"; IconFilename: "{app}\talliupper-start.ico"; Comment: "Start TalliUpper and open it in your browser"; Flags: runminimized
Name: "{autoprograms}\{#AppName}\Stop TalliUpper"; Filename: "{#PowerShell}"; Parameters: "{#StopShortcutParams}"; WorkingDir: "{app}"; IconFilename: "{app}\talliupper-stop.ico"; Comment: "Stop TalliUpper running in the background"; Flags: runminimized
Name: "{autodesktop}\Start TalliUpper"; Filename: "{#PowerShell}"; Parameters: "{#LaunchParams}"; WorkingDir: "{app}"; IconFilename: "{app}\talliupper-start.ico"; Comment: "Start TalliUpper and open it in your browser"; Flags: runminimized; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{#PowerShell}"; Parameters: "{#LaunchParams} -NoBrowser"; WorkingDir: "{app}"; IconFilename: "{app}\talliupper.ico"; Flags: runminimized; Tasks: startup

[Run]
Filename: "{#PowerShell}"; Parameters: "{#LaunchParams}"; WorkingDir: "{app}"; Description: "Open TalliUpper now"; Flags: postinstall nowait skipifsilent runhidden

[UninstallRun]
Filename: "{#PowerShell}"; Parameters: "{#StopParams}"; Flags: runhidden waituntilterminated; RunOnceId: "StopTalliUpper"

[UninstallDelete]
; Packages pip installed and Python caches are not in Inno's file list.
; Receipts are NOT here: they live in {localappdata}\TalliUpper.
Type: filesandordirs; Name: "{app}"

[Code]
function DataRoot(): String;
begin
  Result := ExpandConstant('{localappdata}\TalliUpper');
end;

function RunTool(const Script, Params: String; ShowCmd: Integer; var ResultCode: Integer): Boolean;
begin
  Result := Exec(ExpandConstant('{#PowerShell}'),
    '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\tools\') + Script + '" ' + Params,
    ExpandConstant('{app}'), ShowCmd, ewWaitUntilTerminated, ResultCode);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  // Updating: stop the running installed copy so its files can be replaced.
  if FileExists(ExpandConstant('{app}\tools\Stop-TalliUpper.ps1')) then
    RunTool('Stop-TalliUpper.ps1', '', SW_HIDE, Code);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
  WindowMode: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    // RL-137: the packages and OCR models came with this setup file, so this
    // only checks that they load (no download). If they somehow do not,
    // Install-Packages.ps1 repairs them with pip, which needs internet.
    WizardForm.StatusLabel.Caption := 'Checking the local OCR engine. This takes about a minute...';
    WizardForm.FilenameLabel.Caption := '';
    WindowMode := SW_HIDE;
    if (not RunTool('Install-Packages.ps1', '-InstallDir "' + ExpandConstant('{app}') + '" -SkipModels', WindowMode, Code)) or (Code <> 0) then
      SuppressibleMsgBox('TalliUpper was installed, but its OCR engine did not load and could not be repaired right now.' + #13#10#13#10 +
        'Connect to the internet and open TalliUpper. It will try the repair again.' + #13#10#13#10 +
        'Details: ' + DataRoot() + '\logs\install-packages.log',
        mbInformation, MB_OK, IDOK);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and DirExists(DataRoot()) and (not UninstallSilent) then
  begin
    if MsgBox('TalliUpper was removed.' + #13#10#13#10 +
      'Do you also want to delete your saved receipts, settings and downloaded OCR models?' + #13#10 +
      DataRoot() + #13#10#13#10 +
      'Choose No to keep them (recommended). If you install TalliUpper again, your receipts will still be there.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(DataRoot(), True, True, True);
  end;
end;
