"""Motore di Tidy My Cloud: sessioni, analisi, IA, piano, operazioni.

Usato sia dal terminale (cli.py) sia dalla finestra (gui.py). Solo libreria standard.

Principi:
- tutto il calcolo è locale; l'IA riceve solo un riepilogo delle cartelle;
- ogni decisione sta nella sessione (sessione.json), salvata subito e in modo atomico,
  così un arresto improvviso non fa perdere né le scelte né le risposte dell'IA;
- l'esecuzione è un elenco di operazioni rclone, segnate una per una come fatte:
  dopo un'interruzione si riprende da dove ci si era fermati.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

try:
    VERSIONE = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
except OSError:
    VERSIONE = "0.2.0"


_XDG_DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
_XDG_CONF = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
DATI = Path(os.environ.get("TMC_DATI") or _XDG_DATA / "tidy-my-cloud")
CONF = Path(os.environ.get("TMC_CONF") or _XDG_CONF / "tidy-my-cloud")
SESSIONI = DATI / "sessioni"
# nome precedente del programma (fino alla 0.3.0): i dati si spostano da soli alla prima apertura
_VECCHIO = "riordina-onedrive"


def migra_dal_vecchio_nome():
    """Sposta sessioni, impostazioni e avvio automatico da 'riordina-onedrive' a 'tidy-my-cloud'."""
    fatto = []
    for var, base, nuovo in (("TMC_DATI", _XDG_DATA, DATI), ("TMC_CONF", _XDG_CONF, CONF)):
        vecchio = base / _VECCHIO
        if not os.environ.get(var) and vecchio.is_dir() and not nuovo.exists():
            vecchio.rename(nuovo)
            fatto.append(f"{vecchio} → {nuovo}")
    v_auto = _XDG_CONF / "autostart" / f"{_VECCHIO}.desktop"
    if v_auto.exists():
        v_auto.unlink()
        imposta_avvio_automatico(True)
        fatto.append("avvio automatico")
    return fatto
CHIAVE_GEMINI = CONF / "gemini.key"
ULTIMA = CONF / "ultima_sessione"
MODELLO_GEMINI = os.environ.get("TMC_GEMINI_MODEL", "gemini-2.5-flash")

PREF_HASH = ["quickxor", "sha1", "md5", "sha256", "crc32", "dropbox", "whirlpool"]

INDIZI = [  # in ordine: prima marche/modelli, poi parole generiche
    ("tablet", r"\bipad\b|\bnexus ?(7|9|10)\b|galaxy ?tab|\btab ?[as]\d*\b|\bsurface\b|\bkindle\b|mediapad|mi ?pad"),
    ("telefono", r"\bnexus ?(4|5x?|6p?|s|one)\b|\bpixel\b|galaxy|xperia|sony ?ericsson|ericsson|\bnokia\b|\blumia\b|"
                 r"\biphone\b|\bhtc\b|motorola|\bmoto ?[gxez]\b|huawei|honor|xiaomi|redmi|poco ?[fxm]|oneplus|"
                 r"\blg ?[gkv]\d|\boppo\b|\bwiko\b|alcatel|blackberry|\bzte\b|\bsamsung\b|\bgt-[a-z]\d+|\bsm-[a-z]\d+"),
    ("pc", r"\bdell\b|inspiron|latitude|toshiba|satellite|\bhp\b|compaq|pavilion|lenovo|thinkpad|ideapad|\basus\b|"
           r"\bacer\b|aspire|\bvaio\b|macbook|imac|\bmsi\b|fujitsu|packard|medion"),
    ("telefono?", r"\bdcim\b|whatsapp|telefono|cellulare|smartphone"),
    ("pc?", r"\bpc\b|desktop|notebook|portatile|laptop"),
]
INDIZI_RE = [(t, re.compile(r, re.I)) for t, r in INDIZI]
SEZIONE_INDIZIO = {"telefono": "Vecchi telefoni", "telefono?": "Vecchi telefoni",
                   "pc": "Vecchi PC", "pc?": "Vecchi PC", "tablet": "Tablet"}

# File di sistema senza valore (generati da Windows/macOS/Office/browser).
SPAZZATURA_RE = re.compile(
    r"^(thumbs\.db|desktop\.ini|\.ds_store|ehthumbs(_vista)?\.db|\._.+|~\$.+|\.~lock\..+#|"
    r".+\.(tmp|crdownload|part|partial))$", re.I)

ISTRUZIONI_DEFAULT = """\
Voglio un OneDrive ordinato, mantenendo queste sezioni:
- "Vecchi telefoni/<Modello>"  (es. Vecchi telefoni/Nexus 5, Vecchi telefoni/Sony Ericsson K750i)
- "Vecchi PC/<Marca Modello>"  (es. Vecchi PC/Dell Inspiron, Vecchi PC/Toshiba Satellite)
- "Tablet/<Modello>"
Per il resto proponi poche categorie chiare (es. Foto, Video, Documenti, Musica, Progetti, Software).
Non spezzare i backup di un dispositivo: restano interi sotto il suo modello.
Se non è chiaro a quale dispositivo appartiene una cartella, mettila in "da_decidere".
"""

PROMPT = """\
Sei un assistente che riorganizza un archivio cloud (OneDrive) pieno di vecchi file.
Ricevi SOLO un riepilogo delle cartelle (non i file). Devi proporre regole di spostamento
a livello di cartella. Il calcolo dei doppioni e l'esecuzione li fa uno script locale.

ISTRUZIONI DELL'UTENTE:
{istruzioni}

FORMATO DEL RIEPILOGO: una riga per cartella:
  percorso | n. file | dimensione | estensioni principali | anni (data modifica) | file che hanno copie altrove | indizio automatico ("?" = generico)
"(+N altre sottocartelle)" indica cartelle figlie non elencate: si spostano insieme al padre.

REGOLE PER LA RISPOSTA:
- "da" deve essere ESATTAMENTE un percorso presente nel riepilogo.
- "a" è il percorso finale della cartella (rinomina+spostamento). Il contenuto di "da" finisce dentro "a".
- Una cartella non elencata in "spostamenti" resta dov'è (come le sue sottocartelle senza regola).
- Si possono dare regole su una cartella e su una sua sottocartella: vince la più specifica.
- "a" NON deve trovarsi dentro un'altra cartella "da" (né dentro la propria "da").
- Più regole possono avere la stessa "a" (le cartelle vengono unite).
- "preferisci_tenere": prefissi di cartella da cui tenere l'originale quando un file è duplicato
  (in ordine di preferenza; es. la copia più completa/ordinata).
