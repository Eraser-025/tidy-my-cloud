# Changelog

## 0.16.1 — 2026-12-31
- **Cambio di tema molto più veloce**, anche dalla galleria.
- **La scelta del tema** si apre in un pannello a tre colonne, divise per famiglia e con i colori di ogni tema: prima l'elenco usciva dallo schermo.
- Dopo un aggiornamento l'app cerca subito i temi nuovi, senza aspettare il giorno dopo.

## 0.16.0 — 2026-12-31
- **Galleria dei temi** con le figure (Impostazioni → Aspetto): un clic e il tema si vede su tutta l'app, che intanto si continua a usare.
- **Editor dei temi**: premi un pezzo della finestra e ne cambi il colore; si scelgono anche forma dei pulsanti, caratteri, sfondo e testata. Avvisa se una scritta si legge male e sa correggerla. Un tema fatto in un'app vale per tutte.
- **Temi rifatti** perché somiglino al nome: Acqua, Cielo limpido, Aurora boreale, Magma viola, Allerta rossa, Ambra, Fosfori verdi, Orizzonte e Vetro nero.
- **45 temi nuovi** che arrivano da soli: primi anni 2000, vetro colorato, fantascienza e videogiochi.

## 0.15.1 — 2026-12-31
- **Nove temi in più**: Aurora boreale, Orizzonte, Y2K cromato, Y2K olografico, Alieno, Vetro Vista, Cielo limpido, Vetro nero e Acqua. Alcuni cambiano anche la forma di pulsanti e pannelli, non solo i colori.
- **I temi nuovi arrivano da soli**, come le lingue: una volta al giorno, o subito da Impostazioni → Aspetto → «Cerca adesso». Si può spegnere.
- Cambiando tema l'app non rischia più di chiudersi di colpo.

## 0.15.0 — 2026-12-29
- **La finestra nuova arriva anche su Windows**: temi, ⚙ Impostazioni, protezione dell'app con password, tray e avvio con il PC.
  Aggiornando dalla 0.13.0 sessioni e scelte restano al loro posto. Le chiavi di sicurezza su Windows non funzionano ancora.
- La finestra ⚙ Impostazioni si allarga da sola quando i testi sono lunghi.

## 0.14.3 — 2026-12-29
- In arabo la prima sessione dell'elenco è già scelta, come nelle altre lingue.

## 0.14.2 — 2026-12-29
- **«Chiudi tutto adesso»** (⚙ Impostazioni → Cassaforte) lascia prima la sessione protetta in uso. Nella 0.14.0 e 0.14.1 una scelta
  fatta dopo veniva salvata in chiaro nella cartella temporanea invece che nella sessione protetta.

## 0.14.1 — 2026-12-29
- Il programma non cambia: le prove automatiche passano anche dove PyQt6 non c'è, e sono passate su Debian 12 e 13.

## 0.14.0 — 2026-12-29
Solo per Linux: su Windows resta la 0.13.0.
- **Finestra nuova, comune alle altre app**: ⚙ Impostazioni in alto, con lingua, tray, avvio con il PC, icona, cassaforte
  e versione. Sessioni, scelte, esclusioni e impostazioni di prima restano al loro posto.
- **Temi**: Cyberpunk, Cyberpunk chiaro, altri quattro, quello del sistema, oppure uno tuo; si cambiano senza riavviare,
  anche da soli (chiaro o scuro come il sistema, o a orario).
- **Protezione dell'app**: si può chiedere una password o una chiave di sicurezza per aprire la finestra. Le sessioni
  protette restano com'erano.
- **Una finestra sola**: riaprendo il programma torna davanti quella già aperta.
- Partita con il PC resta nella tray, e la sessione si apre solo quando apri la finestra.

## 0.13.0 — 2026-12-29
- **Dieci lingue**: italiano, inglese, tedesco, francese, spagnolo, portoghese, russo, arabo, cinese e giapponese, nella
  finestra e nel terminale. Il programma parte nella lingua del sistema; si cambia in OPZIONI → «🌐 Lingua…» o da Eraser
  Launcher.
