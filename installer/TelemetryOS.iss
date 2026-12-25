; TelemetryOS Hardware Core — Inno Setup installer script
; Build with:  ISCC.exe /DStageDir="..\build\stage" installer\TelemetryOS.iss
; StageDir layout:
;   SystemMonitor.exe, _internal\...        (PyInstaller onedir build)
;   sensors\SystemMonitorSensors.exe + DLLs + PawnIO_setup.exe

#ifndef MyAppVersion
  #define MyAppVersion "9.2.1"
#endif
#ifndef StageDir
  #define StageDir "..\build\stage"
#endif
#ifndef OutputDir
  #define OutputDir "..\release"
#endif

#define MyAppName "TelemetryOS Hardware Core"
#define MyAppShortName "TelemetryOS"
#define MyAppPublisher "Amir Zarrabi"
#define MyAppURL "https://github.com/amir-osburne/telemetry-os-hardware-core"
#define MyAppExeName "SystemMonitor.exe"
#define ServiceName "TelemetryOSSensors"

[Setup]
; A unique AppId keeps upgrades and uninstall consistent across versions.
AppId={{8E5B2E1A-9E0D-4B4E-9F0B-3E7D6C1A2B4F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
VersionInfoVersion={#MyAppVersion}.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} Setup
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}.0
DefaultDirName={autopf}\{#MyAppShortName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=TelemetryOS-Setup-{#MyAppVersion}
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
LicenseFile=..\LICENSE
InfoBeforeFile=..\installer\BEFORE.txt
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardSizePercent=110
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "autostart"; Description: "Start TelemetryOS automatically when I sign in to Windows"; GroupDescription: "Startup:"; Flags: checkedonce
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "{#StageDir}\SystemMonitor.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#StageDir}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#StageDir}\sensors\*"; DestDir: "{app}\sensors"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKLM; Subkey: "SOFTWARE\TelemetryOS"; ValueType: string; ValueName: "InstallDir"; ValueData: "{app}"; Flags: uninsdeletekey
Root: HKLM; Subkey: "SOFTWARE\TelemetryOS"; ValueType: string; ValueName: "Version"; ValueData: "{#MyAppVersion}"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "TelemetryOS"; ValueData: """{app}\{#MyAppExeName}"" --autostart"; Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM {#MyAppExeName}"; Flags: runhidden waituntilterminated; RunOnceId: "StopWidget"
Filename: "{cmd}"; Parameters: "/C net stop {#ServiceName} >nul 2>&1 & ""{sys}\sc.exe"" delete {#ServiceName} >nul 2>&1"; Flags: runhidden waituntilterminated; RunOnceId: "RemoveSensorService"

[UninstallDelete]
Type: filesandordirs; Name: "{commonappdata}\TelemetryOS"

[Code]
const
  SensorServiceName = 'TelemetryOSSensors';
  PawnIoRegKey = 'SYSTEM\CurrentControlSet\Services\PawnIO';

function ExecHidden(const FileName, Params: string): Integer;
var
  R: Integer;
begin
  if not Exec(FileName, Params, '', SW_HIDE, ewWaitUntilTerminated, R) then
    R := -1;
  Result := R;
end;

procedure KillWidgetProcesses();
begin
  ExecHidden(ExpandConstant('{sys}\taskkill.exe'), '/F /IM SystemMonitor.exe');
  ExecHidden(ExpandConstant('{sys}\taskkill.exe'), '/F /IM SystemMonitorSensors.exe');
end;

procedure RemoveOldService();
begin
  ExecHidden(ExpandConstant('{cmd}'), '/C net stop ' + SensorServiceName + ' >nul 2>&1');
  ExecHidden(ExpandConstant('{sys}\sc.exe'), 'delete ' + SensorServiceName);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  AppDir, SensorExe, PawnSetup: string;
  R: Integer;
begin
  if CurStep = ssInstall then
  begin
    { Upgrade path: stop the widget / old helper and clear legacy leftovers. }
    KillWidgetProcesses();
    RemoveOldService();
    DelTree(ExpandConstant('{localappdata}\TelemetryOS\sensors'), True, True, True);
    DeleteFile(ExpandConstant('{localappdata}\TelemetryOS\sensors.json'));
    { Older builds wrote the startup entry machine-wide; keep only the per-user one. }
    RegDeleteValue(HKEY_LOCAL_MACHINE, 'Software\Microsoft\Windows\CurrentVersion\Run', 'TelemetryOS');
  end
  else if CurStep = ssPostInstall then
  begin
    AppDir := ExpandConstant('{app}');
    SensorExe := AppDir + '\sensors\SystemMonitorSensors.exe';
    PawnSetup := AppDir + '\sensors\PawnIO_setup.exe';

    { Signed PawnIO driver: installed once here, never at runtime by the widget. }
    if (not RegKeyExists(HKEY_LOCAL_MACHINE, PawnIoRegKey)) and FileExists(PawnSetup) then
    begin
      Log('Installing PawnIO driver...');
      ExecHidden(PawnSetup, '-install -silent');
    end
    else
      Log('PawnIO driver already present or setup missing.');

    { Fresh service state directory (service recreates it with locked-down ACLs). }
    DelTree(ExpandConstant('{commonappdata}\TelemetryOS'), True, True, True);

    Log('Creating TelemetryOS sensor service...');
    R := ExecHidden(ExpandConstant('{sys}\sc.exe'),
      'create ' + SensorServiceName + ' binPath= "\"' + SensorExe + '\" --service" start= auto DisplayName= "TelemetryOS Hardware Sensor Service"');
    if R <> 0 then
    begin
      MsgBox('The TelemetryOS sensor service could not be created (sc.exe error ' + IntToStr(R) + ').' + #13#10 +
             'Live temperatures will be unavailable until this is fixed.', mbError, MB_OK);
      Exit;
    end;
    ExecHidden(ExpandConstant('{sys}\sc.exe'),
      'description ' + SensorServiceName + ' "Reads CPU/GPU temperatures, clocks, fan and power for the TelemetryOS desktop widget."');
    ExecHidden(ExpandConstant('{sys}\sc.exe'),
      'failure ' + SensorServiceName + ' reset= 86400 actions= restart/5000/restart/10000/restart/30000');
    R := ExecHidden(ExpandConstant('{sys}\sc.exe'), 'start ' + SensorServiceName);
    if R <> 0 then
    begin
      MsgBox('The TelemetryOS sensor service was installed but did not start (sc.exe error ' + IntToStr(R) + ').' + #13#10 +
             'Windows will try to start it again automatically.', mbInformation, MB_OK);
    end;
    Log('Sensor service setup finished.');
  end;
end;