- Non inventare percorsi. Rispondi SOLO con JSON valido, senza testo attorno, con questo schema:
{{
  "spostamenti": [{{"da": "...", "a": "...", "motivo": "breve"}}],
  "da_decidere": [{{"cartella": "...", "domanda": "breve"}}],
  "preferisci_tenere": ["..."],
  "note": "max 5 righe"
}}

RIEPILOGO:
{riepilogo}
"""


class Errore(Exception):
    """Errore da mostrare all'utente così com'è."""


# ================================================================ utilità

def adesso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def human(n):
    n = float(n)
    for u in ["B", "KB", "MB", "GB", "TB"]:
        if abs(n) < 1024 or u == "TB":
            return f"{int(n)} B" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def parts(p):
    return [x for x in p.split("/") if x]


def dentro(path, prefix):
    """True se path è prefix o sta dentro prefix (per componenti)."""
    return path == prefix or path.startswith(prefix + "/")


def padre(p):
    return p.rsplit("/", 1)[0] if "/" in p else ""


def nome(p):
    return p.rsplit("/", 1)[-1]


def rpath(root, rel):
    if not rel:
        return root
    if root.endswith(":") or root.endswith("/"):
        return root + rel
    return root + "/" + rel


def norm(p):
    p = (p or "").strip().replace("\\", "/")
    p = "/".join(parts(p))
    if any(x in (".", "..") for x in parts(p)):
        raise ValueError(f"percorso non valido: {p!r}")
    return p


def scrivi_atomico(path, testo):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(testo)
        f.flush()
        os.fsync(f.fileno())  # sopravvive a uno spegnimento brusco
    tmp.replace(path)


def indizio(nome_cartella):
    for tipo, rx in INDIZI_RE:
        m = rx.search(nome_cartella)
        if m:
            return tipo, m.group(0)
    return "", ""


def remote_disponibili():
    if not shutil.which("rclone"):
        return []
    try:
        r = subprocess.run(["rclone", "listremotes"], capture_output=True, text=True, timeout=20)
        return [x.strip() for x in r.stdout.splitlines() if x.strip()]
    except (OSError, subprocess.SubprocessError):
        return []


def spazio_remote(remote):
    """Quota del remote (rclone about), oppure None."""
    try:
        base = remote.split(":", 1)[0] + ":" if ":" in remote else remote
        r = subprocess.run(["rclone", "about", "--json", base], capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return None


def comando_scansione(remote):
    return ["rclone", "lsjson", "-R", "--hash", "--files-only", "--fast-list", "--no-mimetype", remote]


CARTELLA_NON_TROVATA = 3   # codice di uscita di rclone per "directory not found"


def comando_elimina(sess, elenco):
    """rclone delete dei file elencati (uno per riga, relativi al remote). Su OneDrive vanno nel cestino."""
    return ["rclone", "-v", "delete", sess.remote, "--files-from-raw", str(elenco)]


# ================================================================ sessione

def _sessione_vuota(nome_s, remote):
    return {
        "formato": 1, "nome": nome_s, "remote": remote, "creata": adesso(), "aggiornata": adesso(),
        "inventario": None,                     # {"data", "file", "byte"}
        "opzioni": {"profondita": 3, "max_figli": 30, "min_dim": 1, "max_caratteri": 150_000},
        "istruzioni": ISTRUZIONI_DEFAULT,
        "ia": {"risposte": {}, "provider": "manuale", "modello_gemini": MODELLO_GEMINI},
        "regole": [],                           # [{"da","a","motivo","origine"}]
        "da_decidere": [],                      # [{"cartella","domanda"}]
        "preferisci_tenere": [],
        "note_ia": "",
        "doppioni": {},                         # chiave gruppo -> {"tieni": [percorsi]}
        "conflitti": {},                        # percorso finale -> "rinomina" | "tieni:<percorso>"
        "omonimi_elimina": [],
        "spazzatura": {"attiva": False, "esclusi": []},
        "esecuzione": None,                     # {"ops", "fatti", "iniziata", "finita", "opzioni"}
        "quota_prima": None, "quota_dopo": None,
    }


class Sessione:
    def __init__(self, cartella):
        self.dir = Path(cartella)
        self.file = self.dir / "sessione.json"
        self.inv = self.dir / "inventario.json"
        self.d = json.loads(self.file.read_text(encoding="utf-8"))
        vuota = _sessione_vuota(self.d.get("nome", self.dir.name), self.d.get("remote", ""))
        for k, v in vuota.items():          # sessioni di versioni precedenti
            self.d.setdefault(k, v)
        for k, v in vuota["opzioni"].items():
            self.d["opzioni"].setdefault(k, v)
        self._files = None
        self._analisi = None

    # -- elenco / creazione
    @staticmethod
    def elenco():
        out = []
        if SESSIONI.exists():
            for d in SESSIONI.iterdir():
                f = d / "sessione.json"
                if f.exists():
                    try:
                        j = json.loads(f.read_text(encoding="utf-8"))
                        out.append({"nome": d.name, "remote": j.get("remote", ""),
                                    "aggiornata": j.get("aggiornata", "")})
                    except (OSError, json.JSONDecodeError):
                        out.append({"nome": d.name, "remote": "?", "aggiornata": "", "rotta": True})
        return sorted(out, key=lambda x: x["aggiornata"], reverse=True)

    @staticmethod
    def nome_valido(nome_s):
        nome_s = re.sub(r"[^\w\- .]", "_", nome_s.strip())[:60].strip(" .")
        if not nome_s:
            raise Errore("nome della sessione vuoto")
        return nome_s

    @classmethod
    def nuova(cls, nome_s, remote):
        nome_s = cls.nome_valido(nome_s)
        d = SESSIONI / nome_s
        if (d / "sessione.json").exists():
            raise Errore(f"esiste già una sessione '{nome_s}'")
        d.mkdir(parents=True, exist_ok=True)
        scrivi_atomico(d / "sessione.json", json.dumps(_sessione_vuota(nome_s, remote), ensure_ascii=False, indent=1))
        s = cls(d)
        s.segna_ultima()
        return s

    @classmethod
    def apri(cls, nome_s):
        d = SESSIONI / nome_s
        f = d / "sessione.json"
        if not f.exists():
            raise Errore(f"sessione '{nome_s}' non trovata")
        try:
            s = cls(d)
        except json.JSONDecodeError:
            bak = d / "sessione.json.bak"
            if not bak.exists():
                raise Errore(f"sessione '{nome_s}' danneggiata e senza copia di riserva")
            shutil.copy2(bak, f)    # ripristino automatico dell'ultima copia buona
            s = cls(d)
        s.segna_ultima()
        return s

    @classmethod
    def ultima(cls):
        try:
            return cls.apri(ULTIMA.read_text().strip())
        except (OSError, Errore):
            el = cls.elenco()
            return cls.apri(el[0]["nome"]) if el else None

    def segna_ultima(self):
        scrivi_atomico(ULTIMA, self.dir.name)

    def salva(self):
        self.d["aggiornata"] = adesso()
        if self.file.exists():
            try:
                shutil.copy2(self.file, self.dir / "sessione.json.bak")
            except OSError:
                pass
        scrivi_atomico(self.file, json.dumps(self.d, ensure_ascii=False, indent=1))

    @property
    def nome(self):
        return self.dir.name

    @property
    def remote(self):
        return self.d["remote"]

    # -- inventario
    @property
    def scansione_parziale(self):
        return self.dir / "inventario.json.parziale"

    def scansione_recuperabile(self):
        """C'è una scansione terminata ma non registrata (es. rclone ha segnalato cartelle illeggibili)?
        Controllo veloce: il file JSON è chiuso ed è più recente dell'inventario registrato."""
        p = self.scansione_parziale
        if not p.exists() or (self.inv.exists() and self.inv.stat().st_mtime >= p.stat().st_mtime):
            return False
        try:
            with open(p, "rb") as f:
                f.seek(max(0, p.stat().st_size - 64))
                fine = f.read().rstrip()
            # "]" = elenco chiuso; "}" = rclone ha finito con errori e non ha scritto la "]" finale
            return fine.endswith(b"]") or fine.endswith(b"}")
        except OSError:
            return False

    def registra_inventario(self, tmp_path, avvisi=()):
        """Registra una scansione. Accetta anche quelle con avvisi di rclone (cartelle illeggibili,
        come il Vault personale di OneDrive) purché il JSON sia completo."""
        try:
            with open(tmp_path, encoding="utf-8") as f:
                json.load(f)
        except json.JSONDecodeError as e:
            if not ripara_elenco(tmp_path):
                raise Errore(f"la scansione non è completa ({e}): rifalla")
        except OSError as e:
            raise Errore(f"la scansione non è leggibile ({e})")
        Path(tmp_path).replace(self.inv)
        self._files = None
        self._analisi = None
        files = self.files()
        self.d["inventario"] = {"data": adesso(), "file": len(files), "byte": sum(f.s for f in files),
                                "avvisi": [a.strip()[:300] for a in avvisi][:30]}
        if self.d.get("esecuzione") and self.d["esecuzione"].get("finita"):
            self.d["esecuzione"] = None     # nuova scansione dopo un'esecuzione completata
        self.salva()

    # -- aggiornamenti dell'inventario senza rifare tutta la scansione
    def _riscrivi_inventario(self, voci):
        scrivi_atomico(self.inv, "[\n" + ",\n".join(json.dumps(v, ensure_ascii=False) for v in voci) + "\n]\n")
        self._files = None
        self._analisi = None
        files = self.files()
        inv = self.d["inventario"] or {"data": adesso()}
        inv.update(file=len(files), byte=sum(f.s for f in files))
        self.d["inventario"] = inv

    def _voci_inventario(self):
        if self.d.get("esecuzione") and not self.d["esecuzione"].get("finita"):
            raise Errore("c'è un'esecuzione interrotta: riprendila o abbandonala prima di cambiare l'inventario")
        with open(self.inv, encoding="utf-8") as f:
            return json.load(f)

    def unisci_scansione_cartella(self, cartella, tmp_path=None, non_trovata=False):
        """Sostituisce nell'inventario il contenuto di 'cartella' con una nuova scansione solo di lei.
        non_trovata=True: la cartella non esiste più, i suoi file vengono tolti. Ritorna (prima, dopo)."""
        cartella = norm(cartella)
        if not cartella:
            raise Errore("per tutta la radice usa la scansione completa")
        nuovi = []
        if not non_trovata:
            try:
                with open(tmp_path, encoding="utf-8") as f:
                    nuovi = json.load(f)
            except json.JSONDecodeError:
                if not ripara_elenco(tmp_path):
                    raise Errore(f"la scansione di «{cartella}» non è completa: riprova")
                with open(tmp_path, encoding="utf-8") as f:
                    nuovi = json.load(f)
        voci = self._voci_inventario()
        resto = [v for v in voci if not dentro(norm(v["Path"]), cartella)]
        prima = len(voci) - len(resto)
        for v in nuovi:
            v["Path"] = cartella + "/" + norm(v["Path"])
        self._riscrivi_inventario(resto + nuovi)
        self.d["inventario"].setdefault("aggiornamenti", []).append(
            {"cartella": cartella, "data": adesso(), "prima": prima, "dopo": len(nuovi)})
        self.d["inventario"]["aggiornamenti"] = self.d["inventario"]["aggiornamenti"][-50:]
        self.salva()
        return prima, len(nuovi)

    def togli_dall_inventario(self, percorsi):
        """Dopo un'eliminazione riuscita: toglie i file dall'inventario (e dalle scelte che li citano)."""
        via = {norm(p) for p in percorsi}
        voci = self._voci_inventario()
        self._riscrivi_inventario([v for v in voci if norm(v["Path"]) not in via])
        self.d["omonimi_elimina"] = [p for p in self.d["omonimi_elimina"] if p not in via]
        self.d["spazzatura"]["esclusi"] = [p for p in self.d["spazzatura"]["esclusi"] if p not in via]
        self.salva()

    def registra_eliminazione(self, percorsi, esito):
        with open(self.dir / "eliminazioni.log", "a", encoding="utf-8") as f:
            f.write(f"# {adesso()} {esito}: {len(percorsi)} file\n" + "".join(p + "\n" for p in percorsi))

    def eta_inventario_giorni(self):
        inv = self.d.get("inventario")
        if not inv:
            return None
        return (datetime.now(timezone.utc) - datetime.fromisoformat(inv["data"])).days

    def files(self):
        if self._files is None:
            if not self.inv.exists():
                raise Errore("manca l'inventario: fai prima la scansione")
            self._files = leggi_inventario(self.inv)
        return self._files

    def analisi(self, ricalcola=False):
        if self._analisi is None or ricalcola:
            self._analisi = analizza(self.files(), self.d["opzioni"])
        return self._analisi

    def invalida(self):
        self._analisi = None

    # -- IA
    def prompt(self):
        return PROMPT.format(istruzioni=self.d["istruzioni"].strip(), riepilogo=self.analisi().testo)

    def chiave_prompt(self, prompt=None):
        return hashlib.sha256((prompt or self.prompt()).encode()).hexdigest()[:16]

    def risposta_salvata(self):
        return self.d["ia"]["risposte"].get(self.chiave_prompt())

    def applica_risposta(self, testo, provider, sostituisci_manuali=False):
        """Interpreta la risposta, la salva in sessione e ne applica le regole.
        Le regole scritte a mano restano (vincono su quelle dell'IA). Ritorna gli errori."""
        dec = estrai_json(testo)
        self.d["ia"]["risposte"][self.chiave_prompt()] = {"testo": testo, "provider": provider, "quando": adesso()}
        cartelle = self.analisi().cartelle
        valide, errori = valida_regole(dec.get("spostamenti", []), cartelle)
        manuali = [] if sostituisci_manuali else [r for r in self.d["regole"] if r.get("origine") == "manuale"]
        da_man = {r["da"] for r in manuali}
        self.d["regole"] = manuali + [dict(r, origine="ia") for r in valide if r["da"] not in da_man]
        self.d["da_decidere"] = [{"cartella": norm(x.get("cartella", "")), "domanda": x.get("domanda", "")}
                                 for x in dec.get("da_decidere", []) if isinstance(x, dict)
                                 and norm(x.get("cartella", "")) in cartelle]
        self.d["preferisci_tenere"] = [norm(x) for x in dec.get("preferisci_tenere", []) if isinstance(x, str) and x]
        self.d["note_ia"] = str(dec.get("note", ""))[:2000]
        self.salva()
        return errori

    # -- regole manuali
    def imposta_regola(self, da, a, motivo="scelta manuale"):
        da = norm(da)
        self.d["regole"] = [r for r in self.d["regole"] if r["da"] != da]
        a = norm(a) if a else ""
        if a and a != da:
            self.d["regole"].append({"da": da, "a": a, "motivo": motivo, "origine": "manuale"})
        self.d["da_decidere"] = [x for x in self.d["da_decidere"] if x["cartella"] != da]
        self.salva()

    def regola_di(self, da):
        return next((r for r in self.d["regole"] if r["da"] == da), None)

    # -- piano
    def piano(self):
        return calcola_piano(self)