- **Una lingua in più**: dalla stessa finestra si può aggiungere una lingua con la propria chiave (Gemini, OpenAI…).
- **Traduzioni nuove da GitHub**: quelle corrette arrivano da sole, senza aggiornare il programma. Si può spegnere.
- **I consigli dell'IA arrivano nella lingua del programma.** In italiano la richiesta è identica a prima: le risposte già
  ricevute restano valide.
- In arabo la finestra si apre da destra a sinistra.
- Le sessioni restano quelle di prima e si aprono in qualunque lingua.

## 0.12.5 — 2026-12-28
- Il link «offrimi un caffè» (Ko-fi) porta alla pagina col nome giusto. Nel programma non cambia nulla.

## 0.12.4 — 2026-12-27
- **Scegli tu la chiave di sicurezza**: per aprire una sessione protetta con chiave FIDO2 c'è l'elenco delle chiavi
  collegate. Nessuna è già scelta e il programma non dice qual è quella giusta. Prima si usava la prima trovata: con
  due chiavi collegate il PIN poteva finire su quella sbagliata.
- **Una chiave sbagliata non consuma tentativi**: si controlla prima di mandarle il PIN.
- Anche quando si protegge con una chiave bisogna sceglierla dall'elenco; dal terminale l'elenco è numerato.

## 0.12.3 — 2026-12-26
- **Chiusura delle finestre più pulita**: una finestra già chiusa non può più provocare un errore imprevisto se il
  sistema le manda ancora qualche evento.
- La prova automatica dell'avviso di errore non sbaglia più sui PC Windows lenti.

## 0.12.2 — 2026-12-24
- **Un errore imprevisto non chiude più il programma**: compare un avviso e i dettagli finiscono in `errori.log`,
  nella cartella dei dati.

## 0.12.1 — 2026-12-24
### Sicurezza dei file
- **Cloud: uno spostamento non sovrascrive più un file diverso** comparso a destinazione dopo la scansione: si ferma,
  lo dice e conserva tutti e due. Vale anche per lo script che annulla gli spostamenti.
- OneDrive, Dropbox, Box e Windows non distinguono le maiuscole: `Foto.jpg` e `foto.JPG` nello stesso posto ora sono
  un conflitto da risolvere, non una sovrascrittura.
- **Un file modificato dopo la scansione non viene più eliminato** come doppione: prima si ricontrollava solo la copia
  da tenere.
- Spostare senza eliminare: il piano conta anche i file che restano e segnala i nomi che si scontrerebbero.
- Scegliendo di eliminare un omonimo che era anche la copia tenuta di un doppione, si perdevano tutte le copie: ora se
  ne tiene un'altra.
- Nomi con spazi all'inizio o alla fine, o con un a capo, non possono più indicare un altro file. I file esclusi non
  vengono mai eliminati, neanche se prima erano stati scelti tra gli omonimi.
### Scansione ed esecuzione
- Una scansione interrotta non viene più proposta come «completata».
- Un solo nome con caratteri non validi (vecchi dischi) non blocca più tutta la scansione: si salta e si segnala.
- Riprendere un'esecuzione usa l'elenco confermato, anche se nel frattempo si è fatta una prova; se si era interrotta
  subito dopo uno spostamento non resta più bloccata. Abbandonarla a metà della prima operazione chiede una nuova
  scansione.
- Cartelle del PC: «Annulla spostamenti» toglie solo le cartelle che ha svuotato lui; «cartelle vuote» non tocca i
  repository git.
### Finestra
- **Chiudere durante un'operazione su una cartella del PC non fa più crash**: si aspetta il passo in corso.
- Scansione, eliminazioni ed esecuzione non possono più partire insieme; se rclone non parte, la finestra non resta
  bloccata; «Ferma» non vale più anche per la volta dopo.
