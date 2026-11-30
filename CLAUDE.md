# CLAUDE.md — Riordina OneDrive

Programma Python (libreria standard + PyQt6 per la finestra) per eliminare doppioni e riorganizzare
le cartelle di OneDrive o di un altro remote rclone. Repository **privato** `Eraser-025/riordina-onedrive`.
Testi, commenti e interfaccia in **italiano**. Per uso e struttura leggere README.md.

## Regole
- Il lavoro pesante si fa in locale. L'IA riceve solo il riepilogo delle cartelle (`Analisi.testo`), in **una** richiesta. Le risposte restano nella sessione.
- Moduli: `riordina/core.py` è il motore, comune a terminale e finestra; `cli.py` è il terminale; `gui.py` e `stile.py` sono la finestra. La logica va in core, non nella GUI.
- Ogni scelta si salva subito (`Sessione.salva`, scrittura atomica con `.bak`). L'esecuzione si blocca in `sessione.esecuzione` e ogni operazione fatta viene segnata (`segna_fatta`).
- Mai provare sul cloud reale. Usare `RIORDINA_DATI` e `RIORDINA_CONF` temporanei, `RCLONE_CONFIG` su un file vuoto e una cartella locale come remote. La finestra si prova con `QT_QPA_PLATFORM=offscreen` e `w.grab()`. Sandbox OneDrive: solo `Marco-Live:Cloud-sync-Test`.
- Prove: `python3 -B -m unittest discover -s tests -v`, `python3 -m py_compile riordina/*.py`, `sh -n install.sh riordina-onedrive-update`.
- Commit come `Eraser-025 <349610023+Eraser-025@users.noreply.github.com>`. Versione nel file `VERSION`, poi CHANGELOG, tag `vX.Y.Z` e Release GitHub.

## Distribuzione
- `riordina-onedrive-update` clona o aggiorna in `~/.local/src/riordina-onedrive` e lancia `install.sh`, che collega i comandi in `~/.local/bin`, aggiunge la voce di menu e copia l'updater.
- Il restore lo installa nella sezione 6 (`BACKUP CONFIG/repo/restore/app-personali.txt`, `restore-ready(-v2).fish`). `sys-update` e `sys-update-apt` lo aggiornano. `config-backup` salva l'updater in `repo/extra`.

## Stato (30/11/2026)
- 0.2.1 pubblicata e installata da GitHub (0.2.1: scansioni con cartelle illeggibili accettate, es. Vault personale). Restore v1 e v2 provati nella sezione 6, in dry-run dentro il contenitore `restore-test`.
- Non ancora provato: la finestra su uno schermo vero, le chiamate a Gemini e a Claude Code, l'uso su OneDrive (prima su `Marco-Live:Cloud-sync-Test`).