# ================================================================ inventario e analisi

@dataclass
class File:
    p: str
    s: int
    t: str
    h: str | None


def leggi_inventario(path):
    files = []
    with open(path, encoding="utf-8") as f:
        dati = json.load(f)
    for e in dati:
        if e.get("IsDir"):
            continue
        h = e.get("Hashes") or {}
        hk = next((k for k in PREF_HASH if h.get(k)), None)
        if hk is None and h:
            hk = sorted(h)[0]
        files.append(File(norm(e["Path"]), int(e.get("Size", 0) or 0), e.get("ModTime", ""),
                          f"{hk}:{h[hk]}" if hk else None))
    return files


def ripara_elenco(path):
    """rclone lsjson che finisce con errori (es. il Vault personale di OneDrive) non scrive la "]"
    finale. Se l'ultima voce è intera, si chiude l'elenco; se è troncata, no. Ritorna True se riparato."""
    p = Path(path)
    testo = p.read_text(encoding="utf-8")
    t = testo.rstrip()
    if not t.startswith("[") or not t.endswith("}"):
        return False
    riparato = t + "\n]\n"
    try:
        json.loads(riparato)
    except json.JSONDecodeError:
        return False
    scrivi_atomico(p, riparato)
    return True


def conta_righe_parziali(path):
    """Quanti file ha già scritto rclone lsjson (una voce per riga)."""
    try:
        with open(path, "rb") as f:
            return max(0, sum(chunk.count(b"\n") for chunk in iter(lambda: f.read(1 << 20), b"")) - 1)
    except OSError:
        return 0