- La conferma dice solo quello che verrà fatto davvero. Corretti l'avviso vuoto sulle cartelle illeggibili e i nomi con
  simboli nella console. Una risposta dell'IA non valida resta nel riquadro. Eliminare la sessione aperta la chiude.
- Windows: nomi con lettere accentate corretti nelle cartelle del cloud e nelle impostazioni.

## 0.12.0 — 2026-12-20
- **Avvio con il sistema davvero nascosto**: la scelta della sessione o la sua password si chiedono alla prima apertura
  della finestra, non all'accensione del computer.
- **Caveau**: il cambio password con una chiave di recupero sbagliata poteva, molto di rado, essere accettato. Ora si
  controlla che dentro ci siano proprio i file attesi.
- **Impostazioni anche da Eraser Launcher**: le più semplici si leggono e si cambiano dal launcher (comando nuovo
  `tidy-my-cloud opzioni`, risposta in JSON). Una finestra già aperta segue subito la modifica.
- `tidy-my-cloud-gui --impostazioni` apre il programma direttamente sulle impostazioni.

## 0.11.4 — 2026-12-20
- **Controllo in più prima di eliminare i doppioni**: si verifica che la copia da tenere ci sia ancora e non sia
  cambiata dopo la scansione (PC: dimensione e data; cloud: dimensione e impronta). Se manca, o se il controllo non
  riesce, non si elimina **nulla** e si dice quali file rivedere. Vale per il piano e per «Elimina ora», dalla
  finestra e dal terminale. Eliminare tutte le copie resta possibile, con la solita conferma.

## 0.11.3 — 2026-12-20
- Pulizia interna del codice (parti inutilizzate tolte, controlli automatici configurati): l'uso non cambia.

## 0.11.2 — 2026-12-20
- **Niente scritte tagliate**: rimpicciolendo certe finestre sparivano delle righe, anche la seconda metà della
  **chiave di recupero**. Ora le finestre di dialogo non scendono sotto lo spazio che serve a quello che contengono.
- I pop-up con un messaggio corto non sono più stretti del loro titolo.

## 0.11.1 — 2026-12-14
- **Aggiornamenti anche per chi è nell'organizzazione eraser-launcher** (installato da Eraser Launcher), come
  Soul Spark e Transcriber: se il repository di Marco non risponde, o la copia non viene da git, la versione nuova
  si prende dalle release di `eraser-launcher/tidy-my-cloud`. Su Windows l'installatore nuovo arriva da lì e si usa
  anche il `gh` di Eraser Launcher per Windows.
