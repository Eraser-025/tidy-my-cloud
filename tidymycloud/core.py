"""Motore di Tidy My Cloud: sessioni, analisi, IA, piano, operazioni.

Usato sia dal terminale (cli.py) sia dalla finestra (gui.py). Solo libreria standard.

Principi:
- tutto il calcolo è locale; l'IA riceve solo un riepilogo delle cartelle;
- ogni decisione sta nella sessione (sessione.json), salvata subito e in modo atomico,
  così un arresto improvviso non fa perdere né le scelte né le risposte dell'IA;
- l'esecuzione è un elenco di operazioni rclone, segnate una per una come fatte:
  dopo un'interruzione si riprende da dove ci si era fermati.
"""

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import lingua, opzioni, sistema
from .lingua import _

try:
    VERSIONE = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
except OSError:
    VERSIONE = "0.2.0"


_XDG_DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
_XDG_CONF = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
DATI = Path(os.environ.get("TMC_DATI") or sistema.cartella_dati())
CONF = Path(os.environ.get("TMC_CONF") or sistema.cartella_conf())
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
        fatto.append(_("automatic startup"))
    return fatto
CHIAVE_GEMINI = CONF / "gemini.key"
ULTIMA = CONF / "ultima_sessione"
MODELLO_GEMINI = os.environ.get("TMC_GEMINI_MODEL", "gemini-3.5-flash")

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
SEZIONE_INDIZIO = {"telefono": _("Old phones"), "telefono?": _("Old phones"),
                   "pc": _("Old PCs"), "pc?": _("Old PCs"), "tablet": _("Tablet")}

# File di sistema senza valore (generati da Windows/macOS/Office/browser).
SPAZZATURA_RE = re.compile(
    r"^(thumbs\.db|desktop\.ini|\.ds_store|ehthumbs(_vista)?\.db|\._.+|~\$.+|\.~lock\..+#|"
    r".+\.(tmp|crdownload|part|partial))$", re.I)

ISTRUZIONI_DEFAULT = _("I want an organized archive, keeping these sections:\n- \"Old phones/[Model]\" (e.g., Old phones/Nexus "
                       "5, Old phones/Sony Ericsson K750i)\n- \"Old PCs/[Brand Model]\" (e.g., Old PCs/Dell Inspiron, Old "
                       "PCs/Toshiba Satellite)\n- \"Tablet/[Model]\"\nFor the rest, suggest a few clear categories (e.g., "
                       "Photos, Videos, Documents, Music, Projects, Software).\nDo not split device backups: they remain "
                       "intact under their model.\nIf it is not clear which device a folder belongs to, put it in "
                       "\"da_decidere\".\n")

ISTRUZIONI_LOCALE = ISTRUZIONI_DEFAULT

PROMPT = """\
Sei un assistente che riorganizza {archivio} pieno di vecchi file.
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


class Interrotto(Errore):
    """Operazione fermata dall'utente: niente è cambiato."""


from . import caveau  # noqa: E402 - usa le classi d'errore appena definite

caveau.configura(Errore, Interrotto)
Bloccato = caveau.Bloccato      # sessione protetta e chiusa: serve password o chiave


def cartella_caveau():
    """Dove stanno le sessioni protette (cifrate): impostazione «cartella_caveau», altrimenti DATI/caveau."""
    return Path(impostazioni().get("cartella_caveau") or DATI / "caveau").expanduser()


# Sessioni protette («Protetti»): in sessioni/<nome>/ resta solo caveau.json, il resto è nel caveau cifrato
# e, quando è aperta, si usa la cartella montata ($XDG_RUNTIME_DIR/tidy-my-cloud-aperti/<nome>).
CUSTODE = caveau.Custode(SESSIONI, "tidy-my-cloud", cartella_caveau, CONF / "caveau.json",
                         "tidy-my-cloud-sessione-nascosta", "sessione.json")


# ================================================================ utilità

SI = _("YES")          # da scrivere per le azioni che non si possono annullare


def ha_scritto_si(testo):
    return testo.strip() in (SI, "YES")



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
        raise ValueError(_("invalid path: {p!r}").format(p=p))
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


def scrivi_elenco(path, percorsi, locale):
    """Elenco di file da eliminare. PC: separati da un carattere nullo (un nome può contenere un a capo).
    Cloud: uno per riga, come vuole rclone --files-from-raw; un nome con un a capo indicherebbe altri file."""
    if locale:
        return scrivi_atomico(path, "".join(p + "\0" for p in percorsi))
    strani = [p for p in percorsi if "\n" in p or "\r" in p]
    if strani:
        raise Errore(_("rclone cannot delete a file with a newline in the name: {x!r}. Rename it or remove it from "
                       "deletions.").format(x=strani[0]))
    scrivi_atomico(path, "".join(p + "\n" for p in percorsi))


def leggi_elenco(path):
    testo = Path(path).read_text(encoding="utf-8")
    return [x for x in testo.split("\0" if "\0" in testo else "\n") if x]


def indizio(nome_cartella):
    for tipo, rx in INDIZI_RE:
        m = rx.search(nome_cartella)
        if m:
            return tipo, m.group(0)
    return "", ""


CLOUD_SYNC_CONF = _XDG_CONF / "cloud-sync" / "config.toml"
NOMI_TIPO = {"onedrive": "OneDrive", "drive": "Google Drive", "dropbox": "Dropbox", "mega": "MEGA",
             "box": "Box", "pcloud": "pCloud", "s3": "S3", "webdav": "WebDAV", "sftp": "SFTP",
             "ftp": "FTP", "smb": "SMB", "protondrive": "Proton Drive", "koofr": "Koofr",
             "jottacloud": "Jottacloud", "yandex": "Yandex Disk", "local": _("local drive"),
             "crypt": _("encrypted"), "alias": "alias", "union": _("union"), "combine": _("union")}


# cloud che non distinguono maiuscole e minuscole nei nomi (come li considera rclone)
CLOUD_SENZA_MAIUSCOLE = {"onedrive", "dropbox", "box", "smb", "jottacloud"}


def _cloud_sync_remote():
    """Impostazioni dei remote in Cloud-sync (icona, cartella radice), se è installato."""
    try:
        import tomllib
        with open(CLOUD_SYNC_CONF, "rb") as f:
            return tomllib.load(f).get("remotes", {}) or {}
    except (OSError, ValueError, ImportError):
        return {}


def elenco_remote():
    """I cloud già configurati in rclone: [{"remote", "nome", "tipo", "etichetta", "icona", "radice"}].
    Il nome è quello di rclone, lo stesso che mostra Cloud-sync; da Cloud-sync si prendono icona e
    cartella radice (se impostate)."""
    if not sistema.trova_rclone():
        return []
    try:
        r = subprocess.run(["rclone", "listremotes", "--long"], capture_output=True, encoding="utf-8", errors="replace", timeout=20,
                           **sistema.senza_console())
    except (OSError, subprocess.SubprocessError):
        return []
    cs = _cloud_sync_remote()
    out = []
    for riga_ in r.stdout.splitlines():
        if ":" not in riga_:
            continue
        nome_r, tipo = riga_.rsplit(":", 1)
        nome_r, tipo = nome_r.strip(), tipo.strip()
        conf = cs.get(nome_r) or {}
        icona_cs = conf.get("icon") if isinstance(conf.get("icon"), str) and Path(conf["icon"]).exists() else ""
        out.append({"remote": nome_r + ":", "nome": nome_r, "tipo": tipo,
                    "etichetta": f"{nome_r}  ·  {NOMI_TIPO.get(tipo, tipo)}",
                    "icona": icona_cs, "radice": str(conf.get("root", "") or "")})
    return out


def _scelta_predefinita(opzione):
    d = opzione.get("Default")
    if isinstance(d, bool):
        return "true" if d else "false"
    return "" if d is None else str(d)