@dataclass
class Gruppo:
    chiave: str
    s: int
    files: list


@dataclass
class Analisi:
    totale_file: int = 0
    totale_byte: int = 0
    gruppi: list = field(default_factory=list)          # doppioni (stesso hash e dimensione)
    gruppo_di: dict = field(default_factory=dict)        # percorso -> chiave gruppo
    omonimi: list = field(default_factory=list)          # [(nome, [File...])] contenuto diverso
    spazzatura: list = field(default_factory=list)       # [File]
    cartelle: set = field(default_factory=set)           # tutte le cartelle esistenti
    stat_cartelle: dict = field(default_factory=dict)    # percorso -> dict (fino alla profondità)
    righe: list = field(default_factory=list)            # righe del riepilogo per l'IA
    coppie: list = field(default_factory=list)           # [(A, B, byte, n)]
    profondita: int = 3
    testo: str = ""
    recuperabile: int = 0


def analizza(files, opz):
    a = Analisi(totale_file=len(files), totale_byte=sum(f.s for f in files))
    min_dim = opz.get("min_dim", 1)

    g = defaultdict(list)
    for f in files:
        if f.h and f.s >= min_dim:
            g[(f.h, f.s)].append(f)
    for (h, s), lst in g.items():
        if len(lst) > 1:
            lst.sort(key=lambda f: f.p.lower())
            k = f"{h}:{s}"
            a.gruppi.append(Gruppo(k, s, lst))
            for f in lst:
                a.gruppo_di[f.p] = k
    a.gruppi.sort(key=lambda gr: -gr.s * (len(gr.files) - 1))
    a.recuperabile = sum(gr.s * (len(gr.files) - 1) for gr in a.gruppi)

    per_nome = defaultdict(list)
    for f in files:
        if f.s >= max(min_dim, 1):
            per_nome[nome(f.p).lower()].append(f)
    for n, lst in per_nome.items():
        if len(lst) > 1 and len({(f.h, f.s) for f in lst}) > 1 and len({padre(f.p) for f in lst}) > 1:
            a.omonimi.append((nome(lst[0].p), sorted(lst, key=lambda f: f.p.lower())))
    a.omonimi.sort(key=lambda x: -sum(f.s for f in x[1]))

    a.spazzatura = [f for f in files if SPAZZATURA_RE.match(nome(f.p))]

    for f in files:
        ps = parts(f.p)[:-1]
        for i in range(1, len(ps) + 1):
            a.cartelle.add("/".join(ps[:i]))

    prof = opz.get("profondita", 3)
    while True:
        a.stat_cartelle, a.righe = _riepilogo(files, a, prof, opz.get("max_figli", 30))
        if len("\n".join(a.righe)) <= opz.get("max_caratteri", 150_000) or prof == 1:
            break
        prof -= 1
    a.profondita = prof
    a.coppie = _coppie(a.gruppi, prof)
    radice = sum(1 for f in files if "/" not in f.p)
    a.testo = "\n".join([
        f"TOTALE: {a.totale_file} file, {human(a.totale_byte)}; file sciolti nella radice: {radice}",
        f"DOPPIONI (stesso hash e dimensione): {len(a.gruppi)} gruppi, {human(a.recuperabile)} recuperabili",
        f"Profondità mostrata: {prof} livelli", "", "CARTELLE:", "\n".join(a.righe), "",
        "COPPIE DI CARTELLE CON PIÙ FILE IDENTICI (aiuta a scegliere cosa tenere):",
        "\n".join(f"{x}  <=>  {y}  ({human(b)} in comune)" for x, y, b, _ in a.coppie[:25]) or "(nessuna)",
    ])
    return a