- `tidy-my-cloud-update` e `_fonte.sh` allineati a quelli di eraser-apps (git dal repo di Marco o release
  dell'organizzazione).

## 0.11.0 — 2026-12-10
- **Sessioni protette anche su Windows**, con [cppcryptfs](https://github.com/bailey27/cppcryptfs) (stesso
  formato di gocryptfs: una sessione protetta si apre su Linux e su Windows, con la stessa password e la stessa
  chiave di recupero). L'installatore contiene cppcryptfs e, alla fine, propone di installare il driver
  **Dokany** (serve l'amministratore; in 🔒 Protetti c'è anche *Installa Dokany…*). Su Windows solo password:
  la chiave FIDO2 non è supportata da cppcryptfs, quindi le sessioni protette con la chiave si aprono lì solo con
  la chiave di recupero. Al posto di *Cambia metodo o chiave* c'è *Nuova chiave di recupero…*.
- **Corretto**: cambiare la password con una chiave di recupero **sbagliata** veniva accettato e la sessione
  diventava illeggibile (con la password nuova si apriva vuota). Ora si prova ad aprire con la password nuova e,
  se non si legge, si rimette tutto com'era: «chiave di recupero sbagliata».
- `caveau.py` e `caveau_qt.py` aggiornati anche in Transcriber e Audio-Guida-Generator (stesso file).

## 0.10.1 — 2026-12-09
- **Finestra senza la barra del sistema**: in alto a destra ci sono pulsanti riduci / ingrandisci / chiudi a tema;
  la finestra si sposta trascinando la testata (doppio clic = ingrandisci) e si ridimensiona dai bordi; le scritte
  della testata si spostano un po' a sinistra per non finire sotto i pulsanti. Per tornare alla barra del sistema:
  spunta «Usa la barra della finestra del sistema» in ⚙ Opzioni (vale dal prossimo avvio).
- `cornice_qt.py`: stesso file in Transcriber, Tidy My Cloud e Audio-Guida-Generator (se si cambia, ricopiarlo).

## 0.10.0 — 2026-12-09
- **Sessioni protette** (pulsante **🔒 Protetti** in SCANSIONE, solo Linux): una sessione si cifra con
  gocryptfs (AES-256) e si apre con una **password** o con una **chiave di sicurezza** FIDO2 (YubiKey,
  Token2: tocco + PIN). Inventario, risposte dell'IA, scelte e registri finiscono in una cartella cifrata
  (`~/.local/share/tidy-my-cloud/caveau/<nome>`); in `sessioni/<nome>/` resta solo `caveau.json`, senza
  segreti. Il cloud e le cartelle del PC non cambiano.
- Alla creazione viene mostrata una sola volta la **chiave di recupero**: apre anche se dimentichi la password
  o perdi la chiave.
- Una sessione aperta sta in chiaro solo in memoria (`$XDG_RUNTIME_DIR`) e si richiude chiudendo il programma,
  aprendo un'altra sessione o con *Blocca ora*. Si può cambiare password o metodo e togliere la protezione.
- **Sessioni nascoste**: una sessione protetta può sparire dall'elenco; si riapre con *Apri nascosta…*
  scrivendo il nome esatto.
- Terminale: chiede password o PIN quando serve (e richiude all'uscita); `tidy-my-cloud blocca` richiude
  le sessioni protette aperte.

## 0.9.2 — 2026-12-03
- **Gemini non funzionava con le chiavi nuove**: Google ha ritirato `gemini-2.5-flash` (il modello
  predefinito) per chi crea la chiave adesso, e i modelli nuovi rispondono solo alla nuova *Interactions API*.
  Ora le richieste usano quell'indirizzo e il modello predefinito è `gemini-3.5-flash`; le sessioni con il
  vecchio modello passano da sole al nuovo.
- **Modello da un menu a tendina**: l'elenco viene letto da Google con la tua chiave (solo i modelli che
  scrivono testo, i più nuovi in cima; leggerlo non consuma quota). Pulsante ↻ per rileggerlo.
- **Pulsante ✔ Test**: prova chiave e modello con una richiesta minima. *Invia a Gemini* si accende solo
  dopo un test riuscito per quella chiave e quel modello; cambiando l'uno o l'altro va rifatto.
  Errori spiegati in ESITO (modello non disponibile, quota finita, modello sovraccarico, chiave errata).
- Terminale: `tidy-my-cloud ia --modelli` (elenco) e `tidy-my-cloud ia --test [--modello NOME]`.

## 0.9.1 — 2026-12-01
- **Aggiornamenti all'avvio**: ogni volta che Tidy My Cloud parte controlla in sottofondo se c'è una versione
  nuova e, se c'è, chiede se aggiornare o annullare. Senza rete o senza novità non mostra niente. Si spegne
  in ⚙ Opzioni → *Cerca aggiornamenti all'avvio*.
- Corretto: salvare ⚙ Opzioni cancellava le **esclusioni** globali (stanno nello stesso file delle opzioni).

## 0.9.0 — 2026-12-01
Idee prese da dupeGuru, AllDup, fdupes e Auslogics Duplicate File Finder.
- **Tieni in automatico** (DOPPIONI → GRUPPI): la copia da tenere quando non scegli tu può essere quella in
  cartella meno profonda (come prima), la più recente, la più vecchia o con il percorso più corto.
- **Prima il nome pulito**: tra copie identiche si scartano quelle con «(1)», «Copia di», «- Copy», «_copia».
  Attivo nelle sessioni nuove; spento in quelle esistenti finché non lo accendi.
- **Esclusioni** (per tutte le sessioni): nomi o percorsi da non considerare mai (`node_modules`, `.git`,
  `*.tmp`, `Foto/2014`), file nascosti, file oltre N MB. Comando `tidy-my-cloud esclusioni`.
- **Non sono doppioni**: un gruppo segnato non viene più proposto in nessuna sessione; si può far tornare.
  Comando `tidy-my-cloud non-doppioni`.
- Colonna **Differenza** tra le copie di un gruppo: data e nome rispetto alla copia tenuta.
- Cartelle del PC: i **collegamenti fisici** (hardlink) non sono più contati come doppioni (Linux); gli MD5
  già calcolati sono **ricordati** e una nuova scansione rilegge solo i file nuovi o cambiati.
- Esclusioni e «non sono doppioni» non cambiano la richiesta per l'IA: la risposta salvata resta valida.

## 0.8.6 — 2026-12-01
- Scansione: la riga finale di rclone «Failed to lsjson with N errors… ObjectHandle is Invalid» sembrava un
  fallimento. Ora sotto compare la spiegazione: scansione completa e registrata, saltate solo le cartelle che
  il cloud non lascia leggere (con i nomi; il Vault personale di OneDrive è sempre chiuso per rclone).

## 0.8.5 — 2026-12-01
- **Windows: rclone installato ma non trovato (ciclo «Collega OneDrive» → installa → «già presente»).**
  Se Windows non permette a winget di creare il collegamento in `WinGet\Links` (senza Modalità
  sviluppatore), winget mette rclone nella cartella del pacchetto e la aggiunge al PATH, che il programma
  già aperto non vede. Ora rclone si cerca anche nel PATH salvato nel registro e nelle cartelle dei
  pacchetti winget, subito dopo l'installazione e all'avvio; se c'è già non si reinstalla.
  (0.8.4: tag senza Release, un test fuori posto faceva fallire la build su Windows.)

## 0.8.3 — 2026-11-30
- **OneDrive come su Linux, anche su Windows**: nella nuova sessione un pulsante ☁ per ogni OneDrive
  collegato a rclone: una sola scansione dal cloud, una lista unica di doppioni, niente download.
  **＋ Collega OneDrive…** installa rclone con winget se manca (Windows) e apre il login Microsoft nel
  browser; il drive si sceglie da solo (quelli «b!…» per ultimi, come in Cloud-sync). Tolto il pulsante
  della cartella OneDrive locale, che creava confusione.

## 0.8.2 — 2026-11-30
- Prima Release con l'installatore per Windows (0.8.0 e 0.8.1 non pubblicate: due test del motore
  davano per scontato Linux o un disco lento). Su Windows il campo «Cloud o cartella» suggerisce `C:\Users\…`.
