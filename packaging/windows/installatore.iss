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
Filename: "{app}\TidyMyCloud.exe"; Description: "Avvia Tidy My Cloud"; Flags: nowait postinstall

[UninstallRun]
Filename: "{cmd}"; Parameters: "/c reg delete HKCU\Software\Microsoft\Windows\CurrentVersion\Run /v ""Tidy My Cloud"" /f"; Flags: runhidden; RunOnceId: "TogliAvvio"