def _riepilogo(files, a, prof, max_figli):
    cart = defaultdict(lambda: {"n": 0, "s": 0, "ext": Counter(), "y0": 9999, "y1": 0, "dup": 0})
    for f in files:
        ps = parts(f.p)[:-1]
        n = nome(f.p)
        ext = n.rsplit(".", 1)[-1].lower()[:6] if "." in n else "-"
        y = int(f.t[:4]) if f.t[:4].isdigit() else None
        dup = f.p in a.gruppo_di
        for i in range(1, min(len(ps), prof) + 1):
            c = cart["/".join(ps[:i])]
            c["n"] += 1
            c["s"] += f.s
            c["ext"][ext] += f.s
            if y:
                c["y0"] = min(c["y0"], y)
                c["y1"] = max(c["y1"], y)
            if dup:
                c["dup"] += f.s
    figli = defaultdict(list)
    for p in cart:
        figli[padre(p)].append(p)
    righe = []

    def visita(pd):
        ff = sorted(figli.get(pd, []), key=lambda p: -cart[p]["s"])
        mostrati = ff if pd == "" else ff[:max_figli]
        for p in sorted(mostrati, key=str.lower):
            c = cart[p]
            c["indizio"] = indizio(nome(p))
            anni = "?" if not c["y1"] else str(c["y1"]) if c["y0"] == c["y1"] else f"{c['y0']}-{c['y1']}"
            c["anni"] = anni
            ind = f"{c['indizio'][0]}: {c['indizio'][1]}" if c["indizio"][0] else ""
            righe.append(" | ".join(x for x in [
                p, f"{c['n']} file", human(c["s"]), ",".join(e for e, _ in c["ext"].most_common(3)), anni,
                f"con copie altrove {human(c['dup'])}" if c["dup"] else "", ind] if x))
            visita(p)
        if len(ff) > len(mostrati):
            altri = ff[len(mostrati):]
            for x in altri:
                cart[x]["nascosta"] = True
            righe.append(f"{pd}/(+{len(altri)} altre sottocartelle, {human(sum(cart[x]['s'] for x in altri))})")

    visita("")
    return {k: v for k, v in cart.items() if not v.get("nascosta") and "anni" in v}, righe


def _coppie(gruppi, prof):
    peso, conta = Counter(), Counter()
    for g in gruppi:
        dirs = sorted({"/".join(parts(f.p)[:-1][:prof]) or "(radice)" for f in g.files})
        for i in range(len(dirs)):
            for j in range(i + 1, len(dirs)):
                peso[(dirs[i], dirs[j])] += g.s
                conta[(dirs[i], dirs[j])] += 1
    return [(x, y, b, conta[(x, y)]) for (x, y), b in peso.most_common(500)]


# ================================================================ IA

def estrai_json(testo):
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", testo.strip())
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j < 0:
        raise Errore("la risposta dell'IA non contiene JSON")
    try:
        return json.loads(t[i:j + 1])
    except json.JSONDecodeError as e:
        raise Errore(f"JSON della risposta non valido: {e}")


def leggi_chiave_gemini():
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"].strip()
    try:
        return CHIAVE_GEMINI.read_text().strip()
    except OSError:
        return ""


def salva_chiave_gemini(chiave):
    CONF.mkdir(parents=True, exist_ok=True)
    if not chiave:
        CHIAVE_GEMINI.unlink(missing_ok=True)
        return
    fd = os.open(CHIAVE_GEMINI, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(chiave.strip() + "\n")
    os.chmod(CHIAVE_GEMINI, 0o600)


def chiama_gemini(prompt, modello, chiave=None):
    chiave = chiave or leggi_chiave_gemini()
    if not chiave:
        raise Errore("manca la chiave API di Gemini")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modello}:generateContent"
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": chiave})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:400]
        hint = {404: " (modello inesistente: cambia il nome del modello)",
                429: " (quota gratuita esaurita: riprova più tardi o usa la copia manuale)",
                400: " (richiesta rifiutata: chiave errata o testo troppo lungo?)",
                403: " (chiave non valida o non abilitata)"}.get(e.code, "")
        raise Errore(f"Gemini HTTP {e.code}{hint}: {msg}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise Errore(f"Gemini non raggiungibile: {e}")
    try:
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError):
        raise Errore(f"risposta di Gemini inattesa: {json.dumps(data)[:400]}")