def collega_onedrive(nome="OneDrive", al_link=None):
    """Collega un account OneDrive a rclone: si apre il browser per il login Microsoft (rclone lo apre da
    sé), poi si sceglie il drive principale. Stesso metodo di Cloud-sync: «rclone config create
    --non-interactive» una domanda alla volta; i drive con id «b!…», che su alcuni account personali
    rispondono 400 (rclone issue #8695), si provano per ultimi. Ritorna il nome del remote creato.
    al_link(url): chiamata con l'indirizzo del login, da aprire a mano se il browser non parte."""
    if not sistema.trova_rclone():
        raise Errore(_("rclone is missing"))
    esistenti = {r["nome"] for r in elenco_remote()}
    base, n = nome, 2
    while nome in esistenti:
        nome, n = f"{base}-{n}", n + 1
    risposte = {"config_is_local": "true", "config_type": "onedrive"}
    rifiutati, ultimo = {}, None

    def passo(args, timeout):
        p = subprocess.Popen(["rclone", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                             **sistema.senza_console())
        timer = threading.Timer(timeout, p.kill)
        timer.start()
        err = []
        try:
            for riga_ in p.stderr:
                err.append(riga_)
                m = re.search(r"(http://127\.0\.0\.1:\d+/auth\?state=\S+)", riga_)
                if m and al_link:
                    al_link(m.group(1))
            out = p.stdout.read()
            p.wait()
        finally:
            timer.cancel()
            if p.poll() is None:
                p.kill()
        if p.returncode != 0:
            raise Errore(next((x.strip() for x in reversed(err) if x.strip()), _("rclone config failed")))
        return json.loads(out or "{}", strict=False)

    try:
        r = passo(["config", "create", nome, "onedrive", "--non-interactive"], 120)
        for _x in range(30):
            if not r.get("State"):
                return nome
            opz = r.get("Option") or {}
            nome_opz = opz.get("Name", "")
            if r.get("Error"):
                if not ultimo:
                    raise Errore(r["Error"])
                rifiutati[ultimo] = r["Error"]
            ultimo = None
            if not opz:
                risposta = ""
            elif nome_opz == "config_driveid":
                candidati = [e["Value"] for e in opz.get("Examples") or [] if e.get("Value")]
                if _scelta_predefinita(opz) and _scelta_predefinita(opz) not in candidati:
                    candidati.append(_scelta_predefinita(opz))
                candidati = sorted((c for c in candidati if c not in rifiutati), key=lambda c: c.startswith("b!"))
                if not candidati:
                    raise Errore(_("OneDrive rejected all account drives (rclone issue #8695)"))
                risposta = ultimo = candidati[0]
            else:
                risposta = risposte.get(nome_opz, _scelta_predefinita(opz))
            login = nome_opz == "config_is_local" and risposta == "true"
            r = passo(["config", "update", nome, "--continue", "--non-interactive", "--state", r["State"],
                       "--result", risposta], 600 if login else 120)
        raise Errore(_("rclone setup interrupted: too many questions"))
    except BaseException:
        subprocess.run(["rclone", "config", "delete", nome], capture_output=True, timeout=30,
                       **sistema.senza_console())     # niente remote a metà
        raise


def e_locale(remote):
    """True se la 'sorgente' è una cartella del PC e non un remote rclone.
    Su Windows «C:\\…» e «\\\\server\\…» sono cartelle, non un remote chiamato «C»."""
    remote = (remote or "").strip()
    if remote.startswith(("/", "~")):
        return True
    if sistema.WINDOWS and (remote.startswith("\\\\") or re.match(r"^[A-Za-z]:([\\/]|$)", remote)):
        return True
    return not re.match(r"^[^/\\:]+:", remote)


def tipo_remote(remote):
    if e_locale(remote):
        return "locale"
    base = remote.split(":", 1)[0]
    return next((r["tipo"] for r in elenco_remote() if r["nome"] == base), "")


def cartelle_remote(remote, timeout=90):
    """Sottocartelle dirette di un remote o di una cartella (per sfogliare). Solleva Errore."""
    if e_locale(remote):
        p = Path(os.path.expanduser(remote))
        try:
            return sorted((x.name for x in p.iterdir() if x.is_dir() and not x.is_symlink()), key=str.lower)
        except OSError as e:
            raise Errore(_("cannot read {p}: {e}").format(p=p, e=e))
    try:
        r = subprocess.run(["rclone", "lsf", "--dirs-only", remote], capture_output=True, encoding="utf-8", errors="replace", **sistema.senza_console(),
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Errore(_("rclone did not respond in time"))
    except OSError as e:
        raise Errore(str(e))
    if r.returncode != 0:
        raise Errore(_("rclone cannot list {remote}:\n{x}").format(remote=remote, x=r.stderr.strip()[-600:]))
    return sorted((x.rstrip("/") for x in r.stdout.splitlines() if x.strip()), key=str.lower)


def spazio_remote(remote):
    """Quota del remote (rclone about), oppure None."""
    try:
        base = remote.split(":", 1)[0] + ":" if ":" in remote else remote
        r = subprocess.run(["rclone", "about", "--json", base], capture_output=True, encoding="utf-8", errors="replace", timeout=60,
                           **sistema.senza_console())
        return json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return None


def comando_scansione(remote):
    """Solo per i cloud (rclone lsjson con gli hash). Le cartelle del PC: scansiona_locale."""
    if e_locale(remote):
        raise Errore(_("PC folders are not scanned with rclone"))
    return ["rclone", "lsjson", "-R", "--hash", "--files-only", "--fast-list", "--no-mimetype", remote]


# cartelle di sistema che non si guardano mai (cestini, dati di sistema di Windows)
_SALTA = re.compile(r"^(\.Trash(-\d+)?|\$RECYCLE\.BIN|System Volume Information|\.Trash-.*)$", re.I)


def scansiona_locale(radice, uscita, fermati=None):
    """Elenca i file di una cartella del PC nello stesso formato di rclone lsjson (una voce per riga).
    Legge solo i metadati (os.scandir: niente file aperti). Su Windows i file «solo online» di OneDrive
    vengono segnati con "Online": true e non saranno mai letti. Collegamenti simbolici e junction
    saltati. Ritorna gli avvisi (cartelle illeggibili). Solleva Errore se la radice non c'è."""
    radice = Path(os.path.expanduser(str(radice)))
    if not radice.is_dir():
        raise Errore(_("folder {radice} does not exist").format(radice=radice))
    avvisi = []
    n = 0
    # La virgola si scrive PRIMA della voce seguente, ma sulla riga di quella precedente: un elenco interrotto
    # finisce con una virgola e non può passare per completo
    in_attesa = ""
    with open(uscita, "w", encoding="utf-8") as out:
        out.write("[\n")
        pila = [(radice, "")]
        while pila:
            if fermati and fermati():
                raise Errore(_("scan stopped"))
            cartella, rel = pila.pop()
            try:
                voci = list(os.scandir(cartella))
            except OSError as e:
                avvisi.append("ERROR : " + "{x}: {x2}".format(x=rel or '.', x2=e.strerror or e))
                continue
            for e in voci:  # type: ignore[misc]
                try:
                    if e.is_symlink() or (hasattr(e, "is_junction") and e.is_junction()):
                        continue
                    try:
                        e.name.encode("utf-8")
                    except UnicodeEncodeError:       # nomi di vecchi dischi (es. Latin-1): non si possono salvare
                        leggibile = os.fsencode(e.name).decode("utf-8", "replace")
                        avvisi.append("ERROR : " + _("{x}{leggibile}: name with invalid characters, skipped").format(x=rel + '/' if rel else '', leggibile=leggibile))
                        continue
                    p_rel = f"{rel}/{e.name}" if rel else e.name
                    if e.is_dir(follow_symlinks=False):
                        if not _SALTA.match(e.name):
                            pila.append((Path(e.path), p_rel))
                        continue
                    st = e.stat(follow_symlinks=False)
                except OSError as err:
                    avvisi.append("ERROR : " + "{name}: {x}".format(name=e.name, x=err.strerror or err))
                    continue
                voce = {"Path": p_rel, "Name": e.name, "Size": st.st_size,
                        "ModTime": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(), "IsDir": False}
                if sistema.attributi_online(st):
                    voce["Online"] = True
                if st.st_nlink > 1 and st.st_ino:
                    # collegamento fisico (hardlink): stessi dati sul disco di un altro nome. Su Windows
                    # os.scandir non dà inode e numero di collegamenti (0): lì non si riconoscono
                    voce["Inode"] = f"{st.st_dev}:{st.st_ino}"
                if in_attesa:
                    out.write(in_attesa + ",\n")
                in_attesa = json.dumps(voce, ensure_ascii=False)
                n += 1
                if n % 2000 == 0:
                    out.flush()
        out.write((in_attesa + "\n" if in_attesa else "") + "]\n")
    return avvisi


CARTELLA_NON_TROVATA = 3   # codice di uscita di rclone per "directory not found"


def comando_elimina(sess, elenco):
    """Cloud: rclone delete dei file elencati (sui servizi con cestino, come OneDrive, ci finiscono)."""
    return ["rclone", "-v", "delete", sess.remote, "--files-from-raw", str(elenco)]


def cestino_di(sess):
    """Dove finiscono i file eliminati, detto in parole."""
    if sess.locale:
        return _("PC trash")
    t = sess.tipo
    return _("{t} trash").format(t=NOMI_TIPO.get(t, t)) if t else _("cloud trash")


def dove(sess):
    return _("from PC") if sess.locale else _("from cloud")


# ================================================================ sessione

def _sessione_vuota(nome_s, remote):
    return {
        "formato": 1, "nome": nome_s, "remote": remote, "creata": adesso(), "aggiornata": adesso(),
        "inventario": None,                     # {"data", "file", "byte"}
        "opzioni": {"profondita": 3, "max_figli": 30, "min_dim": 1, "max_caratteri": 150_000,
                    # copia da tenere in automatico (criterio_copia); nelle sessioni vecchie mancano:
                    # valgono "predefinita" e nome_pulito spento, così il loro piano non cambia da solo
                    "regola_copia": "predefinita", "nome_pulito": True},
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
        # Sessioni create prima della 0.9.0: «nome pulito» resta spento, il loro piano non cambia da solo
        self.d["opzioni"].setdefault("nome_pulito", False)
        for k, v in vuota["opzioni"].items():
            self.d["opzioni"].setdefault(k, v)
        self._files = None
        self._analisi = None
        self._blocco = threading.Lock()     # la finestra salva una scelta mentre un altro thread salva gli hash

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
        for n in CUSTODE.visibili():
            x = {"nome": n, "remote": _("🔒 protected"), "aggiornata": "", "protetta": True,
                 "aperta": CUSTODE.aperto(n)}
            if x["aperta"]:
                try:
                    j = json.loads((CUSTODE.punto(n) / "sessione.json").read_text(encoding="utf-8"))
                    x.update(remote=j.get("remote", ""), aggiornata=j.get("aggiornata", ""))
                except (OSError, json.JSONDecodeError):
                    pass
            out.append(x)
        return sorted(out, key=lambda x: x["aggiornata"], reverse=True)

    @staticmethod
    def nome_valido(nome_s):
        nome_s = re.sub(r"[^\w\- .]", "_", nome_s.strip())[:60].strip(" .")
        if not nome_s:
            raise Errore(_("empty session name"))
        return nome_s

    @classmethod
    def nuova(cls, nome_s, remote):
        nome_s = cls.nome_valido(nome_s)
        remote = (remote or "").strip()
        if not remote:
            raise Errore(_("choose a cloud or a PC folder"))
        if e_locale(remote):
            remote = os.path.abspath(os.path.expanduser(remote))
            if not os.path.isdir(remote):
                raise Errore(_("the folder {remote} does not exist").format(remote=remote))
        d = SESSIONI / nome_s
        if (d / "sessione.json").exists() or CUSTODE.protezione(nome_s):
            raise Errore(_("a session '{nome_s}' already exists").format(nome_s=nome_s))
        d.mkdir(parents=True, exist_ok=True)
        vuota = _sessione_vuota(nome_s, remote)
        vuota["tipo"] = tipo_remote(remote)
        if vuota["tipo"] == "locale":
            vuota["istruzioni"] = ISTRUZIONI_LOCALE
        scrivi_atomico(d / "sessione.json", json.dumps(vuota, ensure_ascii=False, indent=1))
        s = cls(d)
        s.segna_ultima()
        return s

    @classmethod
    def apri(cls, nome_s):
        d = CUSTODE.cartella(nome_s)        # Bloccato se è protetta e chiusa
        f = d / "sessione.json"
        if not f.exists():
            raise Errore(_("session '{nome_s}' not found").format(nome_s=nome_s))
        try:
            s = cls(d)
        except json.JSONDecodeError:
            bak = d / "sessione.json.bak"
            if not bak.exists():
                raise Errore(_("session '{nome_s}' is damaged and has no backup copy").format(nome_s=nome_s))
            shutil.copy2(bak, f)    # ripristino automatico dell'ultima copia buona
            s = cls(d)
        s.segna_ultima()
        return s

    @classmethod
    def ultima(cls):
        """L'ultima sessione usata (Bloccato se è protetta e chiusa), o la più recente non protetta."""
        try:
            return cls.apri(ULTIMA.read_text(encoding="utf-8").strip())
        except Bloccato:
            raise
        except (OSError, Errore):
            el = [x for x in cls.elenco() if not x.get("protetta") and not x.get("rotta")]
            return cls.apri(el[0]["nome"]) if el else None

    def segna_ultima(self):
        # una sessione nascosta non lascia il suo nome in giro
        prot = CUSTODE.protezione(self.dir.name) if self.protetta else None
        scrivi_atomico(ULTIMA, "" if prot and prot.get("nascosto") else self.dir.name)

    @property
    def protetta(self):
        return CUSTODE.e_protetta(self.dir)

    @staticmethod
    def elimina(nome_s):
        """Cancella la sessione da questo PC (anche il suo caveau, se è protetta). Il cloud non si tocca."""
        if CUSTODE.protezione(nome_s):
            CUSTODE.elimina(nome_s)
        else:
            shutil.rmtree(SESSIONI / nome_s, ignore_errors=True)

    def salva(self):
        with self._blocco:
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

    @property
    def locale(self):
        return e_locale(self.remote)

    @property
    def tipo(self):
        """'locale' o il tipo rclone (onedrive, drive, mega…); chiesto a rclone una volta sola."""
        if "tipo" not in self.d:
            t = tipo_remote(self.remote)
            if not t:
                return ""        # rclone non disponibile ora: si riprova la prossima volta
            self.d["tipo"] = t
        return self.d["tipo"]

    @property
    def senza_maiuscole(self):
        """True se per questa sorgente «Foto/a.jpg» e «foto/A.jpg» sono lo stesso posto."""
        return sistema.WINDOWS if self.locale else self.tipo in CLOUD_SENZA_MAIUSCOLE

    def descrizione_archivio(self):
        if self.locale:
            return "una cartella del disco del PC"
        t = self.tipo
        # per OneDrive il testo resta quello delle versioni precedenti (le risposte salvate restano valide)
        return f"un archivio cloud ({NOMI_TIPO.get(t, t) if t else 'cloud'})"

    # -- inventario
    @property
    def scansione_parziale(self):
        return self.dir / "inventario.json.parziale"

    def scansione_recuperabile(self):
        """C'è una scansione terminata ma non registrata (es. rclone ha segnalato cartelle illeggibili)?
        Controllo veloce: il file è più recente dell'inventario registrato ed è chiuso da «]», oppure rclone era
        arrivato in fondo (segna_scansione_finita). Senza quel segno un elenco che finisce con «}» può essere
        una scansione interrotta: rclone scrive ogni voce intera, quindi non si distinguerebbe."""
        p = self.scansione_parziale
        if not p.exists() or (self.inv.exists() and self.inv.stat().st_mtime >= p.stat().st_mtime):
            return False
        try:
            with open(p, "rb") as f:
                f.seek(max(0, p.stat().st_size - 64))
                fine = f.read().rstrip()
            # "]" = elenco chiuso; "}" = rclone ha finito con errori e non ha scritto la "]" finale
            return fine.endswith(b"]") or (fine.endswith(b"}") and self._scansione_finita.exists())
        except OSError:
            return False

    @property
    def _scansione_finita(self):
        return self.dir / "inventario.json.finita"

    def segna_scansione_finita(self, finita=True):
        """finita=False all'avvio di una scansione; True quando rclone è uscito da solo (anche con errori)."""
        if finita:
            self._scansione_finita.touch()
        else:
            self._scansione_finita.unlink(missing_ok=True)

    def registra_inventario(self, tmp_path, avvisi=()):
        """Registra una scansione. Accetta anche quelle con avvisi di rclone (cartelle illeggibili,
        come il Vault personale di OneDrive) purché il JSON sia completo."""
        try:
            with open(tmp_path, encoding="utf-8") as f:
                json.load(f)
        except json.JSONDecodeError as e:
            if not ripara_elenco(tmp_path):
                raise Errore(_("the scan is not complete ({e}): run it again").format(e=e))
        except OSError as e:
            raise Errore(_("the scan is not readable ({e})").format(e=e))
        Path(tmp_path).replace(self.inv)
        self.segna_scansione_finita(False)
        self._files = None
        self._analisi = None
        files = self.files()
        self.d["inventario"] = {"data": adesso(), "file": len(files), "byte": sum(f.s for f in files),
                                "avvisi": [a.strip()[:300] for a in avvisi][:30]}
        if self.locale:
            self.d["inventario"]["hash_completi"] = False   # diventa True con completa_hash_locali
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
            raise Errore(_("there is an interrupted execution: resume or abandon it before changing the inventory"))
        with open(self.inv, encoding="utf-8") as f:
            return json.load(f)

    def unisci_scansione_cartella(self, cartella, tmp_path=None, non_trovata=False):
        """Sostituisce nell'inventario il contenuto di 'cartella' con una nuova scansione solo di lei.
        non_trovata=True: la cartella non esiste più, i suoi file vengono tolti. Ritorna (prima, dopo)."""
        cartella = "/".join(parts(cartella))
        if not cartella:
            raise Errore(_("for the entire root, use the full scan"))
        nuovi = []
        if not non_trovata:
            try:
                with open(tmp_path, encoding="utf-8") as f:
                    nuovi = json.load(f)
            except json.JSONDecodeError:
                if not ripara_elenco(tmp_path):
                    raise Errore(_("the scan of «{cartella}» is not complete: try again").format(cartella=cartella))
                with open(tmp_path, encoding="utf-8") as f:
                    nuovi = json.load(f)
        voci = self._voci_inventario()
        resto = [v for v in voci if not dentro(v["Path"], cartella)]
        prima = len(voci) - len(resto)
        for v in nuovi:
            v["Path"] = cartella + "/" + v["Path"]
        self._riscrivi_inventario(resto + nuovi)
        if self.locale and nuovi:
            self.d["inventario"]["hash_completi"] = False
        self.d["inventario"].setdefault("aggiornamenti", []).append(
            {"cartella": cartella, "data": adesso(), "prima": prima, "dopo": len(nuovi)})
        self.d["inventario"]["aggiornamenti"] = self.d["inventario"]["aggiornamenti"][-50:]
        self.salva()
        return prima, len(nuovi)

    def hash_mancanti(self):
        """Cartella del PC: quanti file con dimensione uguale a un altro non hanno ancora l'hash."""
        if not self.locale or not self.inv.exists():
            return 0
        voci = [v for v in self._voci_inventario() if not v.get("IsDir") and not v.get("Online")]
        per_dim = Counter(int(v.get("Size") or 0) for v in voci)
        return sum(1 for v in voci if per_dim[int(v.get("Size") or 0)] > 1 and int(v.get("Size") or 0) > 0
                   and not (v.get("Hashes") or {}).get("md5"))

    def completa_hash_locali(self, avanzamento=None, fermati=None):
        """Cartella del PC: calcola l'MD5 solo dei file che hanno la stessa dimensione di un altro (gli
        unici candidati a essere doppioni). Prima un'impronta veloce (primi e ultimi 64 KB), poi il
        file intero solo se anche l'impronta coincide. avanzamento(fatti, totale, byte_letti).
        fermati(): True per interrompere (il lavoro fatto si salva). Ritorna i file calcolati."""
        if not self.locale:
            return 0
        radice = Path(os.path.expanduser(self.remote))
        voci = self._voci_inventario()
        file_v = [v for v in voci if not v.get("IsDir")]
        # Memoria delle impronte: un file con stesso percorso, dimensione e data di una scansione
        # precedente (anche di un'altra sessione) riprende l'MD5 senza essere riletto
        memoria = leggi_impronte()
        self.impronte_riprese = 0
        for v in file_v:
            if not (v.get("Hashes") or {}).get("md5"):
                m = memoria.get(str(radice / v["Path"]))
                if m and m[0] == int(v.get("Size") or 0) and m[1] == v.get("ModTime"):
                    v.setdefault("Hashes", {})["md5"] = m[2]
                    self.impronte_riprese += 1
        per_dim = defaultdict(list)
        for v in file_v:
            s = int(v.get("Size") or 0)
            if s > 0:
                per_dim[s].append(v)
        # i file solo online (OneDrive su Windows) non si leggono mai: leggerli li scaricherebbe
        candidati = [[v for v in lst if not v.get("Online")] for lst in per_dim.values()]
        candidati = [lst for lst in candidati if len(lst) > 1
                     and any(not (v.get("Hashes") or {}).get("md5") for v in lst)]
        totale = sum(len(lst) for lst in candidati)
        fatti = letti = calcolati = 0
        BLOCCO = 1 << 16

        def leggi(v, intero):
            nonlocal letti
            h = hashlib.md5()
            percorso = radice / v["Path"]
            if sistema.solo_online(percorso):       # ricontrollo appena prima di aprire
                v["Online"] = True
                raise OSError(_("online-only file: cannot read it"))
            with open(percorso, "rb") as f:
                if intero:
                    for b in iter(lambda: f.read(1 << 20), b""):
                        h.update(b)
                        letti += len(b)
                else:
                    h.update(f.read(BLOCCO))
                    s = int(v["Size"])
                    if s > 2 * BLOCCO:
                        f.seek(s - BLOCCO)
                        h.update(f.read(BLOCCO))
                    letti += min(s, 2 * BLOCCO)
            return h.hexdigest()

        interrotto = False
        for lst in candidati:
            if fermati and fermati():
                interrotto = True
                break
            s = lst[0]["Size"]
            impronte = defaultdict(list)
            for v in lst:
                if (v.get("Hashes") or {}).get("md5"):
                    impronte["noto"].append(v)    # già calcolato: si confronta comunque
                    continue
                try:
                    impronte[leggi(v, int(s) <= 2 * BLOCCO)].append(v)
                except OSError:
                    pass                           # file sparito o illeggibile: niente hash
            noti = impronte.pop("noto", [])
            for imp, gruppo in impronte.items():
                if len(gruppo) + len(noti) < 2:
                    continue
                for v in gruppo:
                    try:
                        md5 = imp if int(s) <= 2 * BLOCCO else leggi(v, True)
                    except OSError:
                        continue
                    v.setdefault("Hashes", {})["md5"] = md5
                    calcolati += 1
            fatti += len(lst)
            if avanzamento:
                avanzamento(fatti, totale, letti)
        if calcolati or self.impronte_riprese:
            self._riscrivi_inventario(voci)
        if calcolati or self.impronte_riprese or memoria:
            salva_impronte(memoria, radice, file_v)
        self.d["inventario"]["hash_completi"] = not interrotto
        self.d["inventario"]["solo_online"] = sum(1 for v in file_v if v.get("Online"))
        self.salva()
        return calcolati

    def togli_dall_inventario(self, percorsi):
        """Dopo un'eliminazione riuscita: toglie i file dall'inventario (e dalle scelte che li citano)."""
        via = set(percorsi)
        voci = self._voci_inventario()
        self._riscrivi_inventario([v for v in voci if v["Path"] not in via])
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
                raise Errore(_("missing inventory: run the scan first"))
            self._files = leggi_inventario(self.inv)
        return self._files

    def analisi(self, ricalcola=False):
        if self._analisi is None or ricalcola:
            self._analisi = analizza(self.files(), self.d["opzioni"], filtri_analisi())
        return self._analisi

    # -- IA
    def prompt(self):
        testo = PROMPT.format(archivio=self.descrizione_archivio(), istruzioni=self.d["istruzioni"].strip(),
                              riepilogo=self.analisi().testo)
        # in italiano la richiesta resta identica a prima: le risposte salvate si ritrovano dalla sua impronta
        in_che_lingua = lingua.per_ia()
        return testo if in_che_lingua == "italiano" else \
            f'{testo}\nScrivi "motivo", "domanda" e "note" in {in_che_lingua}.'

    def chiave_prompt(self, prompt=None):
        return hashlib.sha256((prompt or self.prompt()).encode()).hexdigest()[:16]

    def risposta_salvata(self):
        r = self.d["ia"]["risposte"].get(self.chiave_prompt())
        return r if r and not e_la_richiesta(r.get("testo", "")) else None

    def applica_risposta(self, testo, provider, sostituisci_manuali=False):
        """Interpreta la risposta, la salva in sessione e ne applica le regole.
        Le regole scritte a mano restano (vincono su quelle dell'IA). Ritorna gli errori."""
        dec = estrai_json(testo)
        cartelle = self.analisi().cartelle
        spost, incerte_extra = separa_da_decidere(dec.get("spostamenti") or [])
        if incerte_extra:
            dec["da_decidere"] = list(dec.get("da_decidere") or []) + [
                x for x in incerte_extra
                if not any(isinstance(y, dict) and y.get("cartella") == x["cartella"]
                           for y in dec.get("da_decidere") or [])]
        valide, errori = valida_regole(spost, cartelle)
        errori += [_("«{cartella}»: the AI wanted to put it in a «da_decidere» folder; it stays where it is, among the "
                     "folders to decide").format(cartella=x['cartella']) for x in incerte_extra]
        if not valide and not dec.get("da_decidere") and any(r.get("origine") == "ia" for r in self.d["regole"]):
            raise Errore(_("the response contains no valid rules: current rules remain unchanged.")
                         + ("\n\n" + "\n".join(errori[:8]) if errori else ""))
        self.d["ia"]["risposte"][self.chiave_prompt()] = {"testo": testo, "provider": provider, "quando": adesso()}
        manuali = [] if sostituisci_manuali else [r for r in self.d["regole"] if r.get("origine") == "manuale"]
        da_man = {r["da"] for r in manuali}
        self.d["regole"] = manuali + [dict(r, origine="ia") for r in valide if r["da"] not in da_man]
        incerte = [("/".join(parts(str(x.get("cartella") or ""))), str(x.get("domanda") or ""))
                   for x in dec.get("da_decidere") or [] if isinstance(x, dict)]
        # le cartelle a cui hai già dato una destinazione a mano non sono più da decidere
        self.d["da_decidere"] = [{"cartella": c, "domanda": d} for c, d in incerte if c in cartelle and c not in da_man]
        self.d["preferisci_tenere"] = ["/".join(parts(x)) for x in dec.get("preferisci_tenere") or []
                                       if isinstance(x, str) and parts(x)]
        self.d["note_ia"] = str(dec.get("note") or "")[:2000]
        self.salva()
        return errori

    # -- regole manuali
    def imposta_regola(self, da, a, motivo=_("manual choice")):
        da = "/".join(parts(da))
        self.d["regole"] = [r for r in self.d["regole"] if r["da"] != da]
        a = norm(a) if a else ""
        if a and a != da:
            self.d["regole"].append({"da": da, "a": a, "motivo": motivo, "origine": "manuale"})
        self.d["da_decidere"] = [x for x in self.d["da_decidere"] if x["cartella"] != da]
        self.salva()

    def regola_di(self, da):
        return next((r for r in self.d["regole"] if r["da"] == da), None)

    # -- piano
    def piano(self, opz=None):
        """opz (come in operazioni): se si sposta senza eliminare, il piano tiene conto dei file che restano."""
        opz = opz or {}
        return calcola_piano(self, elimina=opz.get("doppioni", True) or not opz.get("spostamenti", True))


# ================================================================ inventario e analisi

@dataclass
class File:
    p: str
    s: int
    t: str
    h: str | None
    i: str | None = None        # cartelle del PC: "dispositivo:inode" se il file ha collegamenti fisici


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
        # il percorso resta com'è: togliere spazi o cambiare «\\» indicherebbe un altro file
        files.append(File(e["Path"], int(e.get("Size", 0) or 0), e.get("ModTime", ""),
                          f"{hk}:{h[hk]}" if hk else None, e.get("Inode")))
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
    fuori: set = field(default_factory=set)     # percorsi dei file esclusi: mai eliminati
    esclusi: int = 0            # file lasciati fuori dalle esclusioni (Opzioni → Esclusioni)
    ignorati: int = 0           # gruppi segnati «non sono doppioni»
    collegati: int = 0          # nomi in più di file con collegamenti fisici (non sono doppioni)


def analizza(files, opz, filtri=None):
    """filtri (filtri_analisi): {"escluso": File -> bool, "ignorati": chiavi dei gruppi «non sono doppioni»}.
    Si applicano DOPO il riepilogo per l'IA: il testo della richiesta non cambia (la risposta salvata è
    legata al suo hash), cambiano solo gruppi, omonimi e spazzatura proposti."""
    a = Analisi(totale_file=len(files), totale_byte=sum(f.s for f in files))
    min_dim = opz.get("min_dim", 1)

    g = defaultdict(list)
    for f in files:
        if f.h and f.s >= min_dim:
            g[(f.h, f.s)].append(f)
    for (h, s), lst in g.items():
        if len(lst) > 1:
            lst.sort(key=lambda f: f.p.lower())
            if any(f.i for f in lst):
                # collegamenti fisici: due nomi degli stessi dati non sono doppioni (eliminarne uno non
                # libera spazio). Resta un nome per inode, il primo in ordine alfabetico
                visti, tenuti = set(), []
                for f in lst:
                    if f.i and f.i in visti:
                        a.collegati += 1
                        continue
                    visti.add(f.i)
                    tenuti.append(f)
                lst = tenuti
                if len(lst) < 2:
                    continue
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
        "\n".join(f"{x}  <=>  {y}  ({human(b)} in comune)" for x, y, b, _x in a.coppie[:25]) or "(nessuna)",
    ])
    if filtri:
        _applica_filtri(a, files, filtri.get("escluso"), set(filtri.get("ignorati") or ()))
    return a


def _applica_filtri(a, files, escluso, ignorati):
    """Toglie dalle proposte i file esclusi e i gruppi «non sono doppioni». Un gruppo che resta con
    una sola copia non è più un gruppo: il file escluso non viene mai eliminato."""
    if not escluso and not ignorati:
        return
    fuori = {f.p for f in files if escluso(f)} if escluso else set()
    a.fuori, a.esclusi = fuori, len(fuori)
    gruppi = []
    for gr in a.gruppi:
        if gr.chiave in ignorati:
            a.ignorati += 1
            continue
        resto = [f for f in gr.files if f.p not in fuori]
        if len(resto) >= 2:
            gruppi.append(gr if len(resto) == len(gr.files) else Gruppo(gr.chiave, gr.s, resto))
    a.gruppi = gruppi
    a.gruppo_di = {f.p: gr.chiave for gr in gruppi for f in gr.files}
    a.recuperabile = sum(gr.s * (len(gr.files) - 1) for gr in gruppi)
    if fuori:
        omonimi = []
        for n, lst in a.omonimi:
            resto = [f for f in lst if f.p not in fuori]
            if len(resto) > 1 and len({(f.h, f.s) for f in resto}) > 1 and len({padre(f.p) for f in resto}) > 1:
                omonimi.append((n, resto))
        a.omonimi = omonimi
        a.spazzatura = [f for f in a.spazzatura if f.p not in fuori]


# ================================================================ memoria delle impronte (cartelle del PC)

IMPRONTE = DATI / "impronte-locali.json"


def leggi_impronte():
    """{percorso assoluto: [dimensione, data, md5]}"""
    try:
        d = json.loads(IMPRONTE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def salva_impronte(memoria, radice, file_v):
    """Aggiorna la memoria con gli MD5 di questa cartella; toglie i file di questa cartella che non ci
    sono più (le altre cartelle restano com'erano)."""
    prefisso = str(radice).rstrip("/\\") + os.sep
    attuali = {}
    for v in file_v:
        md5 = (v.get("Hashes") or {}).get("md5")
        if md5:
            attuali[str(radice / v["Path"])] = [int(v.get("Size") or 0), v.get("ModTime"), md5]
    nuova = {k: x for k, x in memoria.items() if not k.startswith(prefisso)}
    nuova.update(attuali)
    try:
        scrivi_atomico(IMPRONTE, json.dumps(nuova, ensure_ascii=False, separators=(",", ":")))
    except OSError:
        pass        # la memoria è solo un'accelerazione


# ================================================================ esclusioni e «non sono doppioni»

ESCLUSIONI_VUOTE = {"schemi": [], "nascosti": False, "max_mb": 0}
NON_DOPPIONI = CONF / "non-doppioni.json"


def esclusioni():
    """Esclusioni (uguali per tutte le sessioni): schemi di nomi o percorsi, file nascosti, dimensione massima."""
    e = dict(ESCLUSIONI_VUOTE)
    e.update(impostazioni().get("esclusioni") or {})
    return e


def salva_esclusioni(e):
    d = impostazioni()
    schemi = [x.strip().strip("/") for x in e.get("schemi", []) if x and x.strip().strip("/")]
    d["esclusioni"] = {"schemi": list(dict.fromkeys(schemi)), "nascosti": bool(e.get("nascosti")),
                       "max_mb": max(0, int(e.get("max_mb") or 0))}
    salva_impostazioni(d)


def filtro_esclusioni(e=None):
    """Funzione File -> True se escluso, o None se non c'è nessuna esclusione.
    Schema senza «/» (es. node_modules, *.tmp, .git): vale per il nome di qualunque cartella o file.
    Schema con «/» (es. Foto/2014, */Cache): un percorso dalla radice, con tutto ciò che contiene.
    Maiuscole e minuscole non contano; * e ? come nei nomi di file."""
    e = e or esclusioni()
    nomi = [x for x in e["schemi"] if "/" not in x]
    percorsi = [x for x in e["schemi"] if "/" in x]
    re_nome = re.compile("|".join(fnmatch.translate(x) for x in nomi), re.I) if nomi else None
    re_perc = re.compile("|".join(f"(?:{fnmatch.translate(x)[:-2]})(?:/.*)?\\Z" for x in percorsi), re.I | re.S) \
        if percorsi else None
    nascosti = e["nascosti"]
    massimo = int(e["max_mb"] or 0) * 1024 * 1024
    if not (re_nome or re_perc or nascosti or massimo):
        return None

    def escluso(f):
        if massimo and f.s > massimo:
            return True
        ps = f.p.split("/")
        if nascosti and any(x.startswith(".") for x in ps):
            return True
        if re_nome and any(re_nome.match(x) for x in ps):
            return True
        return bool(re_perc and re_perc.match(f.p))
    return escluso


def non_doppioni():
    """Gruppi segnati «non sono doppioni»: {chiave: {"nome", "data"}}. Valgono per tutte le sessioni
    (la chiave è hash e dimensione: stesso contenuto, ovunque si trovi)."""
    try:
        d = json.loads(NON_DOPPIONI.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def segna_non_doppioni(gruppi):
    d = non_doppioni()
    for g in gruppi:
        d[g.chiave] = {"nome": nome(g.files[0].p), "data": adesso()}
    scrivi_atomico(NON_DOPPIONI, json.dumps(d, ensure_ascii=False, indent=1))
    return len(gruppi)


def togli_non_doppioni(chiavi=None):
    """Toglie alcune chiavi (None = tutte). Ritorna quante ne ha tolte."""
    d = non_doppioni()
    via = list(d) if chiavi is None else [k for k in chiavi if k in d]
    for k in via:
        d.pop(k)
    scrivi_atomico(NON_DOPPIONI, json.dumps(d, ensure_ascii=False, indent=1))
    return len(via)


def filtri_analisi():
    return {"escluso": filtro_esclusioni(), "ignorati": set(non_doppioni())}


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
                p, f"{c['n']} file", human(c["s"]), ",".join(e for e, _x in c["ext"].most_common(3)), anni,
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

def _e_modello(dec):
    """True se è lo schema d'esempio contenuto nella richiesta ("da": "...")."""
    sp = dec.get("spostamenti")
    return isinstance(sp, list) and bool(sp) and all(
        isinstance(r, dict) and str(r.get("da", "")).strip(". ") == "" for r in sp)


def e_la_richiesta(testo):
    """La "risposta" è in realtà la richiesta incollata per sbaglio (senza la risposta vera)?"""
    if "REGOLE PER LA RISPOSTA" not in testo:
        return False
    try:
        estrai_json(testo)
        return False
    except Errore:
        return True


def estrai_json(testo):
    """Trova il JSON della risposta. Accetta anche testo attorno (es. richiesta + risposta incollate
    insieme): si usa l'ultimo oggetto con "spostamenti" che non sia lo schema d'esempio."""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", testo.strip())
    dec = json.JSONDecoder()
    trovati, primo_errore = [], None
    i = t.find("{")
    while i >= 0:
        try:
            obj, fine = dec.raw_decode(t, i)
        except json.JSONDecodeError as e:
            primo_errore = primo_errore or e
            i = t.find("{", i + 1)
            continue
        if isinstance(obj, dict):
            trovati.append(obj)
        i = t.find("{", fine)
    buoni = [o for o in trovati if any(k in o for k in ("spostamenti", "da_decidere", "preferisci_tenere"))]
    veri = [o for o in buoni if not _e_modello(o)]
    if veri:
        return veri[-1]
    if buoni:
        raise Errore(_("you pasted the REQUEST, not the AI response: it contains only the example schema (\"da\": \"...\"). "
                       "Please paste the JSON returned by the AI."))
    if not trovati and primo_errore is None:
        raise Errore(_("the AI response does not contain JSON"))
    raise Errore(_("invalid response JSON{x}").format(x=f': {primo_errore}' if primo_errore else ''))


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


_API_GEMINI = "https://generativelanguage.googleapis.com/v1beta"
# modelli dell'elenco che non scrivono testo (voce, immagini, musica, agenti, robot…): non servono qui
_GEMINI_NO = ("tts", "image", "banana", "lyria", "robotics", "computer-use", "antigravity", "deep-research",
              "transcribe", "embedding", "customtools", "veo", "imagen", "aqa", "live", "audio")
# chiamati con un nome che Google ha ritirato per le chiavi nuove: si passa al predefinito
MODELLI_RITIRATI = {"gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash", "gemini-1.5-pro"}


def _errore_gemini(e):
    """Errore leggibile da una risposta HTTP di Gemini (vecchio e nuovo formato)."""
    grezzo = e.read().decode(errors="replace")
    try:
        msg = json.loads(grezzo)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        msg = grezzo[:400] or _("(empty response)")
    hint = {404: (" " + _("(model not available for your key: choose another one from the menu)")),
            429: (" " + _("(free quota exhausted: try again later, choose a «lite» model, or use manual copy)")),
            400: (" " + _("(request refused: incorrect key or text too long?)")),
            401: (" " + _("(invalid key)")),
            403: (" " + _("(invalid or unauthorized key)")),
            503: (" " + _("(model overloaded right now: try again shortly or choose another one)"))}.get(e.code, "")
    return Errore(_("Gemini HTTP {code}{hint}: {x}").format(code=e.code, hint=hint, x=msg[:400]))


def _gemini(metodo, percorso, chiave, corpo=None, timeout=60):
    chiave = (chiave or leggi_chiave_gemini()).strip()
    if not chiave:
        raise Errore(_("Gemini API key is missing"))
    req = urllib.request.Request(f"{_API_GEMINI}/{percorso}", method=metodo,
                                 data=json.dumps(corpo).encode() if corpo is not None else None,
                                 headers={"Content-Type": "application/json", "x-goog-api-key": chiave})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise _errore_gemini(e)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise Errore(_("Gemini unreachable: {e}").format(e=e))
    except ValueError:
        raise Errore(_("Gemini response not readable"))


def modelli_gemini(chiave=None):
    """Modelli di testo che la chiave può usare: [(id, nome leggibile)], i più nuovi prima.
    Leggere l'elenco non consuma quota."""
    out, pagina = [], ""
    for _x in range(10):
        d = _gemini("GET", "models?pageSize=200" + (f"&pageToken={pagina}" if pagina else ""), chiave)
        for m in d.get("models", []):
            mid = m.get("name", "").removeprefix("models/")
            if (mid.startswith("gemini") and "generateContent" in m.get("supportedGenerationMethods", [])
                    and not any(x in mid for x in _GEMINI_NO)):
                out.append((mid, m.get("displayName") or mid))
        pagina = d.get("nextPageToken")
        if not pagina:
            break

    def chiave_ord(x):
        num = re.findall(r"\d+(?:\.\d+)?", x[0])
        return (-float(num[0]) if num else 0, "latest" in x[0], "preview" in x[0], "lite" in x[0], x[0])
    return sorted(dict(out).items(), key=chiave_ord)


def chiama_gemini(prompt, modello, chiave=None, timeout=300):
    """Una richiesta a Gemini (Interactions API, quella che Google chiede per i modelli nuovi)."""
    data = _gemini("POST", "interactions", chiave,
                   {"model": modello, "input": prompt, "generation_config": {"temperature": 0.2}}, timeout)
    testi = [c.get("text", "") for st in data.get("steps", []) if st.get("type") == "model_output"
             for c in st.get("content", []) if c.get("type", "text") == "text"]
    if not testi:   # formato vecchio (generateContent), per sicurezza
        try:
            testi = [p.get("text", "") for p in data["candidates"][0]["content"]["parts"]]
        except (KeyError, IndexError, TypeError):
            pass
    testo = "".join(testi)
    if not testo.strip():
        raise Errore(_("Gemini response empty or unexpected: {x}").format(x=json.dumps(data)[:400]))
    return testo


def prova_gemini(modello, chiave=None):
    """Richiesta minima (pochi token) per controllare chiave e modello. Ritorna il testo ricevuto."""
    t = chiama_gemini("Rispondi solo con la parola OK.", modello, chiave, timeout=60)
    return t.strip()[:80]


def impronta_gemini(modello, chiave=None):
    """Identifica la coppia chiave+modello già provata (la chiave non viene salvata in chiaro)."""
    k = (chiave or leggi_chiave_gemini()).strip()
    return hashlib.sha256(f"{k}|{modello}".encode()).hexdigest()[:16] if k and modello else ""


def chiama_claude(prompt, cwd, modello="haiku"):
    if not shutil.which("claude"):
        raise Errore(_("command 'claude' (Claude Code) not found"))
    # Eseguito nella cartella della sessione: non carica CLAUDE.md di altri progetti.
    try:
        r = subprocess.run(["claude", "-p", "--model", modello], input=prompt, capture_output=True,
                           encoding="utf-8", errors="replace", cwd=cwd, timeout=600, **sistema.senza_console())
    except subprocess.TimeoutExpired:
        raise Errore(_("Claude Code did not respond within 10 minutes"))
    if r.returncode != 0:
        raise Errore(_("Claude Code failed: {x}").format(x=(r.stderr or r.stdout)[:400]))
    return r.stdout


_DA_DECIDERE_RE = re.compile(r"^(da[ _-]?decidere|to[ _-]?decide|undecided)$", re.I)


def separa_da_decidere(regole):
    """L'IA a volte "sposta" le cartelle incerte in una cartella chiamata da_decidere/…: non è uno
    spostamento, è un dubbio. Ritorna (regole vere, [{"cartella", "domanda"}])."""
    vere, incerte = [], []
    for r in regole:
        a = str(r.get("a", "")) if isinstance(r, dict) else ""
        if a and _DA_DECIDERE_RE.match(parts(a.replace("\\", "/"))[0] if parts(a.replace("\\", "/")) else ""):
            incerte.append({"cartella": str(r.get("da", "")), "domanda": str(r.get("motivo", ""))[:200]})
        else:
            vere.append(r)
    return vere, incerte


def valida_regole(regole, cartelle):
    """Ritorna (regole valide, messaggi). Scarta quelle con cartelle inesistenti o malformate."""
    out, err, viste = [], [], set()
    for r in regole:
        if not isinstance(r, dict):
            continue
        try:
            da, a = str(r.get("da") or ""), norm(r.get("a"))
            if da not in cartelle:
                da = norm(da)
        except ValueError as e:
            err.append(str(e))
            continue
        if not da or not a:
            err.append(_("discarded incomplete rule: {r}").format(r=r))
        elif da not in cartelle:
            err.append(_("discarded non-existent folder: {da}").format(da=da))
        elif da in viste:
            err.append(_("duplicate rule for {da}: keeping the first one").format(da=da))
        elif da != a:
            viste.add(da)
            out.append({"da": da, "a": a, "motivo": str(r.get("motivo", ""))[:200]})
    return out, err


def errori_regole(regole, minuscole=False):
    """Incoerenze che impedirebbero un'esecuzione corretta. minuscole: il cloud non distingue Foto da foto."""
    err = []
    forma = str.lower if minuscole else str
    for r in regole:
        for q in regole:
            if r is q and forma(r["a"]) == forma(q["da"]):
                continue                    # cambiano solo le maiuscole del nome
            if dentro(forma(r["a"]), forma(q["da"])):
                err.append(_("«{da}» → «{a}»: the destination is inside «{da2}», which is being moved. Use the final path "
                             "directly.").format(da=r['da'], a=r['a'], da2=q['da']))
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


TUTTE_VIA = _("duplicate: ALL copies deleted (your choice)")       # il motivo si riconosce anche dalla finestra

REGOLE_COPIA = {
    "predefinita": _("shallowest folder, then oldest"),
    "recente": _("newest"),
    "vecchia": _("oldest"),
    "corto": _("shortest path"),
}

# Nomi da copia: «foto (1).jpg», «Copia di foto.jpg», «foto - Copia.jpg», «foto_copy2.jpg», «Nuova cartella (2)»
_NOME_COPIA = re.compile(
    r"^(?:copia di|copy of|kopie von|copie de)\s"
    r"|\s*-\s*(?:copia|copy|kopie|copie)(?:\s*\(\d+\))?$"
    r"|[\s_-](?:copia|copy)\s*\d*$"
    r"|\s*\(\d+\)$", re.I)


def nome_da_copia(p):
    """Quante parti del percorso (cartelle e nome del file, senza estensione) sembrano una copia."""
    ps = p.split("/")
    ps[-1] = ps[-1].rsplit(".", 1)[0] if "." in ps[-1].lstrip(".") else ps[-1]
    return sum(1 for x in ps if _NOME_COPIA.search(x))


def secondi_iso(t, _cache={}):
    """Data di rclone (anche con nanosecondi o «Z») -> secondi; None se non si legge."""
    if not t:
        return None
    if t not in _cache:
        m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(.*)$", t)
        try:
            fr = (m.group(2) or "")[:7]
            zona = (m.group(3) or "").replace("Z", "+00:00")
            _cache[t] = datetime.fromisoformat(m.group(1) + fr + zona).timestamp()
        except (AttributeError, ValueError):
            _cache[t] = None
    return _cache[t]


def criterio_copia(sess):
    """Funzione File -> rango (più basso = copia da tenere), con le preferenze lette una volta sola.
    Ordine: cartelle preferite, fuori dalle cartelle «da decidere», nome senza «(1)»/«Copia di»
    (se attivo), poi la regola scelta (REGOLE_COPIA), infine il percorso."""
    pref = list(sess.d["preferisci_tenere"])
    incerte = [x["cartella"] for x in sess.d["da_decidere"] if x.get("cartella")]
    opz = sess.d.get("opzioni") or {}
    regola = opz.get("regola_copia", "predefinita")
    pulito = bool(opz.get("nome_pulito", False))
    scartati = set(sess.d["omonimi_elimina"])      # già scelti per l'eliminazione: si tiene un'altra copia
    INF = float("inf")

    def criterio(f):
        p = f.p
        if regola == "recente":
            ts = secondi_iso(f.t)
            return (-ts if ts is not None else INF, p.count("/"))
        if regola == "vecchia":
            ts = secondi_iso(f.t)
            return (ts if ts is not None else INF, p.count("/"))
        if regola == "corto":
            return (len(p), p.count("/"))
        return (p.count("/"), f.t or "9999")

    def rango(f):
        p = f.p
        idx = next((i for i, x in enumerate(pref) if p == x or p.startswith(x + "/")), len(pref))
        incerto = any(p == x or p.startswith(x + "/") for x in incerte)
        return (p in scartati, idx, incerto, nome_da_copia(p) if pulito else 0, *criterio(f), p.lower())
    return rango


def tenuti_gruppo(g, sess, rango=None):
    """Copie da tenere e se la scelta è manuale. Lista vuota = l'utente ha scelto di eliminarle TUTTE.
    rango: criterio_copia(sess) già pronto, per i cicli su migliaia di gruppi."""
    scelta = sess.d["doppioni"].get(g.chiave)
    if scelta and scelta.get("nessuna"):
        return [], True
    if scelta:
        presenti = {f.p for f in g.files}
        tieni = [p for p in scelta.get("tieni", []) if p in presenti]
        if tieni:
            return tieni, True
    return [min(g.files, key=rango or criterio_copia(sess)).p], False


def calcola_piano(sess, elimina=True):
    """elimina=False: solo spostamenti. I file da eliminare restano, quindi contano anche loro nei conflitti e
    le scelte che ne eliminerebbero uno («tieni solo…») non valgono."""
    a = sess.analisi()
    files = sess.files()
    regole = [r for r in sess.d["regole"] if r["da"] in a.cartelle]   # ignora cartelle sparite
    pl = Piano()
    minuscole = sess.senza_maiuscole
    pl.errori = errori_regole(regole, minuscole)
    idx = _indice_regole(regole)

    via = {}
    rango = criterio_copia(sess)
    for g in a.gruppi:
        tieni, _x = tenuti_gruppo(g, sess, rango)
        pl.tieni_auto[g.chiave] = tieni
        for f in g.files:
            if elimina and f.p not in tieni:
                via[f.p] = ("doppione", tieni[0], f.s) if tieni else \
                    (TUTTE_VIA, None, f.s)
    if elimina and sess.d["spazzatura"]["attiva"]:
        esclusi = set(sess.d["spazzatura"]["esclusi"])
        for f in a.spazzatura:
            if f.p not in esclusi and f.p not in via:
                via[f.p] = ("spazzatura", None, f.s)
    dim = {f.p: f.s for f in files}
    scartati = set(sess.d["omonimi_elimina"]) if elimina else set()
    gruppi = {g.chiave: g for g in a.gruppi}
    for p in sorted(scartati - a.fuori):
        if p in dim and p not in via:
            g = gruppi.get(a.gruppo_di.get(p))
            if g and pl.tieni_auto[g.chiave] == [p] and not all(f.p in scartati for f in g.files):
                continue        # è la copia che hai scelto di tenere tra i doppioni: non si perdono tutte
            via[p] = (_("same name, chosen by you"), None, dim[p])

    # posizioni finali e conflitti
    def posto(fin):
        return fin.lower() if minuscole else fin

    per_posto, nome_posto = defaultdict(list), {}
    for f in files:
        if f.p not in via:
            fin = destinazione(f.p, idx)
            per_posto[posto(fin)].append(f.p)
            nome_posto[posto(fin)] = min(fin, nome_posto.get(posto(fin), fin))
    per_finale = {nome_posto[k]: v for k, v in per_posto.items()}
    # File identici che finiscono nello stesso posto non sono un conflitto: ne resta uno.
    per_p = {f.p: f for f in files}
    for fin, orig in per_finale.items():
        if len(orig) > 1:
            visti, restano = {}, []
            for p in sorted(orig, key=lambda p: rango(per_p[p])):
                k = (per_p[p].h, per_p[p].s) if elimina and per_p[p].h else ("", p)
                if k in visti:
                    via[p] = (_("identical, merged into the same folder"), visti[k], per_p[p].s)
                else:
                    visti[k] = p
                    restano.append(p)
            per_finale[fin] = restano
    pl.conflitti_tutti = {k: v for k, v in per_finale.items() if len(v) > 1}
    occupati = {posto(fin) for fin in per_finale}
    esistenti = {posto(f.p) for f in files}
    rinominati = {}
    for fin, orig in sorted(pl.conflitti_tutti.items()):
        scelta = sess.d["conflitti"].get(fin, "")
        if elimina and scelta.startswith("tieni:") and scelta[6:] in orig:
            for p in orig:
                if p != scelta[6:]:
                    via[p] = (_("conflict: kept the other version"), scelta[6:], dim[p])
        elif scelta == "rinomina":
            for p in orig[1:]:
                base, ext = (nome(p).rsplit(".", 1) + [""])[:2] if "." in nome(p) else (nome(p), "")
                n = 2
                while True:
                    nuovo_nome = f"{base} ({n})" + (f".{ext}" if ext else "")
                    nuovo = (padre(p) + "/" if padre(p) else "") + nuovo_nome
                    nuova_fin = destinazione(nuovo, idx)
                    if posto(nuovo) not in esistenti and posto(nuova_fin) not in occupati:
                        break
                    n += 1
                rinominati[p] = nuovo
                occupati.add(posto(nuova_fin))
                esistenti.add(posto(nuovo))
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

def operazioni(sess, pl, opz, congela=False):
    """Elenco ordinato di operazioni rclone. opz: doppioni, spostamenti, vuote (bool).
    congela=True solo per l'esecuzione vera: il suo elenco dei file da eliminare non viene più riscritto
    dalle prove, così un'esecuzione interrotta riprende esattamente quello che era stato confermato.
    Mai sovrascritture: --immutable ferma lo spostamento su un file diverso e conserva tutti e due (per un file
    solo rclone non lo rispetta: lì serve --ignore-existing)."""
    root = sess.remote
    ops = []
    if opz.get("doppioni", True) and pl.elimina:
        lista = sess.dir / ("da_eliminare.txt" if congela else "da_eliminare-prova.txt")
        scrivi_elenco(lista, [p for p, *_x in pl.elimina], sess.locale)
        if sess.locale:
            ops.append({"id": "elimina", "programma": "locale", "azione": "cestino",
                        "desc": _("Move {elimina} files to the PC trash ({byte_liberati})").format(elimina=len(pl.elimina), byte_liberati=human(pl.byte_liberati)),
                        "args": [str(lista)]})
        else:
            ops.append({"id": "elimina", "desc": _("Delete {elimina} files ({byte_liberati})").format(elimina=len(pl.elimina), byte_liberati=human(pl.byte_liberati)),
                        "args": ["delete", root, "--files-from-raw", str(lista)]})
    if opz.get("spostamenti", True):
        for i, (da, a) in enumerate(pl.rinomina):
            if sess.locale:
                ops.append({"id": f"rinomina-{i}", "programma": "locale", "azione": "rinomina",
                            "desc": _("Rename {da} → {a}").format(da=da, a=nome(a)), "args": [da, a]})
            else:
                ops.append({"id": f"rinomina-{i}", "desc": _("Rename {da} → {a}").format(da=da, a=nome(a)),
                            "args": ["moveto", rpath(root, da), rpath(root, a), "--ignore-existing"]})
        for i, r in enumerate(pl.spostamenti):
            if sess.locale:
                ops.append({"id": f"sposta-{i}", "programma": "locale", "azione": "sposta",
                            "desc": _("Move {da} → {a}").format(da=r['da'], a=r['a']), "args": [r["da"], r["a"]]})
            else:
                ops.append({"id": f"sposta-{i}", "desc": _("Move {da} → {a}").format(da=r['da'], a=r['a']),
                            "args": ["move", rpath(root, r["da"]), rpath(root, r["a"]), "--immutable",
                                     "--delete-empty-src-dirs"]})
    if opz.get("vuote"):
        if sess.locale:
            ops.append({"id": "vuote", "programma": "locale", "azione": "vuote",
                        "desc": _("Remove empty folders"), "args": []})
        else:
            ops.append({"id": "vuote", "desc": _("Remove empty folders"),
                        "args": ["rmdirs", root, "--leave-root"]})
    return ops


# ================================================================ operazioni su una cartella del PC
# Fatte qui, senza rclone: solo rinomine sullo stesso disco (os.rename non copia mai, quindi su
# OneDrive per Windows non fa scaricare nulla) e cestino del sistema. Mai sovrascritture.

def _dentro_radice(radice, rel):
    """Percorso assoluto di rel, rifiutato se esce dalla radice (es. «../»)."""
    p = (radice / rel).resolve() if rel else radice
    r = radice.resolve()
    if p != r and r not in p.parents:
        raise Errore(_("path outside the folder: {rel}").format(rel=rel))
    return radice / rel if rel else radice


def esegui_locale(sess, op, prova=False, scrivi=print):
    """Esegue un'operazione «locale» (vedi operazioni). prova=True descrive soltanto.
    Ritorna il numero di problemi (0 = tutto fatto). Ogni riga di resoconto va a scrivi()."""
    radice = Path(os.path.expanduser(sess.remote))
    azione, args = op["azione"], op["args"]
    problemi = 0
    if azione == "cestino":
        rel = leggi_elenco(args[0])
        percorsi, validi = [], []
        for r in rel:
            try:
                percorsi.append(_dentro_radice(radice, r))
                validi.append(r)
            except Errore as e:
                scrivi(f"ERROR : {e}")
                problemi += 1
        try:
            verifica_copie(sess, validi)
        except Errore as e:
            scrivi(f"ERROR : {e}")
            return problemi + 1
        presenti = [p for p in percorsi if os.path.lexists(p)]
        if len(presenti) < len(percorsi):
            scrivi("NOTICE: " + _("{x} files no longer existed (already deleted?)").format(x=len(percorsi) - len(presenti)))
        if prova:
            for p in presenti[:200]:
                scrivi("NOTICE: " + _("{as_posix}: would go to the trash (test)").format(as_posix=p.relative_to(radice).as_posix()))
            scrivi("INFO  : " + _("test: {presenti} files would be moved to the {sess}").format(presenti=len(presenti), sess=cestino_di(sess)))
            return problemi
        segna_avviata(sess)
        try:
            fatti, errori = sistema.nel_cestino(presenti)
        except sistema.CestinoNonDisponibile as e:
            scrivi(f"ERROR : {e}")
            return problemi + 1
        for err in errori:
            scrivi(f"ERROR : {err}")
        scrivi("INFO  : " + _("in the {sess} {fatti}/{presenti} files").format(sess=cestino_di(sess), fatti=fatti, presenti=len(presenti)))
        return problemi + len(errori)
    if azione == "rinomina":
        da, a = _dentro_radice(radice, args[0]), _dentro_radice(radice, args[1])
        if prova:
            scrivi("NOTICE: " + _("{x} → {x2} (test)").format(x=args[0], x2=args[1]))
            return 0
        if not os.path.lexists(da):
            scrivi("NOTICE: " + _("{x} no longer exists: nothing to rename").format(x=args[0]))
            return 0
        if os.path.lexists(a):
            scrivi("ERROR : " + _("{x} already exists: will not overwrite").format(x=args[1]))
            return 1
        segna_avviata(sess)
        try:
            os.rename(da, a)
        except OSError as e:
            scrivi("ERROR : " + _("{x} → {x2}: {e}").format(x=args[0], x2=args[1], e=e))
            return 1
        scrivi("INFO  : " + _("renamed {x} → {x2}").format(x=args[0], x2=args[1]))
        return 0
    if azione == "sposta":
        da, a = _dentro_radice(radice, args[0]), _dentro_radice(radice, args[1])
        if not da.exists():
            scrivi("NOTICE: " + _("{x} no longer exists: nothing to move").format(x=args[0]))
            return 0
        if not prova:
            segna_avviata(sess)
        if not os.path.lexists(a) or os.path.samefile(da, a):
            # destinazione nuova (o cambiano solo le maiuscole, su Windows): si rinomina la cartella intera
            if prova:
                scrivi("NOTICE: " + _("{x} → {x2} (test)").format(x=args[0], x2=args[1]))
                return 0
            try:
                a.parent.mkdir(parents=True, exist_ok=True)
                os.rename(da, a)
            except OSError as e:
                scrivi("ERROR : " + _("{x} → {x2}: {e} (different drives? will not copy)").format(x=args[0], x2=args[1], e=e))
                return 1
            scrivi("INFO  : " + _("moved {x} → {x2}").format(x=args[0], x2=args[1]))
            return 0
        # destinazione già esistente: si uniscono le cartelle, file per file, senza sovrascrivere
        n = 0
        for cart, _sotto, files in os.walk(da):
            for f in files:
                sorg = Path(cart) / f
                rel = sorg.relative_to(da)
                dest = a / rel
                if prova:
                    n += 1
                    continue
                if os.path.lexists(dest):
                    scrivi("ERROR : " + _("{as_posix} already exists: will not overwrite").format(as_posix=(Path(args[1]) / rel).as_posix()))
                    problemi += 1
                    continue
                try:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    os.rename(sorg, dest)
                    n += 1
                except OSError as e:
                    scrivi("ERROR : " + "{as_posix}: {e}".format(as_posix=rel.as_posix(), e=e))
                    problemi += 1
        if not prova:
            _togli_vuote(da, compresa=True)
        scrivi("INFO  : " + _("{x} merged with {x2}: {n} files").format(x=args[0], x2=args[1], n=n) + (" " + _("(test)") if prova else ""))
        return problemi
    if azione == "vuote":
        if prova:
            scrivi("NOTICE: " + _("would remove empty folders (test)"))
            return 0
        scrivi("INFO  : " + _("removed {radice} empty folders").format(radice=_togli_vuote(radice, compresa=False)))
        return 0
    raise Errore(_("unknown operation: {azione}").format(azione=azione))


def _togli_vuote(cartella, compresa):
    tolte = 0
    for cart, sotto, files in os.walk(cartella, topdown=False):
        p = Path(cart)
        if p == Path(cartella) and not compresa:
            continue
        # nella radice non si toccano i cestini né i repository git (senza le sue cartelle vuote, .git si rompe)
        if not compresa and any(x == ".git" or _SALTA.match(x) for x in p.relative_to(cartella).parts):
            continue
        try:
            if not any(p.iterdir()):
                p.rmdir()
                tolte += 1
        except OSError:
            pass
    return tolte


def regola_per(p, idx):
    ps = parts(p)
    for i in range(len(ps), 0, -1):
        r = idx.get("/".join(ps[:i]))
        if r:
            return r
    return None


def script_annulla(sess, ops, pl):
    """Script che rimette ogni file spostato esattamente dov'era (anche dalle cartelle unite).
    Le eliminazioni si recuperano dal cestino (del cloud o del PC), non da qui.
    Cartella del PC: annulla.json (usato da annulla_spostamenti / «tidy-my-cloud annulla»).
    Cloud: annulla_spostamenti.sh (Linux) o .cmd (Windows) con i comandi rclone."""
    if sess.locale:
        mossi = any(op["id"].startswith(("sposta", "rinomina")) for op in ops)
        coppie = [[fin, orig] for orig, fin in pl.finale.items() if fin != orig] if mossi else []
        p = sess.dir / "annulla.json"
        scrivi_atomico(p, json.dumps(coppie, ensure_ascii=False, indent=0))
        return p
    if sistema.WINDOWS:
        q = lambda s: '"' + s + '"'  # noqa: E731
    else:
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
    note = [_("Undo the moves made by Tidy My Cloud: every file goes back where it was."),
            _("Deleted files are recovered from the {cestino}, not from here.").format(cestino=cestino_di(sess))]
    note = [" ".join(x.split()) for x in note]          # una riga sola: finisce in un commento dello script
    righe = ["#!/bin/sh", "# " + note[0], "# " + note[1], "set -e",
             'cd "$(dirname "$0")"']
    fatti_spost = any(op["id"].startswith("sposta") for op in ops)
    if fatti_spost:
        for n, r in enumerate(reversed(pl.spostamenti)):
            elenco = per_regola.get(r["da"])
            if not elenco:
                continue
            f = cart / f"{n:04d}.txt"
            scrivi_atomico(f, "".join(x + "\n" for x in elenco))
            righe.append(f"rclone -v move --immutable {q(rpath(root, r['a']))} {q(rpath(root, r['da']))} "
                         f"--files-from-raw {q('annulla/' + f.name)}")
    if any(op["id"].startswith("rinomina") for op in ops):
        for da, a in reversed(pl.rinomina):
            righe.append(f"rclone -v moveto --ignore-existing {q(rpath(root, a))} {q(rpath(root, da))}")
    if sistema.WINDOWS:
        righe = ["@echo off", "rem " + note[0], "rem " + note[1], 'cd /d "%~dp0"'] + \
                [r + " || exit /b 1" for r in righe if r.startswith("rclone")]
        p = sess.dir / "annulla_spostamenti.cmd"
        scrivi_atomico(p, "\r\n".join(righe) + "\r\n")
        return p
    p = sess.dir / "annulla_spostamenti.sh"
    scrivi_atomico(p, "\n".join(righe) + "\n")
    os.chmod(p, 0o755)
    return p


def annulla_spostamenti(sess, scrivi=print):
    """Cartella del PC: rimette ogni file spostato dov'era (da annulla.json). Mai sovrascritture.
    Ritorna (rimessi, problemi)."""
    f = sess.dir / "annulla.json"
    if not f.exists():
        raise Errore(_("nothing to undo (no moves performed in this session)"))
    radice = Path(os.path.expanduser(sess.remote))
    rimessi = problemi = 0
    lasciate = set()            # cartelle da cui è uscito qualcosa: si tolgono se restano vuote, le altre no
    for fin, orig in json.loads(f.read_text(encoding="utf-8")):
        a, o = _dentro_radice(radice, fin), _dentro_radice(radice, orig)
        if not os.path.lexists(a):
            continue
        if os.path.lexists(o):
            scrivi("ERROR : " + _("{orig} already exists: leaving {fin} where it is").format(orig=orig, fin=fin))
            problemi += 1
            continue
        try:
            o.parent.mkdir(parents=True, exist_ok=True)
            os.rename(a, o)
            rimessi += 1
            lasciate.update(x for x in a.parents if radice in x.parents)
        except OSError as e:
            scrivi("ERROR : " + "{fin}: {e}".format(fin=fin, e=e))
            problemi += 1
    for cartella in sorted(lasciate, key=lambda x: -len(x.parts)):
        try:
            cartella.rmdir()    # solo se è vuota
        except OSError:
            pass
    ex = sess.d.get("esecuzione")
    if ex and not ex.get("finita"):
        abbandona_esecuzione(sess)      # riprenderla salterebbe gli spostamenti appena annullati
    return rimessi, problemi


def nome_script_annulla(sess):
    if sess.locale:
        return _("«tidy-my-cloud annulla» (or the button Undo moves)")
    return str(sess.dir / ("annulla_spostamenti.cmd" if sistema.WINDOWS else "annulla_spostamenti.sh"))


def comando_rclone(op, prova, log=None):
    if op.get("programma") == "locale":
        raise Errore("operazione su cartella del PC: si esegue con esegui_locale")
    cmd = ["rclone", "-v", "--stats-one-line", "--stats", "15s"]
    if prova:
        cmd.append("--dry-run")
    if log:
        cmd += ["--log-file", str(log)]
    return cmd + op["args"]


def esito_rclone(op, codice):
    """Codice di uscita di un'operazione rclone. Uno spostamento la cui partenza non c'è più è già stato fatto
    (interruzione subito dopo lo spostamento): non è un errore, altrimenti non si potrebbe più riprendere."""
    return 0 if codice == CARTELLA_NON_TROVATA and op["id"].startswith(("sposta", "rinomina")) else codice


def piano_eseguibile(sess, opz):
    """Il piano per queste opzioni, o Errore con il motivo per cui non si può eseguire."""
    pl = sess.piano(opz)
    if pl.eseguibile:
        return pl
    if not opz.get("doppioni", True) and not pl.errori and sess.piano().eseguibile:
        raise Errore(_("moving without deleting, {conflitti} names would be occupied by more than one file (e.g. "
                       "«{conflitti2}»): enable deletion as well, or rename those files").format(conflitti=len(pl.conflitti), conflitti2=min(pl.conflitti)))
    raise Errore(_("the plan has conflicts or errors to resolve"))


def segna_avviata(sess):
    """Da chiamare appena prima di modificare davvero dei file: da qui l'inventario non è più sicuro."""
    ex = sess.d.get("esecuzione")
    if ex and not ex.get("finita") and not ex.get("avviata"):
        ex["avviata"] = True
        sess.salva()


def inizia_esecuzione(sess, opz):
    """Congela il piano in sessione (o riprende quello interrotto). Ritorna l'esecuzione."""
    ex = sess.d.get("esecuzione")
    if ex and not ex.get("finita"):
        return ex
    if ex and ex.get("finita"):
        raise Errore(_("this session has already been executed: rescan before creating a new plan"))
    pl = piano_eseguibile(sess, opz)
    ops = operazioni(sess, pl, opz, congela=True)
    ex = {"ops": ops, "fatti": [], "iniziata": adesso(), "finita": None, "opzioni": opz}
    sess.d["esecuzione"] = ex
    script_annulla(sess, ops, pl)
    sess.salva()
    return ex


def abbandona_esecuzione(sess):
    """Dimentica un'esecuzione interrotta (per ripianificare). Se qualcosa era già stato fatto,
    l'inventario non è più affidabile: serve una nuova scansione."""
    ex = sess.d.get("esecuzione")
    if ex and (ex.get("fatti") or ex.get("avviata")) and not ex.get("opzioni", {}).get("prova"):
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
    w.writerow(["elimina", "motivo", _("copy kept"), "byte"])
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
        _("{x}{p}/  ({n} files, {b})\n").format(x='    ' * (len(parts(p)) - 1), p=nome(p), n=n, b=human(b))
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


def _stato_file(sess, attesi):
    """Confronta i File attesi con quello che c'è ora. Ritorna ({percorso: True se è uguale all'ultima scansione,
    False se è cambiato}, errore di rclone); un file che non risulta manca dal dizionario.
    PC: dimensione e data. Cloud: dimensione e, se c'è, hash."""
    if sess.locale:
        radice, stato = Path(os.path.expanduser(sess.remote)), {}
        for f in attesi:
            try:
                st = os.stat(_dentro_radice(radice, f.p))
                stato[f.p] = st.st_size == f.s and abs(st.st_mtime - datetime.fromisoformat(f.t).timestamp()) < 2
            except (OSError, ValueError, Errore):
                pass
        return stato, ""
    cmd = comando_scansione(sess.remote)
    if len(attesi) <= 2000:                      # pochi: si chiedono solo quelli, senza elencare tutto il cloud
        elenco = sess.dir / "da_controllare.txt"
        scrivi_elenco(elenco, [f.p for f in attesi], False)
        cmd += ["--files-from-raw", str(elenco)]
    try:
        r = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=3600, check=False,
                           **sistema.senza_console())
    except (OSError, subprocess.SubprocessError) as e:
        raise Errore(_("nothing was deleted: file check failed ({e})").format(e=e))
    trovati = {}
    for riga_ in r.stdout.splitlines():          # una voce per riga, anche se rclone si interrompe a metà
        try:
            v = json.loads(riga_.strip().rstrip(","))
        except json.JSONDecodeError:
            continue
        if isinstance(v, dict) and "Path" in v:
            trovati[v["Path"]] = v
    stato = {}
    for f in attesi:
        v = trovati.get(f.p)
        if v is None:
            continue
        tipo, _x, valore = (f.h or "").partition(":")
        nuovo = (v.get("Hashes") or {}).get(tipo)
        stato[f.p] = v.get("Size") == f.s and (not nuovo or nuovo == valore)
    return stato, (r.stderr.strip().splitlines() or [""])[-1] if r.returncode else ""


def verifica_copie(sess, percorsi):
    """Prima di eliminare: dall'ultima scansione i file potrebbero essere stati cancellati, spostati o modificati.
    - di ogni doppione c'è ancora una copia che resta? (i gruppi di cui si eliminano TUTTE le copie, scelta
      dell'utente già confermata, non si controllano)
    - i file da eliminare sono ancora quelli visti dalla scansione? Uno modificato dopo non è più un doppione.
    Se qualcosa non torna solleva Errore: non si elimina nulla."""
    a, via = sess.analisi(), set(percorsi)
    restano = {}
    for g in a.gruppi:
        if any(f.p in via for f in g.files):
            copie = [f for f in g.files if f.p not in via]
            if copie:
                restano[g.chiave] = copie
    da_eliminare = [f for f in sess.files() if f.p in via]
    if not da_eliminare:
        return
    stato, guasto = _stato_file(sess, da_eliminare + [f for copie in restano.values() for f in copie])
    perse = [copie[0].p for copie in restano.values() if not any(stato.get(f.p) for f in copie)]
    cambiati = [f.p for f in da_eliminare if stato.get(f.p) is False]
    if not perse and not cambiati:
        return

    def elenco(lst):
        return "\n".join("  " + p for p in lst[:10]) + (_("\n  … and {x} more").format(x=len(lst) - 10) if len(lst) > 10 else "")
    testo = ""
    if perse:
        testo += _("\n{perse} copies to keep no longer exist, or have changed since the scan:\n{perse2}").format(perse=len(perse), perse2=elenco(perse))
    if cambiati:
        testo += _("\n{cambiati} files to delete have been modified since the scan:\n{cambiati2}").format(cambiati=len(cambiati), cambiati2=elenco(cambiati))
    raise Errore(_("nothing was deleted.") + testo + (_("\n(rclone: {guasto})").format(guasto=guasto) if guasto else "")
                 + _("\nRescan (if there is an interrupted execution, abandon it first)."))


def elimina_subito(sess, percorsi):
    """Elimina ora dal cloud (rclone delete: su OneDrive finiscono nel cestino) e aggiorna l'inventario.
    Ritorna l'output di rclone; solleva Errore se rclone fallisce (l'inventario resta com'era)."""
    percorsi = sorted({p for p in percorsi if p})
    if not percorsi:
        raise Errore(_("no files selected"))
    ex = sess.d.get("esecuzione")
    if ex and not ex.get("finita"):          # prima di toccare i file: dopo, l'inventario non si potrebbe aggiornare
        raise Errore(_("there is an interrupted execution: resume or abandon it before deleting other files"))
    elenco = sess.dir / "elimina_ora.txt"
    scrivi_elenco(elenco, percorsi, sess.locale)
    if sess.locale:
        righe = []
        problemi = esegui_locale(sess, {"azione": "cestino", "args": [str(elenco)]}, scrivi=righe.append)
        uscita = "\n".join(righe)
        if problemi:
            sess.registra_eliminazione(percorsi, _("PROBLEMS ({problemi})").format(problemi=problemi))
            raise Errore(_("not all files went to the trash:\n{x}\n\nRescan the folder to update the inventory.").format(x=uscita[-1500:]))
        sess.registra_eliminazione(percorsi, _("in the trash"))
        sess.togli_dall_inventario(percorsi)
        return uscita
    verifica_copie(sess, percorsi)
    r = subprocess.run(comando_elimina(sess, elenco), capture_output=True, encoding="utf-8", errors="replace", timeout=3600,
                       **sistema.senza_console())
    uscita = (r.stdout + r.stderr).strip()
    if r.returncode != 0:
        sess.registra_eliminazione(percorsi, _("FAILED (code {returncode})").format(returncode=r.returncode))
        raise Errore(_("rclone failed to delete (code {returncode}):\n{x}\n\nIf some files were deleted anyway, rescan the "
                       "folder.").format(returncode=r.returncode, x=uscita[-1500:]))
    sess.registra_eliminazione(percorsi, "eliminati")
    sess.togli_dall_inventario(percorsi)
    return uscita


# ================================================================ percorsi sul PC (apri nel file manager)

def _decodifica_mounts(campo):
    """In /proc/mounts spazi, tab, a capo e \\ sono scritti in ottale (\\040…)."""
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), campo)


