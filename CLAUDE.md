# CLAUDE.md — Tidy My Cloud (ex Riordina OneDrive)

Programma Python (libreria standard + PyQt6 per la finestra) per eliminare doppioni e riorganizzare
le cartelle di OneDrive o di un altro remote rclone. Repository **privato** `Eraser-025/tidy-my-cloud`.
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

## Stato (30/11/2026)
- 0.4.0: nuovo nome Tidy My Cloud (dati migrati da `riordina-onedrive` con `core.migra_dal_vecchio_nome`), icona a nuvola con 10 varianti (`tidymycloud/icone/`, predefinita 3-glitch), tray, opzioni «X nella tray» e avvio automatico. Restore v1/v2 provati nella sezione 6 (dry-run in `restore-test`).
- Non ancora provato: la finestra su uno schermo vero, le chiamate a Gemini e a Claude Code, l'uso su OneDrive (prima su `Marco-Live:Cloud-sync-Test`).