def chiama_claude(prompt, cwd, modello="haiku"):
    if not shutil.which("claude"):
        raise Errore("comando 'claude' (Claude Code) non trovato")
    # Eseguito nella cartella della sessione: non carica CLAUDE.md di altri progetti.
    r = subprocess.run(["claude", "-p", "--model", modello], input=prompt, capture_output=True, text=True,
                       cwd=cwd, timeout=600)
    if r.returncode != 0:
        raise Errore(f"Claude Code ha fallito: {(r.stderr or r.stdout)[:400]}")
    return r.stdout


def valida_regole(regole, cartelle):
    """Ritorna (regole valide, messaggi). Scarta quelle con cartelle inesistenti o malformate."""
    out, err, viste = [], [], set()
    for r in regole:
        if not isinstance(r, dict):
            continue
        try:
            da, a = norm(r.get("da")), norm(r.get("a"))
        except ValueError as e:
            err.append(str(e))
            continue
        if not da or not a:
            err.append(f"regola incompleta scartata: {r}")
        elif da not in cartelle:
            err.append(f"cartella inesistente scartata: {da}")
        elif da in viste:
            err.append(f"regola doppia per {da}: tengo la prima")
        elif da != a:
            viste.add(da)
            out.append({"da": da, "a": a, "motivo": str(r.get("motivo", ""))[:200]})
    return out, err


def errori_regole(regole):
    """Incoerenze che impedirebbero un'esecuzione corretta."""
    err = []
    for r in regole:
        for q in regole:
            if dentro(r["a"], q["da"]):
                err.append(f"«{r['da']}» → «{r['a']}»: la destinazione sta dentro «{q['da']}», che viene "
                           f"spostata. Usa direttamente il percorso finale.")
    return err


# ================================================================ piano

@dataclass
class Piano:
    elimina: list = field(default_factory=list)        # [(percorso, motivo, tenuto/None, byte)]
    rinomina: list = field(default_factory=list)       # [(da, a)] nello stesso posto, prima degli spostamenti
    spostamenti: list = field(default_factory=list)    # regole ordinate dalla più profonda
    finale: dict = field(default_factory=dict)         # originale -> percorso finale
    conflitti: dict = field(default_factory=dict)      # finale -> [originali] non risolti
    conflitti_tutti: dict = field(default_factory=dict)  # finale -> [originali] (anche risolti)
    errori: list = field(default_factory=list)
    tieni_auto: dict = field(default_factory=dict)     # chiave gruppo -> percorsi tenuti
    byte_liberati: int = 0
    file_spostati: int = 0

    @property
    def eseguibile(self):
        return not self.conflitti and not self.errori


def _indice_regole(regole):
    return {r["da"]: r for r in regole}


def destinazione(p, idx):
    ps = parts(p)
    for i in range(len(ps), 0, -1):
        r = idx.get("/".join(ps[:i]))
        if r:
            return r["a"] + p[len(r["da"]):]
    return p


def rango_copia(f, sess, finale=None):
    pref = sess.d["preferisci_tenere"]
    incerte = [x["cartella"] for x in sess.d["da_decidere"]]
    idx = next((i for i, x in enumerate(pref) if dentro(f.p, x)), len(pref))
    incerto = any(dentro(f.p, x) for x in incerte if x)
    return (idx, incerto, len(parts(f.p)), f.t or "9999", f.p.lower())


def tenuti_gruppo(g, sess):
    """Copie da tenere e se la scelta è manuale. Lista vuota = l'utente ha scelto di eliminarle TUTTE."""
    scelta = sess.d["doppioni"].get(g.chiave)
    if scelta and scelta.get("nessuna"):
        return [], True
    if scelta:
        tieni = [p for p in scelta.get("tieni", []) if any(f.p == p for f in g.files)]
        if tieni:
            return tieni, True
    return [min(g.files, key=lambda f: rango_copia(f, sess)).p], False


def calcola_piano(sess):
    a = sess.analisi()
    files = sess.files()
    regole = [r for r in sess.d["regole"] if r["da"] in a.cartelle]   # ignora cartelle sparite
    pl = Piano()
    pl.errori = errori_regole(regole)
    idx = _indice_regole(regole)

    via = {}
    for g in a.gruppi:
        tieni, _ = tenuti_gruppo(g, sess)
        pl.tieni_auto[g.chiave] = tieni
        for f in g.files:
            if f.p not in tieni:
                via[f.p] = ("doppione", tieni[0], f.s) if tieni else \
                    ("doppione: eliminate TUTTE le copie (scelta tua)", None, f.s)
    if sess.d["spazzatura"]["attiva"]:
        esclusi = set(sess.d["spazzatura"]["esclusi"])
        for f in a.spazzatura:
            if f.p not in esclusi and f.p not in via:
                via[f.p] = ("spazzatura", None, f.s)
    dim = {f.p: f.s for f in files}
    for p in sess.d["omonimi_elimina"]:
        if p in dim and p not in via:
            via[p] = ("omonimo scelto", None, dim[p])

    # posizioni finali e conflitti
    rimasti = [f for f in files if f.p not in via]
    per_finale = defaultdict(list)
    for f in rimasti:
        per_finale[destinazione(f.p, idx)].append(f.p)
    # File identici che finiscono nello stesso posto non sono un conflitto: ne resta uno.
    per_p = {f.p: f for f in files}
    for fin, orig in per_finale.items():
        if len(orig) > 1:
            visti, restano = {}, []
            for p in sorted(orig, key=lambda p: rango_copia(per_p[p], sess)):
                k = (per_p[p].h, per_p[p].s) if per_p[p].h else ("", p)
                if k in visti:
                    via[p] = ("identico, unito nella stessa cartella", visti[k], per_p[p].s)
                else:
                    visti[k] = p
                    restano.append(p)
            per_finale[fin] = restano
    pl.conflitti_tutti = {k: v for k, v in per_finale.items() if len(v) > 1}
    occupati = set(per_finale)
    esistenti = {f.p for f in files}
    rinominati = {}
    for fin, orig in sorted(pl.conflitti_tutti.items()):
        scelta = sess.d["conflitti"].get(fin, "")
        if scelta.startswith("tieni:") and scelta[6:] in orig:
            for p in orig:
                if p != scelta[6:]:
                    via[p] = ("conflitto: tenuta l'altra versione", scelta[6:], dim[p])
        elif scelta == "rinomina":
            for p in orig[1:]:
                base, ext = (nome(p).rsplit(".", 1) + [""])[:2] if "." in nome(p) else (nome(p), "")
                n = 2
                while True:
                    nuovo_nome = f"{base} ({n})" + (f".{ext}" if ext else "")
                    nuovo = (padre(p) + "/" if padre(p) else "") + nuovo_nome
                    nuova_fin = destinazione(nuovo, idx)
                    if nuovo not in esistenti and nuova_fin not in occupati:
                        break
                    n += 1
                rinominati[p] = nuovo
                occupati.add(nuova_fin)
                esistenti.add(nuovo)
        else:
            pl.conflitti[fin] = orig

    pl.rinomina = sorted(rinominati.items())
    pl.elimina = sorted(((p, m, t, s) for p, (m, t, s) in via.items()), key=lambda x: x[0].lower())
    pl.byte_liberati = sum(x[3] for x in pl.elimina)
    for f in files:
        if f.p in via:
            continue
        orig = rinominati.get(f.p, f.p)
        pl.finale[f.p] = destinazione(orig, idx)
    pl.file_spostati = sum(1 for k, v in pl.finale.items() if k != v)
    pl.spostamenti = sorted(regole, key=lambda r: (-len(parts(r["da"])), r["da"].lower()))
    return pl


