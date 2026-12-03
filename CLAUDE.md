# CLAUDE.md — Tidy My Cloud (ex Riordina OneDrive)

Programma Python (libreria standard + PyQt6 per la finestra) per eliminare doppioni e riorganizzare
le cartelle di OneDrive, di un altro remote rclone o di una cartella del PC. Repository **pubblico** (dal 01/12/2026) `Eraser-025/tidy-my-cloud`.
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

## Stato (03/12/2026)
- 0.9.2: Gemini via Interactions API (`POST v1beta/interactions`, testo negli `steps` di tipo `model_output`; `generateContent` dà 404 vuoto sui modelli 3.x e `gemini-2.5-flash` è ritirato per chiavi nuove). Menu modelli (`modelli_gemini`), `prova_gemini`, Invia abilitato solo se `ia.gemini_ok` == `impronta_gemini(modello, chiave)`. Provato dal vero con la chiave di Marco (test OK con gemini-3.5-flash-lite).
- 0.9.1 (solo push, niente Release/installatore Windows): controllo aggiornamenti all'avvio (`cerca_aggiornamenti`, finestra Aggiorna/Annulla) e fix: salvare ⚙ Opzioni non cancella più le esclusioni. Sul PC di Marco c'è la 0.9.0: aggiornare a mano una volta.
- 0.9.0 pubblicata (Linux + installatore Windows): regola copia (`opzioni.regola_copia`, `nome_pulito`; sessioni vecchie senza chiavi = comportamento di prima), esclusioni globali (`impostazioni.esclusioni`, `filtro_esclusioni`), «non sono doppioni» globali (`CONF/non-doppioni.json`), hardlink (`Inode` nell'inventario locale), memoria MD5 (`DATI/impronte-locali.json`), colonna Differenza. Esclusioni e non-doppioni si applicano DOPO `a.testo` (`_applica_filtri`): la chiave della risposta IA non cambia. Windows: rclone da winget trovato anche senza WinGet\\Links (0.8.5). 
- Sessione reale `pulizia-2026-11-30`: 5 regole IA verso `da_decidere/…` → premere *Riapplica* in IA (39 regole + 8 da decidere, 0 conflitti, 30,5 GB).
- Non provati dal vero: login OneDrive completato su Windows, scansione/esecuzione su OneDrive (prima `Marco-Live:Cloud-sync-Test`), invio completo a Gemini, Claude Code, apertura reale di Dolphin/Esplora file.
- Hash delle cartelle locali calcolati dal programma, mai da un'IA. La chiave della risposta IA è l'hash della richiesta: non cambiare il testo di `PROMPT` per OneDrive (`descrizione_archivio`).

Storico dettagliato: ~/.claude/storico/Tidy My Cloud.md. Non leggerlo tutto: cercare con grep -n -i "parola" "~/.claude/storico/Tidy My Cloud.md" e leggere solo la voce trovata.