def mount_rclone(file_mounts="/proc/mounts"):
    """[(sorgente rclone, cartella sul PC)] dei mount di rclone attivi (es. quelli di Cloud-sync)."""
    out = []
    try:
        with open(file_mounts, encoding="utf-8", errors="replace") as f:
            for riga_ in f:
                campi = riga_.split()
                if len(campi) >= 3 and campi[2] == "fuse.rclone":
                    out.append((_decodifica_mounts(campi[0]), _decodifica_mounts(campi[1])))
    except OSError:
        pass
    return out


def _dividi_remote(r):
    nome_r, _x, resto = r.partition(":")
    return nome_r, "/".join(parts(resto))


def percorso_sul_pc(sess, rel, mounts=None):
    """Dove sta sul PC un file o una cartella dell'inventario. Ritorna (Path, "") oppure (None, motivo).
    Cartella del PC: direttamente. Cloud: attraverso un mount di rclone (Cloud-sync) che lo contiene."""
    rel = "/".join(parts(rel))
    if sess.locale:
        p = Path(os.path.expanduser(sess.remote)) / rel if rel else Path(os.path.expanduser(sess.remote))
        return (p, "") if p.exists() else (None, _("{p} no longer exists (rescan that folder)").format(p=p))
    nome_r, base = _dividi_remote(sess.remote)
    completo = "/".join(x for x in (base, rel) if x)
    if sistema.WINDOWS and sess.tipo == "onedrive" and sistema.cartelle_onedrive():
        # OneDrive su Windows: lo stesso percorso nella cartella del client ufficiale
        p = sistema.cartelle_onedrive()[0] / completo
        return (p, "") if p.exists() or p.parent.exists() else (None, _("{p} is not in the PC OneDrive folder").format(p=p))
    for sorgente, cartella in (mount_rclone() if mounts is None else mounts):
        m_nome, m_base = _dividi_remote(sorgente)
        if m_nome != nome_r or not (not m_base or completo == m_base or completo.startswith(m_base + "/")):
            continue
        resto = completo[len(m_base):].lstrip("/") if m_base else completo
        p = Path(cartella) / resto if resto else Path(cartella)
        return p, ""
    montati = [s for s, _x in (mount_rclone() if mounts is None else mounts) if _dividi_remote(s)[0] == nome_r]
    if montati:
        return None, (_("«{nome_r}:» is only partially mounted ({montati}): this path is outside the mounted folder (in "
                        "Cloud-sync: account root).").format(nome_r=nome_r, montati=', '.join(montati)))
    return None, _("«{nome_r}:» is not mounted on the PC: mount it with Cloud-sync to open it in the file manager.").format(nome_r=nome_r)