- Windows: il terminale non va più in errore con i simboli quando l'output è rediretto (UTF-8).

## 0.8.0 — 2026-11-30
- **Versione per Windows**: installatore `TidyMyCloud-Setup-X.exe` (per l'utente, senza permessi di
  amministratore), costruito e provato da GitHub su Windows a ogni Release; aggiornamento da ⚙ Opzioni.
  Cestino di Windows, «Apri percorso» con Esplora file, avvio all'accesso, dati in %LOCALAPPDATA%.
- **OneDrive del client di Windows senza download per sbaglio**: nella cartella OneDrive i file «solo
  online» (File su richiesta) vengono riconosciuti dagli attributi e non vengono mai aperti (doppio
  controllo prima di ogni lettura); restano fuori dal confronto e la scansione dice quanti sono. Per
  confrontare tutto senza scaricare c'è la sessione sul cloud OneDrive (rclone). Pulsante ☁ OneDrive
  nella nuova sessione.
- **Cartelle del PC senza rclone** (Linux e Windows): scansione dei soli metadati, spostamenti come
  rinomine sullo stesso disco (mai copie, mai sovrascritture: le cartelle si uniscono file per file),
  cestino del sistema. *Annulla spostamenti* in ESEGUI e `tidy-my-cloud annulla`.
