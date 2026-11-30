# Changelog

## 0.2.2 — 2026-11-30
- Quando rclone termina con errori (es. Vault personale) non scrive la "]" finale dell'elenco: ora
  l'elenco viene chiuso automaticamente se l'ultima voce è intera, invece di scartare la scansione.

## 0.2.1 — 2026-11-30
- La scansione non viene più scartata quando rclone segnala cartelle illeggibili (es. il «Vault
  personale» di OneDrive, sempre chiuso per rclone): se l'elenco è completo si usa, con un avviso.
- Pulsante «Usa la scansione completata» (e `scansiona --recupera` da terminale) per recuperare una
  scansione già finita senza rifarla.
- Orari mostrati nell'ora locale.

## 0.2.0 — 2026-11-30
- Prima versione pubblicata su GitHub (repository privato `Eraser-025/riordina-onedrive`).
- Finestra grafica PyQt6 in stile cyberpunk con 7 schermate: scansione, analisi, IA, doppioni,
  struttura, conflitti, esegui.
- Terminale: comandi singoli e menu interattivo (`riordina-onedrive`).
- Sessioni salvate in modo atomico (con copia `.bak`): scelte e risposte dell'IA sopravvivono a
  chiusure e spegnimenti; l'esecuzione interrotta si riprende dal punto in cui si era fermata.
- IA con una sola richiesta: copia manuale (gratis), Gemini API (chiave salvata con permessi 600)
  o Claude Code (Haiku). Le regole scritte a mano vincono su quelle dell'IA.
- Doppioni per gruppi e per "cartelle gemelle", omonimi, file spazzatura, conflitti di nome
  (rinomina o tieni una versione), file identici uniti da soli.
- `annulla_spostamenti.sh` riporta ogni file dov'era, anche dalle cartelle unite.
- `install.sh` (solo utente, niente sudo) e `riordina-onedrive-update` (installa/aggiorna da GitHub).

## 0.1.0
- Script unico da terminale (inventario, analisi, IA, piano, esecuzione).