# ================================================================ aggiornamenti (da GitHub)

SORGENTE = Path(__file__).resolve().parents[1]     # la copia che sta girando (~/.local/src/tidy-my-cloud)


def _git(*args, timeout=60):
    return subprocess.run(["git", "-C", str(SORGENTE), *args], capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
                          **sistema.senza_console())


REPO_GITHUB = "Eraser-025/tidy-my-cloud"
# Chi non vede il repository di Marco (amici, installati da Eraser Launcher) si aggiorna dalle release della
# copia «solo app» nell'organizzazione: stessa versione, senza la storia git (come Soul Spark e Transcriber).
REPO_ORG = (os.environ.get("ERASER_ORG") or "eraser-launcher") + "/tidy-my-cloud"
STATO_INSTALLATO = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "tidy-my-cloud-installed-commit"
_FONTE = {"da": None}          # da dove ha trovato la versione nuova l'ultimo controllo: "git" o "org"


def _gh():
    """gh nel PATH; su Windows anche quello di Eraser Launcher (che lo porta con sé)."""
    g = shutil.which("gh")
    if not g and sistema.WINDOWS:
        p = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Programs/Eraser Launcher/bin/gh.exe"
        g = str(p) if p.is_file() else None
    return g


def _versione_tupla(v):
    return tuple(int(x) if x.isdigit() else 0 for x in re.sub(r"[^0-9.]", "", v).split(".") if x != "")


