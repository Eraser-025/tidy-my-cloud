# CLAUDE.md — Tidy My Cloud (ex Riordina OneDrive)

Programma Python (libreria standard + PyQt6 per la finestra) per eliminare doppioni e riorganizzare
le cartelle di OneDrive, di un altro remote rclone o di una cartella del PC. Repository **privato** `Eraser-025/tidy-my-cloud`.
Testi, commenti e interfaccia in **italiano**. Per uso e struttura leggere README.md.

## Regole
- Il lavoro pesante si fa in locale. L'IA riceve solo il riepilogo delle cartelle (`Analisi.testo`), in **una** richiesta. Le risposte restano nella sessione.
- Moduli: `tidymycloud/core.py` è il motore, comune a terminale e finestra; `cli.py` è il terminale; `gui.py` e `stile.py` sono la finestra. La logica va in core, non nella GUI.
- Ogni scelta si salva subito (`Sessione.salva`, scrittura atomica con `.bak`). L'esecuzione si blocca in `sessione.esecuzione` e ogni operazione fatta viene segnata (`segna_fatta`).
- Mai provare sul cloud reale. Usare `TMC_DATI` e `TMC_CONF` temporanei, `RCLONE_CONFIG` su un file vuoto e una cartella locale come remote. La finestra si prova con `QT_QPA_PLATFORM=offscreen` e `w.grab()`. Sandbox OneDrive: solo `Marco-Live:Cloud-sync-Test`.
- Prove: `python3 -B -m unittest discover -s tests -v`, `python3 -m py_compile tidymycloud/*.py`, `sh -n install.sh tidy-my-cloud-update`.
- Commit come `Eraser-025 <349610023+Eraser-025@users.noreply.github.com>`. Versione nel file `VERSION`, poi CHANGELOG, tag `vX.Y.Z` e Release GitHub.

## Distribuzione
- `tidy-my-cloud-update` clona o aggiorna in `~/.local/src/tidy-my-cloud` e lancia `install.sh`, che collega i comandi in `~/.local/bin`, aggiunge la voce di menu e copia l'updater.
- Il restore lo installa nella sezione 6 (`BACKUP CONFIG/repo/restore/app-personali.txt`, `restore-ready(-v2).fish`). `sys-update` e `sys-update-apt` lo aggiornano. `config-backup` salva l'updater in `repo/extra`.

## Windows
- Codice comune; le differenze stanno in `tidymycloud/sistema.py` (cartelle, file «solo online» di OneDrive, cestino, avvio automatico). Cartelle del PC: scansione (`scansiona_locale`), spostamenti e cestino (`esegui_locale`) in Python, mai rclone; un file con attributi OFFLINE/RECALL_ON_* non si apre mai.
- Build: `packaging/windows/build.ps1` (PyInstaller: TidyMyCloud.exe finestra + tidy-my-cloud.exe terminale; Inno Setup `installatore.iss`, per utente). Workflow `.github/workflows/windows.yml`: test su Linux e Windows a ogni push, installatore allegato alla Release quando la si pubblica. Prova completa: `tests/fumo_windows.py`.
- VM di prova: podman `tmc-windows` (dockur/windows, Windows 11 IT) in `/mnt/DATI/VM/tmc-windows`; cartella condivisa `shared` = `Z:`; l'agente esegue gli script messi in `shared/cmd` e scrive in `shared/out`. Web: http://127.0.0.1:8006.

## Stato (30/11/2026)
- 0.5.0: elenco cloud di rclone (nomi/icone/radice di Cloud-sync), cartelle del PC (hash solo sui file di uguale dimensione, eliminazioni con `tidymycloud/cestino.py` → `gio trash`), filtro per percorso in DOPPIONI, cache delle pagine pesanti (`Pagina.in_cache` + `Finestra.gen`).
- Sessione reale `pulizia-2026-11-30`: risposta IA vera salvata (44 regole); 5 regole verso `da_decidere/…` → Marco deve premere *Riapplica* in IA (diventano 39 regole + 8 da decidere, 0 conflitti, 30,5 GB).
- 0.6.0: *Verifica aggiornamenti* in Opzioni (`core.controlla_aggiornamenti` = git fetch su `core.SORGENTE`, `installa_aggiornamento` = tidy-my-cloud-update, `Finestra.riavvia`). Da provare dal vero il primo aggiornamento 0.6.0 → successiva.
- Gli hash delle cartelle locali li calcola il programma (hashlib), mai un'IA: l'unica richiesta IA resta quella delle regole.
- Aperto: tray/finestra su schermo vero, Gemini, Claude Code, esecuzione su OneDrive (prima su `Marco-Live:Cloud-sync-Test`).
- La chiave della risposta IA è l'hash della richiesta: non cambiare il testo di `PROMPT` per OneDrive (`descrizione_archivio`), o le risposte salvate non vengono più riconosciute.

Storico dettagliato: ~/.claude/storico/Tidy My Cloud.md. Non leggerlo tutto: cercare con grep -n -i "parola" "~/.claude/storico/Tidy My Cloud.md" e leggere solo la voce trovata.