def albero_finale(pl, files, livelli=3):
    """{cartella: [n file, byte]} della nuova struttura, fino a 'livelli'."""
    dim = {f.p: f.s for f in files}
    alb = defaultdict(lambda: [0, 0])
    for orig, fin in pl.finale.items():
        ps = parts(fin)[:-1]
        for i in range(1, min(len(ps), livelli) + 1):
            x = alb["/".join(ps[:i])]
            x[0] += 1
            x[1] += dim[orig]
    return alb


# ================================================================ operazioni

def operazioni(sess, pl, opz):
    """Elenco ordinato di operazioni rclone. opz: doppioni, spostamenti, vuote (bool)."""
    root = sess.remote
    ops = []
    if opz.get("doppioni", True) and pl.elimina:
        lista = sess.dir / "da_eliminare.txt"
        scrivi_atomico(lista, "".join(p + "\n" for p, *_ in pl.elimina))
        ops.append({"id": "elimina", "desc": f"Elimina {len(pl.elimina)} file ({human(pl.byte_liberati)})",
                    "args": ["delete", root, "--files-from-raw", str(lista)]})
    if opz.get("spostamenti", True):
        for i, (da, a) in enumerate(pl.rinomina):
            ops.append({"id": f"rinomina-{i}", "desc": f"Rinomina {da} → {nome(a)}",
                        "args": ["moveto", rpath(root, da), rpath(root, a)]})
        for i, r in enumerate(pl.spostamenti):
            ops.append({"id": f"sposta-{i}", "desc": f"Sposta {r['da']} → {r['a']}",
                        "args": ["move", rpath(root, r["da"]), rpath(root, r["a"]), "--delete-empty-src-dirs"]})
    if opz.get("vuote"):
        ops.append({"id": "vuote", "desc": "Rimuovi le cartelle rimaste vuote",
                    "args": ["rmdirs", root, "--leave-root"]})
    return ops


def regola_per(p, idx):
    ps = parts(p)
    for i in range(len(ps), 0, -1):
        r = idx.get("/".join(ps[:i]))
        if r:
            return r
    return None


def script_annulla(sess, ops, pl):
    """Script che rimette ogni file spostato esattamente dov'era (anche dalle cartelle unite).
    Le eliminazioni si recuperano dal cestino di OneDrive, non da qui."""
    q = lambda s: "'" + s.replace("'", "'\\''") + "'"  # noqa: E731
    root = sess.remote
    cart = sess.dir / "annulla"
    shutil.rmtree(cart, ignore_errors=True)
    cart.mkdir()
    idx = _indice_regole(pl.spostamenti)
    rinominati = dict(pl.rinomina)
    per_regola = defaultdict(list)
    for orig in pl.finale:
        nome_reale = rinominati.get(orig, orig)
        r = regola_per(nome_reale, idx)
        if r:
            per_regola[r["da"]].append(nome_reale[len(r["da"]) + 1:])
    righe = ["#!/bin/sh", "# Annulla gli spostamenti fatti da Tidy My Cloud: ogni file torna dov'era.",
             "# I file eliminati si recuperano dal cestino di OneDrive, non da qui.", "set -e",
             'cd "$(dirname "$0")"']
    fatti_spost = any(op["id"].startswith("sposta") for op in ops)
    if fatti_spost:
        for n, r in enumerate(reversed(pl.spostamenti)):
            elenco = per_regola.get(r["da"])
            if not elenco:
                continue
            f = cart / f"{n:04d}.txt"
            scrivi_atomico(f, "".join(x + "\n" for x in elenco))
            righe.append(f"rclone -v move {q(rpath(root, r['a']))} {q(rpath(root, r['da']))} "
                         f"--files-from-raw {q('annulla/' + f.name)}")
    if any(op["id"].startswith("rinomina") for op in ops):
        for da, a in reversed(pl.rinomina):
            righe.append(f"rclone -v moveto {q(rpath(root, a))} {q(rpath(root, da))}")
    p = sess.dir / "annulla_spostamenti.sh"
    scrivi_atomico(p, "\n".join(righe) + "\n")
    os.chmod(p, 0o755)
    return p


def comando_rclone(op, prova, log=None):
    cmd = ["rclone", "-v", "--stats-one-line", "--stats", "15s"]
    if prova:
        cmd.append("--dry-run")
    if log:
        cmd += ["--log-file", str(log)]
    return cmd + op["args"]


def inizia_esecuzione(sess, opz):
    """Congela il piano in sessione (o riprende quello interrotto). Ritorna l'esecuzione."""
    ex = sess.d.get("esecuzione")
    if ex and not ex.get("finita"):
        return ex
    if ex and ex.get("finita"):
        raise Errore("questa sessione è già stata eseguita: rifai la scansione prima di un nuovo piano")
    pl = sess.piano()
    if not pl.eseguibile:
        raise Errore("il piano ha conflitti o errori da risolvere")
    ops = operazioni(sess, pl, opz)
    ex = {"ops": ops, "fatti": [], "iniziata": adesso(), "finita": None, "opzioni": opz}
    sess.d["esecuzione"] = ex
    script_annulla(sess, ops, pl)
    sess.salva()
    return ex