def _ultima_release():
    """{"versione", "note", "file": {nome: url}} dall'API pubblica di GitHub; con il repository privato
    (404) da «gh», se è installato e collegato."""
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO_GITHUB}/releases/latest",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "tidy-my-cloud"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.load(r)
        return {"versione": d["tag_name"].lstrip("v"), "note": d.get("body") or "",
                "file": {a["name"]: a["browser_download_url"] for a in d.get("assets", [])}, "gh": False,
                "repo": REPO_GITHUB}
    except urllib.error.HTTPError as e:
        if e.code not in (403, 404):
            raise Errore(_("GitHub responded with error {code}").format(code=e.code))
    except (urllib.error.URLError, OSError) as e:
        raise Errore(_("GitHub unreachable: {e}").format(e=e))
    gh = _gh()
    if not gh:
        raise Errore(_("the repository is private: install Eraser Launcher (or GitHub CLI) and connect your account"))
    errori = []
    for repo in (REPO_GITHUB, REPO_ORG):         # prima quello di Marco, poi la copia nell'organizzazione
        r = subprocess.run([gh, "release", "view", "--repo", repo, "--json", "tagName,body,assets"],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=60, **sistema.senza_console())
        if r.returncode == 0:
            d = json.loads(r.stdout)
            return {"versione": d["tagName"].lstrip("v"), "note": d.get("body") or "",
                    "file": {a["name"]: "" for a in d.get("assets", [])}, "gh": True, "repo": repo}
        errori.append(f"{repo}: {r.stderr.strip()[-200:]}")
    raise Errore(_("gh cannot read releases (organization invitation required):\n") + "\n".join(errori))


