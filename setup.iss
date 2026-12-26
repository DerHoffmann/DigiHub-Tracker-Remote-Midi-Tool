; Inno Setup Skript fuer das Pult-Programm. Aufruf ueber build.bat (setzt die Version).
; Installiert nur fuer den angemeldeten Benutzer, ohne Administratorrechte.

#define AppExe "DigiHub-Tracker-Remote-Midi-Tool.exe"
; Name bis Version 1.1.0. AppId, Autostart-Eintrag und Einstellungsordner sind gleich geblieben, damit ein Update alles behaelt.
#define AltExe "DigiHub-Pult.exe"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{B1D0B0A5-5E0C-4F0E-9C1B-6E1C6B0F2A47}
AppName=DigiHub-Tracker-Remote-Midi-Tool
AppVersion={#AppVersion}
AppPublisher=DigiHub
DefaultDirName={autopf}\DigiHub-Tracker-Remote-Midi-Tool
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName=DigiHub-Tracker-Remote-Midi-Tool
OutputDir=dist
OutputBaseFilename=DigiHub-Tracker-Remote-Midi-Tool_Setup_{#AppVersion}
SetupIconFile=pult\pult.ico
WizardStyle=modern dark
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=no

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
de.Autostart=Mit Windows starten (neben der Uhr)
en.Autostart=Start with Windows (next to the clock)
de.Desktop=Verknüpfung auf dem Desktop
en.Desktop=Desktop shortcut
de.Loeschen=Auch Adresse, Schlüssel und Protokoll dieses Pults löschen?
en.Loeschen=Also delete this desk's address, key and log?

[Tasks]
Name: "autostart"; Description: "{cm:Autostart}"
Name: "desktop"; Description: "{cm:Desktop}"; Flags: unchecked

[InstallDelete]
Type: files; Name: "{app}\{#AltExe}"
Type: files; Name: "{autoprograms}\DigiHub Pult.lnk"
Type: files; Name: "{autodesktop}\DigiHub Pult.lnk"

[UninstallDelete]
; Reste eines Updates aus dem Programm (pult\update.py)
Type: files; Name: "{app}\{#AppExe}.alt"
Type: files; Name: "{app}\{#AppExe}.neu"

[Files]
Source: "dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\DigiHub-Tracker-Remote-Midi-Tool"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\DigiHub-Tracker-Remote-Midi-Tool"; Filename: "{app}\{#AppExe}"; Tasks: desktop

[Registry]
; Derselbe Eintrag wie der Knopf "Mit Windows starten" im Programm (pult\fenster.py)
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "DigiHubPult"; ValueData: """{app}\{#AppExe}"" --minimiert"; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,DigiHub-Tracker-Remote-Midi-Tool}"; Flags: nowait postinstall skipifsilent

[Code]
procedure Beenden;
var Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM {#AppExe}', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if Code = 0 then Sleep(1000);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM {#AltExe}', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if Code = 0 then Sleep(1000);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Beenden;
  Result := '';
end;

procedure CurStepChanged(Step: TSetupStep);
var Wert: String;
begin
  { Autostart zeigt noch auf die alte exe: auf die neue umstellen }
  if (Step = ssPostInstall) and RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'DigiHubPult', Wert) then
    if Pos('{#AltExe}', Wert) > 0 then
      RegWriteStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'DigiHubPult', ExpandConstant('"{app}\{#AppExe}" --minimiert'));
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then begin
    Beenden;
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'DigiHubPult');
  end;
  if (Step = usPostUninstall) and not UninstallSilent then
    if MsgBox(ExpandConstant('{cm:Loeschen}'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{localappdata}\DigiHubPult'), True, True, True);
end;
