# Tidy My Cloud

*(prima si chiamava «Riordina OneDrive»: dalla 0.4.0 i dati si spostano da soli.)*

Elimina i doppioni e riorganizza le cartelle di OneDrive, di qualunque cloud collegato a rclone
(gli stessi che usa Cloud-sync) o di una **cartella del PC**.
Il lavoro pesante si fa **in locale**. L'IA viene interpellata **una sola volta** e riceve solo
un riepilogo delle cartelle, mai l'elenco dei file. Ogni scelta resta salvata nella **sessione**.

Si può usare da terminale (`tidy-my-cloud`) o dalla finestra (`tidy-my-cloud-gui`).

## Installazione

```fish
git clone https://github.com/Eraser-025/tidy-my-cloud ~/.local/src/tidy-my-cloud
~/.local/src/tidy-my-cloud/install.sh
```

`install.sh` lavora solo a livello utente, senza sudo: mette `tidy-my-cloud`, `tidy-my-cloud-gui` e
`tidy-my-cloud-update` in `~/.local/bin` e aggiunge la voce «Tidy My Cloud» nel menu.
Servono `rclone` e, per la finestra, `python-pyqt6`. Per le cartelle del PC serve `gio` (glib2, quasi sempre già presente).

- **Aggiornare:** ⚙ Impostazioni → Versione → *Cerca aggiornamenti*, oppure `tidy-my-cloud aggiorna` o `tidy-my-cloud-update`. Scarica solo i commit nuovi e non tocca sessioni né chiave. `--force` reinstalla comunque. A ogni avvio il programma controlla da solo e, se c'è una versione nuova, chiede se aggiornare o annullare (si spegne in ⚙ Impostazioni).
- **Rimuovere:** `~/.local/src/tidy-my-cloud/install.sh --rimuovi`.
- **Cartelle del PC**: scansione, spostamenti e cestino li fa Tidy My Cloud stesso (rinomine sullo stesso disco, mai copie né sovrascritture; cestino del sistema). Annullare: pulsante *Annulla spostamenti* in ESEGUI o `tidy-my-cloud annulla`.
- **Restore:** il programma è nella sezione 6 (app personali da GitHub) e `sys-update` lo aggiorna insieme agli altri.

## Windows