NOME_SETUP = "TidyMyCloud-Setup-{v}.exe"


def _controlla_release():
    rel = _ultima_release()
    nuova = _versione_tupla(rel["versione"]) > _versione_tupla(VERSIONE)
    righe = [x.strip("-* ").strip() for x in rel["note"].splitlines() if x.strip().startswith(("-", "*"))]
    return {"installata": VERSIONE, "ultima": rel["versione"], "disponibile": nuova,
            "novita": [f"· {x}" for x in righe][:30],
            "aggiornabile": NOME_SETUP.format(v=rel["versione"]) in rel["file"]}


def scarica_installatore():
    """Windows: scarica l'installatore dell'ultima versione e lo controlla con SHA256SUMS. Ritorna il percorso."""
    rel = _ultima_release()
    nome_f = NOME_SETUP.format(v=rel["versione"])
    if nome_f not in rel["file"]:
        raise Errore(_("{nome_f} is missing from release {versione}").format(versione=rel['versione'], nome_f=nome_f))
    dest = DATI / "aggiornamento"
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    if rel["gh"]:
        r = subprocess.run([_gh(), "release", "download", f"v{rel['versione']}", "--repo", rel["repo"],
                            "--pattern", nome_f, "--pattern", "SHA256SUMS", "--dir", str(dest)],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=900, **sistema.senza_console())
        if r.returncode != 0:
            raise Errore(_("Download failed: {x}").format(x=r.stderr.strip()[-300:]))
    else:
        for n in (nome_f, "SHA256SUMS"):
            if n not in rel["file"]:
                raise Errore(_("{n} is missing from release").format(n=n))
            with urllib.request.urlopen(rel["file"][n], timeout=60) as r, open(dest / n, "wb") as f:
                shutil.copyfileobj(r, f)
    atteso = next((x.split()[0] for x in (dest / "SHA256SUMS").read_text().splitlines()
                   if len(x.split()) == 2 and x.split()[1].lstrip("*") == nome_f), None)
    h = hashlib.sha256((dest / nome_f).read_bytes()).hexdigest()
    if atteso is None or h != atteso.lower():
        raise Errore(_("Installer fingerprint does not match: update canceled"))
    return dest / nome_f


