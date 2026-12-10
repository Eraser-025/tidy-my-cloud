; Installatore di Tidy My Cloud per Windows (Inno Setup 6). Lo lancia build.ps1 con /DVersione /DSorgente /DIcona.
; Per l'utente corrente, senza permessi di amministratore. Gli aggiornamenti dall'app lo eseguono con /SILENT:
; chiude il programma, lo aggiorna e lo riapre (voce [Run] senza skipifsilent).
#ifndef Versione
  #define Versione "0.0.0"
#endif

[Setup]
AppId={{6A1F2C3E-7B54-4C1D-9E0B-5D7A2F8C4B19}
AppName=Tidy My Cloud
AppVersion={#Versione}
AppVerName=Tidy My Cloud {#Versione}
AppPublisher=Eraser-025
DefaultDirName={localappdata}\Programs\Tidy My Cloud
DefaultGroupName=Tidy My Cloud
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputBaseFilename=TidyMyCloud-Setup-{#Versione}
SetupIconFile={#Icona}
UninstallDisplayIcon={app}\TidyMyCloud.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktop"; Description: "Icona sul desktop"; Flags: unchecked

[Files]
Source: "{#Sorgente}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; versione precedente: si tolgono le librerie vecchie per non mescolarle con le nuove
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\Tidy My Cloud"; Filename: "{app}\TidyMyCloud.exe"
Name: "{autodesktop}\Tidy My Cloud"; Filename: "{app}\TidyMyCloud.exe"; Tasks: desktop

[Run]
; Dokany (driver per le sessioni protette): serve l'amministratore, quindi solo se lo si sceglie
Filename: "msiexec.exe"; Parameters: "/i ""{app}\cppcryptfs\Dokan_x64.msi"" /passive /norestart"; Verb: "runas"; Description: "Installa Dokany, per le sessioni protette (chiede il permesso di amministratore)"; Flags: postinstall shellexec waituntilterminated unchecked skipifsilent; Check: SenzaDokany
Filename: "{app}\TidyMyCloud.exe"; Description: "Avvia Tidy My Cloud"; Flags: nowait postinstall

[UninstallRun]
Filename: "{app}\cppcryptfs\cppcryptfsctl.exe"; Parameters: "-x"; Flags: runhidden skipifdoesntexist; RunOnceId: "ChiudiCppcryptfs"
Filename: "{cmd}"; Parameters: "/c reg delete HKCU\Software\Microsoft\Windows\CurrentVersion\Run /v ""Tidy My Cloud"" /f"; Flags: runhidden; RunOnceId: "TogliAvvio"

[Code]
function SenzaDokany: Boolean;
begin
  Result := not FileExists(ExpandConstant('{sys}\dokan2.dll'));
end;
