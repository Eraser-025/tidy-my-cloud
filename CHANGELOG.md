# Changelog

## 0.4.0 — 2026-11-30
- **Nuovo nome: Tidy My Cloud** (prima «Riordina OneDrive»). Comandi `tidy-my-cloud`,
  `tidy-my-cloud-gui`, `tidy-my-cloud-update`; repository `Eraser-025/tidy-my-cloud`. Sessioni,
  impostazioni e avvio automatico si spostano da soli dalle cartelle vecchie alla prima apertura;
  `install.sh` toglie comandi, voce di menu e icona col nome vecchio.
- Icona nuova: nuvola nera sul blocco giallo, 10 varianti sceglibili in Opzioni (predefinita «glitch»);
  la scelta vale anche per la voce di menu.
- Icona nella tray: clic per mostrare/nascondere, menu con Opzioni ed Esci; si apre una sola finestra.
- Opzioni: «la X manda nella tray invece di chiudere» (le operazioni continuano) e «avvia all'accesso
  al sistema» (parte nascosta nella tray, `tidy-my-cloud-gui --tray`). Ctrl+Q esce davvero.

## 0.3.0 — 2026-11-30
- Riscansione solo di alcune cartelle (schermata 01, tasto destro in ANALISI/STRUTTURA, o
  `scansiona --cartella X`): l'inventario si aggiorna senza rifare tutto; cartelle sparite tolte.
- Eliminazione immediata dal cloud dei file scelti (copie dei doppioni, omonimi, spazzatura, nuova
  scheda CERCA FILE, tasto destro; `elimina` da terminale): vanno nel cestino di OneDrive, escono
  dall'inventario e finiscono in `eliminazioni.log`. Avviso se un file resta senza altre copie.
- «Nessuna copia»: si possono eliminare TUTTE le copie di un doppione, con conferma.
- Colonne di tabelle e alberi allargabili/stringibili col mouse; le larghezze restano tra un avvio e
  l'altro.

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
- Prima versione pubblicata su GitHub (repository privato `Eraser-025/tidy-my-cloud`).
- Finestra grafica PyQt6 in stile cyberpunk con 7 schermate: scansione, analisi, IA, doppioni,
  struttura, conflitti, esegui.
- Terminale: comandi singoli e menu interattivo (`tidy-my-cloud`).
- Sessioni salvate in modo atomico (con copia `.bak`): scelte e risposte dell'IA sopravvivono a
  chiusure e spegnimenti; l'esecuzione interrotta si riprende dal punto in cui si era fermata.
- IA con una sola richiesta: copia manuale (gratis), Gemini API (chiave salvata con permessi 600)
  o Claude Code (Haiku). Le regole scritte a mano vincono su quelle dell'IA.
- Doppioni per gruppi e per "cartelle gemelle", omonimi, file spazzatura, conflitti di nome
  (rinomina o tieni una versione), file identici uniti da soli.
- `annulla_spostamenti.sh` riporta ogni file dov'era, anche dalle cartelle unite.
- `install.sh` (solo utente, niente sudo) e `tidy-my-cloud-update` (installa/aggiorna da GitHub).

## 0.1.0
- Script unico da terminale (inventario, analisi, IA, piano, esecuzione).