def controlla_aggiornamenti():
    """Scarica solo le informazioni dei commit nuovi (git fetch, nessuna modifica ai file) e dice se c'è
    una versione più recente: {"installata", "ultima", "disponibile", "novita": [righe], "aggiornabile"}.
    Il repository è privato: git usa il login di gh, come tidy-my-cloud-update. Nessuna IA coinvolta.
    Versione per Windows (eseguibile): confronta con l'ultima Release di GitHub."""
    if sistema.CONGELATO:
        return _controlla_release()
    if not (SORGENTE / ".git").exists() or not shutil.which("git"):
        return _controlla_org()          # copia installata da Eraser Launcher (senza .git)
    try:
        info = _controlla_git()
    except Errore as e:
        try:
            return _controlla_org()      # il repository di Marco non risponde (niente accesso)
        except Errore:
            raise e from None
    return info


def _controlla_org():
    """Ultima release di REPO_ORG letta con gh (collegato a GitHub da Eraser Launcher)."""
    gh = _gh()
    if not gh:
        raise Errore(_("Updates require connected GitHub CLI (gh): gh auth login"))
    try:
        r = subprocess.run([gh, "release", "view", "--repo", REPO_ORG, "--json", "tagName,body"],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=60, **sistema.senza_console())
    except subprocess.TimeoutExpired:
        raise Errore(_("GitHub did not respond in time")) from None
    if r.returncode != 0:
        raise Errore(_("Cannot read releases from {REPO_ORG} (organization invitation and «gh auth login» required):\n{x}").format(REPO_ORG=REPO_ORG, x=r.stderr.strip()[-400:]))
    dati = json.loads(r.stdout)
    tag = dati.get("tagName", "")
    ultima = tag.lstrip("v") or "?"
    try:
        segno = STATO_INSTALLATO.read_text().strip()
    except OSError:
        segno = ""
    if segno.startswith("release:"):
        disponibile = segno != f"release:{tag}"
    else:
        disponibile = _versione_tupla(ultima) > _versione_tupla(VERSIONE)
    righe = [x.strip("-* ").strip() for x in (dati.get("body") or "").splitlines() if x.strip()]
    _FONTE["da"] = "org"
    return {"installata": VERSIONE, "ultima": ultima, "disponibile": disponibile, "novita": righe[:30],
            "aggiornabile": (SORGENTE / "tidy-my-cloud-update").exists(), "da": "org"}