def abbandona_esecuzione(sess):
    """Dimentica un'esecuzione interrotta (per ripianificare). Se qualcosa era già stato fatto,
    l'inventario non è più affidabile: serve una nuova scansione."""
    ex = sess.d.get("esecuzione")
    if ex and ex.get("fatti") and not ex.get("opzioni", {}).get("prova"):
        ex["finita"] = adesso()
        ex["abbandonata"] = True
    else:
        sess.d["esecuzione"] = None
    sess.salva()


def segna_fatta(sess, op_id):
    ex = sess.d["esecuzione"]
    if op_id not in ex["fatti"]:
        ex["fatti"].append(op_id)
    if len(ex["fatti"]) >= len(ex["ops"]):
        ex["finita"] = adesso()
    sess.salva()


def scrivi_report(sess, pl):
    """File leggibili del piano, nella cartella della sessione (report/)."""
    import csv
    import io
    d = sess.dir / "report"
    d.mkdir(exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["elimina", "motivo", "copia tenuta", "byte"])
    w.writerows(pl.elimina)
    scrivi_atomico(d / "eliminati.csv", buf.getvalue())
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["da", "a", "motivo", "origine"])
    w.writerows([r["da"], r["a"], r.get("motivo", ""), r.get("origine", "")] for r in pl.spostamenti)
    scrivi_atomico(d / "spostamenti.csv", buf.getvalue())
    scrivi_atomico(d / "conflitti.txt", "".join(f"{k}\n" + "".join(f"   <- {x}\n" for x in v)
                                                for k, v in sorted(pl.conflitti.items())))
    alb = albero_finale(pl, sess.files())
    scrivi_atomico(d / "anteprima_albero.txt", "".join(
        f"{'    ' * (len(parts(p)) - 1)}{nome(p)}/  ({n} file, {human(b)})\n"
        for p, (n, b) in sorted(alb.items(), key=lambda x: x[0].lower())))
    return d


# ================================================================ eliminazione immediata

def senza_altre_copie(sess, percorsi):
    """Quanti dei file scelti NON hanno un'altra copia che resta: (file unici, gruppi eliminati del tutto)."""
    a = sess.analisi()
    scelti = set(percorsi)
    per_chiave = {g.chiave: g for g in a.gruppi}
    unici, gruppi = 0, set()
    for p in scelti:
        k = a.gruppo_di.get(p)
        if k is None:
            unici += 1
        elif all(f.p in scelti for f in per_chiave[k].files):
            gruppi.add(k)
    return unici, len(gruppi)


def elimina_subito(sess, percorsi):
    """Elimina ora dal cloud (rclone delete: su OneDrive finiscono nel cestino) e aggiorna l'inventario.
    Ritorna l'output di rclone; solleva Errore se rclone fallisce (l'inventario resta com'era)."""
    percorsi = sorted({norm(p) for p in percorsi if p})
    if not percorsi:
        raise Errore("nessun file scelto")
    elenco = sess.dir / "elimina_ora.txt"
    scrivi_atomico(elenco, "".join(p + "\n" for p in percorsi))
    r = subprocess.run(comando_elimina(sess, elenco), capture_output=True, text=True, timeout=3600)
    uscita = (r.stdout + r.stderr).strip()
    if r.returncode != 0:
        sess.registra_eliminazione(percorsi, f"FALLITA (codice {r.returncode})")
        raise Errore(f"rclone non è riuscito a eliminare (codice {r.returncode}):\n{uscita[-1500:]}\n\n"
                     "Se alcuni file sono stati eliminati lo stesso, riscansiona la cartella.")
    sess.registra_eliminazione(percorsi, "eliminati")
    sess.togli_dall_inventario(percorsi)
    return uscita


# ================================================================ impostazioni dell'app (finestra)

IMPOSTAZIONI = CONF / "impostazioni.json"
ICONE_DIR = Path(__file__).resolve().parent / "icone"
ICONA_PREDEFINITA = "3-glitch"
NOME_APP = "tidy-my-cloud"
AUTOSTART = _XDG_CONF / "autostart" / f"{NOME_APP}.desktop"
ICONA_MENU = _XDG_DATA / "icons/hicolor/scalable/apps" / f"{NOME_APP}.svg"


def icone_disponibili():
    """Varianti dell'icona: [(nome file senza .svg, etichetta)], in ordine."""
    out = []
    for f in ICONE_DIR.glob("*.svg"):
        n, _, etichetta = f.stem.partition("-")
        out.append((int(n) if n.isdigit() else 99, f.stem, etichetta.replace("-", " ").capitalize()))
    return [(s, e) for _, s, e in sorted(out)]


def impostazioni():
    d = {"icona": ICONA_PREDEFINITA, "chiudi_in_tray": True}
    try:
        d.update(json.loads(IMPOSTAZIONI.read_text()))
    except (OSError, json.JSONDecodeError):
        pass
    if not (ICONE_DIR / f"{d['icona']}.svg").exists():
        d["icona"] = ICONA_PREDEFINITA
    return d


def salva_impostazioni(d):
    scrivi_atomico(IMPOSTAZIONI, json.dumps(d, ensure_ascii=False, indent=1))
    # copia semplice per install.sh (che è in sh e non legge JSON)
    scrivi_atomico(CONF / "icona", d["icona"] + "\n")


def file_icona(nome=None):
    return ICONE_DIR / f"{nome or impostazioni()['icona']}.svg"


def installa_icona_menu(nome):
    """Aggiorna l'icona della voce di menu (stessa variante scelta nell'app)."""
    try:
        ICONA_MENU.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file_icona(nome), ICONA_MENU)
    except OSError:
        pass


def avvio_automatico_attivo():
    return AUTOSTART.exists()


def imposta_avvio_automatico(attivo):
    """Avvio all'accesso: parte nascosta nella tray. Percorso con $HOME: vale su ogni PC (restore)."""
    if not attivo:
        AUTOSTART.unlink(missing_ok=True)
        return
    scrivi_atomico(AUTOSTART, f"""[Desktop Entry]
Type=Application
Name=Tidy My Cloud
Comment=Avvio nascosto nella tray
Exec=sh -c 'exec "$HOME/.local/bin/{NOME_APP}-gui" --tray'
Icon={NOME_APP}
Terminal=false
X-GNOME-Autostart-enabled=true
""")