- Riavvio dopo un aggiornamento uguale su Linux e Windows (la nuova finestra aspetta la vecchia).

## 0.7.0 — 2026-11-30
- **📂 Apri percorso** ovunque si vedono percorsi (DOPPIONI: copie, cartelle gemelle, omonimi, spazzatura,
  cerca file; ANALISI; STRUTTURA; CONFLITTI) e nel tasto destro: il pulsante è sempre visibile, grigio
  senza selezione e verde quando selezioni qualcosa. Apre il file manager sul file (selezionato) o sulla
  cartella. Cartelle del PC: direttamente; cloud: attraverso il mount di Cloud-sync (`~/Cloud/<cloud>`),
  e se quella parte del cloud non è montata spiega perché.

## 0.6.0 — 2026-11-30
- **Verifica aggiornamenti** in ⚙ Opzioni: controlla su GitHub (solo `git fetch`, i file non cambiano) e
  mostra versione e novità; *Installa e riavvia* lancia `tidy-my-cloud-update` (senza sudo, sessioni e
  chiave restano) e riapre la finestra sulla stessa sessione. Non parte se c'è un'operazione in corso.
  Da terminale: `tidy-my-cloud aggiorna [--controlla]`.

## 0.5.1 — 2026-11-30
- Pulsante ⚙ Opzioni: il bordo destro non è più coperto dalla linea che separa la barra laterale
  (lo stile della barra passava anche al pulsante).

## 0.5.0 — 2026-11-30
- **Tutti i cloud di rclone**: nella nuova sessione compare l'elenco dei cloud già collegati, col nome
  di rclone (lo stesso di Cloud-sync), il tipo di servizio e l'icona scelta in Cloud-sync; pulsante
  per usare la cartella radice impostata in Cloud-sync e **Sfoglia…** per scegliere la sottocartella.
  Da terminale: `tidy-my-cloud cloud`.
- **Cartelle del PC**: si può riordinare anche una cartella locale (📁 Cartella del PC…). L'hash si
  calcola solo per i file che hanno la stessa dimensione di un altro (prima un'impronta veloce, il
  file intero solo se serve), con avanzamento, Ferma e ripresa. I file eliminati vanno nel **cestino
  del sistema** (`gio trash`), mai cancellati in modo definitivo; sulle cartelle senza cestino (es.
  `/tmp`) l'operazione si ferma senza toccare nulla.
- **Doppioni di una sola cartella**: in DOPPIONI il campo *Percorso* (o *Scegli…*) mostra solo i
  doppioni di quella cartella, con tre modi (almeno una copia qui / tutte le copie qui dentro / copie
  qui E fuori) e i pulsanti *Tieni le copie QUI* / *Tieni le copie FUORI* per decidere tutti i gruppi
  in una volta. Dal tasto destro sulle cartelle (ANALISI, STRUTTURA) «Vedi i doppioni di questa
  cartella»; in STRUTTURA nuova colonna *Doppioni* e pulsante *Doppioni qui*.
- **DOPPIONI si apre subito**: la scheda si ricostruisce solo se analisi o scelte sono cambiate
  (prima ~2,5 s a ogni apertura con 31.000 gruppi), e la scelta automatica della copia è più veloce.
- **Risposta dell'IA più robusta**: se si incolla la richiesta al posto della risposta, viene
  rifiutata con un messaggio chiaro (prima dava «0 regole»); richiesta + risposta incollate insieme
  funzionano; una risposta senza regole valide non cancella più le regole esistenti.
- Le cartelle che l'IA «sposta» in `da_decidere/…` non vengono spostate: restano dove sono e passano
  tra quelle da decidere (la pagina IA avvisa di premere *Riapplica* nelle sessioni già fatte).
- Testi adattati alla sorgente: «cestino di OneDrive/MEGA/…», «cestino del PC», intestazione col tipo.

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