def _controlla_git():
    try:
        r = _git("fetch", "--quiet", "origin", "main")
        if r.returncode != 0:
            raise Errore(_("GitHub unreachable or access denied («gh auth login» required):\n")
                         + r.stderr.strip()[-400:])
        locale_ = _git("rev-parse", "HEAD").stdout.strip()
        remoto = _git("rev-parse", "origin/main").stdout.strip()
        ultima = _git("show", "origin/main:VERSION").stdout.strip() or "?"
        novita = _git("log", "--oneline", "--no-decorate", f"{locale_}..{remoto}").stdout.splitlines()
    except subprocess.TimeoutExpired:
        raise Errore(_("GitHub did not respond in time"))
    _FONTE["da"] = "git"
    return {"installata": VERSIONE, "ultima": ultima, "disponibile": bool(novita), "novita": novita[:30],
            "aggiornabile": (SORGENTE / "tidy-my-cloud-update").exists(), "da": "git"}


def installa_aggiornamento(da=None):
    """Lancia tidy-my-cloud-update della copia installata (git pull + install.sh, senza sudo).
    Sessioni e chiave Gemini non vengono toccate. Ritorna l'output; solleva Errore se fallisce."""
    if sistema.CONGELATO:
        raise Errore(_("Windows version: it is updated with the installer"))
    if sistema.WINDOWS:
        # copia dei sorgenti su Windows: niente sh, basta portare avanti il clone
        r = _git("pull", "--ff-only", timeout=300)
        if r.returncode != 0:
            raise Errore(_("git pull failed:\n{x}").format(x=r.stderr.strip()[-800:]))
        return r.stdout
    script = SORGENTE / "tidy-my-cloud-update"
    if not script.exists():
        raise Errore(_("tidy-my-cloud-update is missing from the installed copy"))
    env = dict(os.environ, TMC_SRC=str(SORGENTE))
    if (da or _FONTE["da"]) == "org":     # con git lo script sceglie da sé (e ripiega sull'organizzazione)
        env["ERASER_FONTE"] = "org"
    try:
        r = subprocess.run(["sh", str(script)], capture_output=True, encoding="utf-8", errors="replace", timeout=600, env=env)
    except subprocess.TimeoutExpired:
        raise Errore(_("The update did not finish within 10 minutes"))
    uscita = re.sub(r"\x1b\[[0-9;]*m", "", (r.stdout + r.stderr)).strip()
    if r.returncode != 0:
        raise Errore(_("Update failed (code {returncode}):\n{x}").format(returncode=r.returncode, x=uscita[-1200:]))
    return uscita


# ================================================================ impostazioni dell'app (finestra)

IMPOSTAZIONI = CONF / "impostazioni.json"
ICONE_DIR = Path(__file__).resolve().parent / "icone"
ICONA_PREDEFINITA = "3-glitch"
NOME_APP = "tidy-my-cloud"
AUTOSTART = _XDG_CONF / "autostart" / f"{NOME_APP}.desktop"
ICONA_MENU = _XDG_DATA / "icons/hicolor/scalable/apps" / f"{NOME_APP}.svg"


NOMI_ICONE = {"pieno": _("full"), "contorno": _("outline"), "glitch": "glitch", "ordinato": _("tidy"), "spunta": _("check mark"), "pixel": "pixel",
              "poligonale": _("polygonal"), "circuito": _("circuit"), "scintille": _("sparkles"), "frecce": _("arrows")}


def icone_disponibili():
    """Varianti dell'icona: [(nome file senza .svg, etichetta)], in ordine."""
    out = []
    for f in ICONE_DIR.glob("*.svg"):
        n, _x, etichetta = f.stem.partition("-")
        out.append((int(n) if n.isdigit() else 99, f.stem, NOMI_ICONE.get(etichetta, etichetta.replace("-", " ")).capitalize()))
    return [(s, e) for _x, s, e in sorted(out)]


def impostazioni():
    d = {"icona": ICONA_PREDEFINITA, "chiudi_in_tray": True, "cerca_aggiornamenti": True, "barra_sistema": False}
    try:
        d.update(json.loads(IMPOSTAZIONI.read_text(encoding="utf-8")))
    except (OSError, ValueError):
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
    """Aggiorna l'icona della voce di menu (stessa variante scelta nell'app). Su Windows la voce del
    menu Start la crea l'installatore, con la sua icona."""
    if sistema.WINDOWS:
        return
    try:
        ICONA_MENU.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file_icona(nome), ICONA_MENU)
    except OSError:
        pass


def voci_opzioni():
    """Le impostazioni semplici che Eraser Launcher può mostrare e cambiare (comando «opzioni»)."""
    def voce(chiave, etichetta):
        # si rilegge ogni volta: nello stesso file ci sono anche icona ed esclusioni
        return opzioni.Voce(chiave, etichetta, lambda: impostazioni()[chiave],
                            lambda si: salva_impostazioni({**impostazioni(), chiave: si}))
    return [opzioni.Voce("lingua", _("Language"), lingua.scelta, lambda v: lingua.salva(lingua=v), lingua.possibili()),
            opzioni.Voce("avvio", _("Start at system login (hidden in tray)"),
                         avvio_automatico_attivo, imposta_avvio_automatico),
            voce("chiudi_in_tray", _("✕ hides it in the tray instead of closing it")),
            voce("cerca_aggiornamenti", _("Check for updates on startup")),
            voce("barra_sistema", _("System window title bar (from next start)"))]


def avvio_automatico_attivo():
    if sistema.WINDOWS:
        return sistema.avvio_windows_attivo()
    return AUTOSTART.exists()


def imposta_avvio_automatico(attivo):
    """Avvio all'accesso: parte nascosta nella tray. Percorso con $HOME: vale su ogni PC (restore)."""
    if sistema.WINDOWS:
        return sistema.imposta_avvio_windows(attivo)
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
