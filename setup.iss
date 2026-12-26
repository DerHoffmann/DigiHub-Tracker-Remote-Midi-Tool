; Inno Setup Skript fuer das Pult-Programm. Aufruf ueber build.bat (setzt die Version).
; Installiert nur fuer den angemeldeten Benutzer, ohne Administratorrechte.

#define AppExe "DigiHub-Pult.exe"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{B1D0B0A5-5E0C-4F0E-9C1B-6E1C6B0F2A47}
AppName=DigiHub Pult
AppVersion={#AppVersion}
AppPublisher=DigiHub
DefaultDirName={autopf}\DigiHub-Pult
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName=DigiHub Pult
OutputDir=dist
OutputBaseFilename=DigiHub-Pult_Setup_{#AppVersion}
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

[Files]
Source: "dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\DigiHub Pult"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\DigiHub Pult"; Filename: "{app}\{#AppExe}"; Tasks: desktop

[Registry]
; Derselbe Eintrag wie der Knopf "Mit Windows starten" im Programm (pult\fenster.py)
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "DigiHubPult"; ValueData: """{app}\{#AppExe}"" --minimiert"; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,DigiHub Pult}"; Flags: nowait postinstall skipifsilent

[Code]
procedure Beenden;
var Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM {#AppExe}', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if Code = 0 then Sleep(1000);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Beenden;
  Result := '';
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