**Su Windows la versione è la 0.13.0**: la finestra nuova della 0.14 (temi, protezione dell'app) per ora è solo per Linux.
L'installatore si prende dalla [Release 0.13.0](https://github.com/Eraser-025/tidy-my-cloud/releases/tag/v0.13.0), e le
sessioni sono le stesse. Su Windows le impostazioni stanno in ⚙ Opzioni.

Scarica `TidyMyCloud-Setup-0.13.0.exe` e avvialo: si installa solo per il tuo
utente (niente permessi di amministratore), con la voce nel menu Start. Gli aggiornamenti si fanno da
⚙ Opzioni → *Verifica aggiornamenti*.

Per scaricare e avviare l'ultimo installatore da PowerShell:

```powershell
$a = (irm https://api.github.com/repos/Eraser-025/tidy-my-cloud/releases/latest).assets | ? name -like '*Setup*.exe'; iwr $a.browser_download_url -OutFile "$env:TEMP\$($a.name)"; & "$env:TEMP\$($a.name)"
```

- **Cartelle del PC**: funzionano subito, senza rclone.
- **OneDrive**: come su Linux, una sessione sola e una lista unica. Nella nuova sessione premi
  **☁ <il tuo OneDrive>** (o **＋ Collega OneDrive…** la prima volta: se manca, rclone viene installato
  con winget e si apre il login Microsoft nel browser). Tidy My Cloud legge dal cloud nomi e impronte
  di **tutti** i file, senza scaricare nulla; spostamenti ed eliminazioni si fanno sul cloud e il client
  OneDrive li riporta sul PC da solo. «Apri percorso» apre il file nella cartella OneDrive del PC.
- Se invece scegli la cartella `C:\Users\…\OneDrive` come cartella del PC, i file «solo online» non
  vengono mai aperti (non si scaricano) e restano fuori dal confronto: per questo per OneDrive conviene
  il pulsante ☁.

## Le 7 schermate

| | | |
|---|---|---|
| 01 | **Scansione** | `rclone lsjson` con gli hash: sola lettura, non scarica nulla. Mostra anche la quota del cloud. Su una cartella del PC legge solo i file con dimensione uguale a un altro |
| 02 | **Analisi** | doppioni, omonimi, spazzatura e albero delle cartelle con l'indizio del dispositivo (Nexus, Dell…) |
| 03 | **IA** | istruzioni modificabili e una sola richiesta: *Copia richiesta per l'IA* (gratis, da incollare in claude.ai o Gemini), *Gemini API* (chiave salvata con permessi 600, modello da un menu, pulsante *Test* prima dell'invio) oppure *Claude Code* (Haiku) |
| 04 | **Doppioni** | gruppi (spunti le copie da tenere), cartelle gemelle (una scelta per due cartelle intere), omonimi, spazzatura. Campo *Percorso*: solo i doppioni di una cartella, con *Tieni le copie QUI / FUORI* |
| 05 | **Struttura** | per ogni cartella scegli la destinazione (doppio clic, suggerimenti, selezione multipla); a destra l'anteprima della nuova struttura |
| 06 | **Conflitti** | file diversi con lo stesso nome nella stessa destinazione: rinomina con (2), (3)… oppure tieni una sola versione |
| — | **Altro** | tasto destro su file e cartelle: elimina subito (nel cestino), vedi i doppioni della cartella, riscansiona, copia il percorso. Colonne allargabili col mouse |
| ⚙ | **Impostazioni** | lingua, «✕ manda nella tray», avvio con il PC (nascosta nella tray), temi e caratteri, protezione dell'app con password o chiave di sicurezza, icona (10 varianti), cassaforte, versione. Uscire davvero: tray → Esci o Ctrl+Q |
| 07 | **Esegui** | prova (dry-run), poi esecuzione reale con conferma; una per una, riprendibile |

## Doppioni: scelte automatiche, esclusioni, «non sono doppioni»

In DOPPIONI → GRUPPI, sopra l'elenco:

- **Tieni in automatico**: quale copia tenere quando non scegli tu. *Cartella meno profonda, poi la più
  vecchia* (com'era prima), *la più recente*, *la più vecchia* o *il percorso più corto*. Le cartelle
  preferite indicate dall'IA vengono sempre prima, e le scelte fatte a mano restano.
- **Prima il nome pulito**: tra copie identiche scarta quelle con «(1)», «Copia di», «- Copy», «_copia»
  nel nome del file o delle cartelle. Attivo nelle sessioni nuove; nelle sessioni create prima della
  0.9.0 è spento finché non lo accendi, così il loro piano non cambia da solo.
- **Esclusioni…** (valgono per tutte le sessioni): nomi di cartelle o file da non considerare mai
  (`node_modules`, `.git`, `*.tmp`), percorsi dalla radice (`Foto/2014`, `*/Cache`), file nascosti,
  file più grandi di N MB. Un file escluso non viene mai eliminato come doppione, omonimo o spazzatura.
- **Non sono doppioni** (pulsante, o tasto destro sui gruppi): il gruppo non viene più proposto, in
  nessuna sessione (un backup che vuoi tenere apposta). *Non doppioni…* li elenca e li fa tornare.
- Colonna **Differenza** nelle copie: data e nome rispetto alla copia tenuta, in arancione se diversi.

Esclusioni e «non sono doppioni» non cambiano la richiesta per l'IA: una risposta già salvata resta valida.
Cartelle del PC: due nomi dello stesso file sul disco (collegamenti fisici, *hardlink*) non sono doppioni
(su Windows non si riconoscono); gli MD5 già calcolati vengono ricordati (`impronte-locali.json` nella
cartella dei dati), così una nuova scansione rilegge solo i file nuovi o cambiati.

Da terminale: `tidy-my-cloud analizza --regola recente --nome-pulito`, `tidy-my-cloud esclusioni
--aggiungi node_modules "*.tmp"`, `tidy-my-cloud non-doppioni --segna "Backup/foto.jpg"`.

## Sessioni, salvataggi, ripresa

- Le sessioni stanno in `~/.local/share/tidy-my-cloud/sessioni/<nome>/`. Ogni scelta viene scritta subito, con una scrittura atomica e una copia `.bak`. Una chiusura improvvisa o uno spegnimento non fanno perdere nulla.
- Le risposte dell'IA restano nella sessione. Se il riepilogo non cambia, non serve una nuova richiesta: basta *Riapplica risposta salvata*.
- Prima di partire, l'esecuzione reale viene **bloccata** in sessione, e ogni operazione completata viene segnata. Dopo un'interruzione compare **RIPRENDI** e le operazioni già fatte vengono saltate.
- Le regole che scrivi a mano vincono su quelle dell'IA, anche se richiedi una nuova risposta.

## Sessioni protette (🔒 Protetti)

- **Linux**: servono `gocryptfs`, `fuse3` e, per la chiave di sicurezza, `libfido2`
  (`sudo pacman -S gocryptfs fuse3 libfido2`).
- **Windows**: l'installatore porta con sé [cppcryptfs](https://github.com/bailey27/cppcryptfs) (stesso
  formato di gocryptfs) e propone, alla fine, di installare il driver [Dokany](https://github.com/dokan-dev/dokany)
  (chiede il permesso di amministratore; c'è anche il pulsante *Installa Dokany…* in 🔒 Protetti). Su Windows
  si protegge **solo con password**: cppcryptfs non conosce le chiavi FIDO2 (una sessione protetta con la
  chiave su Linux si apre lì solo con la chiave di recupero). Mentre una sessione è aperta, cppcryptfs resta
  nell'area di notifica; si chiude da solo quando non ha più niente aperto. Le password possono usare le
  lettere e i simboli della tastiera (non caratteri come «ł» o emoji, che cppcryptfs non legge).
- Un caveau creato su Linux si apre su Windows e viceversa (provato), con la stessa password e la stessa
  chiave di recupero.

- In SCANSIONE, **🔒 Protetti** → *Proteggi…*: password (almeno 8 caratteri) oppure chiave di sicurezza FIDO2
  (YubiKey, Token2) con il suo PIN; per aprirla la chiave si sceglie dall'elenco. Tutto quello che c'è nella cartella della sessione viene copiato,
  controllato byte per byte e cifrato in `~/.local/share/tidy-my-cloud/caveau/<nome>`; solo dopo si cancella
  la copia in chiaro. Il cloud e le cartelle del PC non vengono toccati.
- La **chiave di recupero** compare una sola volta: scrivila su carta. Apre la sessione anche senza password
  o chiave (poi da *Cambia metodo o chiave* se ne imposta una nuova).
- Aperta, la sessione sta in `$XDG_RUNTIME_DIR/tidy-my-cloud-aperti/<nome>` (memoria, solo tuo utente;
  su Windows nella cartella temporanea dell'utente) e si
  richiude chiudendo il programma (non quando va nella tray), aprendo un'altra sessione o con *Blocca ora*.
- *Nascondi dall'elenco*: la sessione non compare più; in Sessioni → *Apri nascosta…* con il nome esatto.
- La cartella dei caveau si cambia con `"cartella_caveau"` in `impostazioni.json`.

La finestra non ha la barra del sistema: riduci / ingrandisci / chiudi a tema in alto a destra, si sposta dalla
testata e si ridimensiona dai bordi. In ⚙ Impostazioni → Aspetto si torna alla barra del
sistema e si sceglie il tema: Cyberpunk, Cyberpunk chiaro, altri quattro, quello del sistema o uno tuo.
Le scelte più semplici si cambiano anche da Eraser Launcher (`tidy-my-cloud opzioni`).

## Sicurezza

- Niente parte senza una prova (dry-run) e una conferma: per l'esecuzione reale bisogna scrivere `SI`.
- I conflitti di nome bloccano l'esecuzione finché non li risolvi. File **identici** che finiscono nello stesso posto vengono uniti da soli.
- Su OneDrive (e sui cloud che lo hanno) i file eliminati vanno nel **cestino**. Lo spazio si libera solo dopo averlo svuotato, quindi controlla prima il risultato.
- Su una cartella del PC vanno nel **cestino del sistema** (`gio trash`); se la cartella non ha un cestino (es. `/tmp`) l'operazione si ferma senza cancellare nulla.
- `annulla_spostamenti.sh`, nella cartella della sessione, rimette **ogni file** dov'era, anche quelli delle cartelle unite.
- Dopo un'esecuzione serve una nuova scansione prima di un nuovo piano. Se l'inventario ha più di 3 giorni compare un avviso.
- I doppioni sono file con lo stesso hash **e** la stessa dimensione. Foto ricompresse o con contenuto diverso non vengono considerate doppioni.

## Da terminale

```fish
tidy-my-cloud                        # menu interattivo
tidy-my-cloud cloud                  # cloud collegati in rclone
tidy-my-cloud nuova pulizia OneDrive:
tidy-my-cloud nuova pulizia-doc ~/Documenti     # cartella del PC
tidy-my-cloud scansiona [--cartella "Foto/2014"]   # solo alcune cartelle
tidy-my-cloud elimina "Copia/IMG_1.jpg"          # subito, nel cestino (cloud o PC)
tidy-my-cloud analizza [--profondita 4]
tidy-my-cloud ia --provider manuale  # copia negli appunti (wl-copy/xclip se presenti)
tidy-my-cloud importa risposta.txt   # oppure: importa -   e incolla
tidy-my-cloud piano                  # report in <sessione>/report/
tidy-my-cloud esegui                 # prova
tidy-my-cloud esegui --davvero [--vuote]
tidy-my-cloud blocca                 # richiude le sessioni protette aperte
tidy-my-cloud gui
```

Per le scelte caso per caso, cioè su gruppi, cartelle gemelle e conflitti, conviene la finestra.

## Lingua del programma

Il programma parte nella lingua del sistema, fra dieci: italiano, inglese, tedesco, francese, spagnolo, portoghese, russo,
arabo, cinese e giapponese. Si cambia in ⚙ Impostazioni e vale dalla prossima apertura. Dalla stessa finestra si
aggiunge una lingua con la propria chiave e si scaricano le traduzioni corrette. L'IA risponde nella stessa lingua.
I nomi dei comandi da terminale e le intestazioni dei file CSV restano in italiano.

## Sviluppo

```fish
python3 -B -m unittest discover -s tests -v   # dati finti, niente rete né cloud
```

Variabili utili per le prove: `TMC_DATI` e `TMC_CONF` (cartelle separate), `RCLONE_CONFIG`
(un file vuoto, insieme a una cartella locale usata come remote), `TMC_GEMINI_MODEL` e `ERASER_LINGUA` (es. `de`).

La finestra poggia su App Base (`tidymycloud/base/`: temi, impostazioni, protezione, tray, aggiornamenti), copiata dal suo
progetto e mai modificata qui. `lang/` e `po/` vengono dal progetto Eraser Lingue; `lingua.py` sceglie la lingua.

I caratteri Orbitron e Rajdhani sono inclusi con licenza SIL OFL (in `tidymycloud/base/`).

## Sostienimi

Se Tidy My Cloud ti è utile, puoi offrirmi un caffè ☕

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/eraser117)
