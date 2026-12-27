"""Caveau: cartelle cifrate con gocryptfs (AES-256-GCM, nomi dei file cifrati).

Stesso file in Transcriber, Tidy My Cloud e Audio-Guida-Generator: si copia così com'è, le differenze
stanno nei programmi. Solo libreria standard.
- Linux: gocryptfs + FUSE (la chiave di sicurezza FIDO2 con libfido2).
- Windows: cppcryptfs (stesso formato di gocryptfs: un caveau si apre su tutti e due) + il driver Dokany.
  Solo password: cppcryptfs non conosce le chiavi FIDO2. cppcryptfs.exe resta in esecuzione (icona
  nell'area di notifica) e si comanda con cppcryptfsctl.exe; per aprire, la password passa nella riga di
  comando di cppcryptfsctl (per un attimo, visibile ai programmi dello stesso utente). Le password date
  da stdin cppcryptfsctl le legge nella codepage ANSI di Windows (cp1252 in italiano).

- Sblocco con password, oppure con una chiave di sicurezza FIDO2 (YubiKey, Token2…: tocco + PIN).
- Alla creazione gocryptfs dà la chiave principale: è la chiave di recupero (apre senza password né chiave).
- Aperto = montato in una cartella in memoria ($XDG_RUNTIME_DIR), visibile solo all'utente (Windows:
  nella cartella temporanea dell'utente).

Due livelli:
- funzioni sul singolo caveau (crea, monta, smonta, cambia_password, rifai…);
- `Custode`: «elementi» (sessioni, progetti…) che stanno ognuno in una cartella base/<nome> e si possono
  proteggere, aprire, nascondere dall'elenco, rinominare, rimettere in chiaro.

Gli errori sono di classe `Errore` (e `Interrotto`): un programma con le sue classi chiama `configura()`.
"""

import base64
import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

GOCRYPTFS = "gocryptfs"
MARCATORE = "caveau.json"
WINDOWS = os.name == "nt"
SENZA_FINESTRA = 0x08000000          # CREATE_NO_WINDOW: niente console che lampeggia (e niente console = stdin ANSI)


class Errore(Exception):
    """Errore da mostrare all'utente così com'è."""


class Interrotto(Errore):
    """Operazione fermata dall'utente: niente è cambiato."""


class Bloccato(Errore):
    """L'elemento è protetto e va sbloccato (password o chiave) prima di aprirlo."""

    def __init__(self, nome, cosa="l'elemento"):
        super().__init__(f"per aprire {cosa} «{nome}» serve la password o la chiave di sicurezza")
        self.nome = nome


def configura(errore=None, interrotto=None):
    """Fa sollevare al modulo le classi d'errore del programma (che così le riconosce e le mostra)."""
    global Errore, Interrotto, Bloccato
    if errore:
        Errore = errore
    if interrotto:
        Interrotto = interrotto
    base = Errore

    class _Bloccato(base):
        __doc__ = "L'elemento è protetto e va sbloccato (password o chiave) prima di aprirlo."

        def __init__(self, nome, cosa="l'elemento"):
            super().__init__(f"per aprire {cosa} «{nome}» serve la password o la chiave di sicurezza")
            self.nome = nome
    _Bloccato.__name__ = _Bloccato.__qualname__ = "Bloccato"
    Bloccato = _Bloccato
    return Bloccato


def adesso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def human(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def dentro(path, prefix):
    path, prefix = str(path), str(prefix).rstrip("/\\")
    return path == prefix or path.startswith(prefix + "/") or (WINDOWS and path.startswith(prefix + "\\"))


def cancella(c):
    """Come shutil.rmtree(ignore_errors=True), ma toglie anche i file in sola lettura (gocryptfs.conf su Windows)."""
    def _scrivibile(fn, x, _e):
        with contextlib.suppress(OSError):
            os.chmod(x, stat.S_IWRITE)
            fn(x)
    if not os.path.lexists(c):
        return
    try:
        shutil.rmtree(c, onexc=_scrivibile)
    except TypeError:                           # Python < 3.12
        shutil.rmtree(c, onerror=_scrivibile)
    except OSError:
        pass


def scrivi_atomico(path, testo):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(testo)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def leggi_json(path, predefinito=None):
    for p in (Path(path), Path(str(path) + ".bak")):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return predefinito


# ================================================================ strumenti

def cartella_aperti(app):
    """Dove si aprono i caveau del programma: in memoria ($XDG_RUNTIME_DIR), solo per l'utente."""
    if os.environ.get("CAVEAU_APERTI"):
        return Path(os.environ["CAVEAU_APERTI"]) / app
    run = os.environ.get("XDG_RUNTIME_DIR")
    utente = os.getuid() if hasattr(os, "getuid") else 0
    base = Path(run) if run and os.path.isdir(run) else Path(tempfile.gettempdir()) / f"caveau-{utente}"
    return base / f"{app}-aperti"


# ---------------------------------------------------------------- Windows: cppcryptfs + Dokany

def cartella_cppcryptfs():
    """La cartella con cppcryptfs.exe e cppcryptfsctl.exe (accanto al programma, nel PATH o installato), o None."""
    cand = [os.environ.get("CAVEAU_CPPCRYPTFS")]
    if getattr(sys, "frozen", False):
        cand.append(Path(sys.executable).parent / "cppcryptfs")
    cand.append(Path(__file__).resolve().parent.parent / "cppcryptfs")
    w = shutil.which("cppcryptfsctl")
    cand.append(Path(w).parent if w else None)
    for v, sotto in (("ProgramFiles", "cppcryptfs"), ("LOCALAPPDATA", "Programs/cppcryptfs")):
        if os.environ.get(v):
            cand.append(Path(os.environ[v]) / sotto)
    for c in cand:
        if c and (Path(c) / "cppcryptfsctl.exe").is_file() and (Path(c) / "cppcryptfs.exe").is_file():
            return Path(c)
    return None


def dokan_installato():
    return (Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "dokan2.dll").exists()


def installatore_dokan():
    """L'installatore di Dokany (Dokan_x64.msi) distribuito con il programma, o None."""
    c = cartella_cppcryptfs()
    f = c / "Dokan_x64.msi" if c else None
    return f if f and f.is_file() else None


def installa_dokan():
    """Installa Dokany (chiede il permesso di amministratore). Errore se non riesce."""
    msi = installatore_dokan()
    if not msi:
        raise Errore("installatore di Dokany non trovato: scaricalo da github.com/dokan-dev/dokany/releases")
    comando = ("$p = Start-Process msiexec -Verb RunAs -Wait -PassThru -ArgumentList "
               f"'/i','\"{msi}\"','/passive','/norestart'; exit $p.ExitCode")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", comando],
                       capture_output=True, text=True, creationflags=SENZA_FINESTRA)
    if r.returncode not in (0, 3010) or not dokan_installato():
        raise Errore("Dokany non installato" + (" (permesso negato?)" if r.returncode == 1 else f" (codice {r.returncode})"))


def _codifica_ansi():
    import ctypes
    return f"cp{ctypes.windll.kernel32.GetACP()}"


def _ctl(args, risposte=None, timeout=120):
    """cppcryptfsctl con gli argomenti; risposte: righe da dare su stdin. Ritorna (codice, testo).
    Codici: 0 fatto, 1 errore, 2 cppcryptfs non è in esecuzione."""
    c = cartella_cppcryptfs()
    if not c:
        raise Errore("manca cppcryptfs")
    dati = None
    if risposte is not None:
        dati = "".join(r + "\n" for r in risposte).encode(_codifica_ansi())
    r = subprocess.run([str(c / "cppcryptfsctl.exe")] + [str(a) for a in args], input=dati, capture_output=True,
                       timeout=timeout, creationflags=SENZA_FINESTRA)
    testo = ""
    for b in (r.stdout, r.stderr):
        testo += b.decode("utf-16-le", "replace") if b[1:2] == b"\x00" else b.decode("utf-8", "replace")
    return r.returncode, testo.replace("\r", "").replace("\ufeff", "")


def _residente():
    """Avvia cppcryptfs.exe (nell'area di notifica) se non è già in esecuzione: i comandi vanno a lui."""
    if _ctl(["-l"])[0] != 2:
        return
    os.startfile(str(cartella_cppcryptfs() / "cppcryptfs.exe"), "open", "--tray")   # staccato dal programma
    for _ in range(60):
        time.sleep(0.25)
        if _ctl(["-l"])[0] != 2:
            return
    raise Errore("cppcryptfs non si è avviato")


def _errore_ctl(testo, cosa):
    righe = [r.strip() for r in testo.splitlines() if r.strip() and not r.lower().startswith("reading password")]
    if any("password incorrect" in r.lower() for r in righe):
        return Errore("password sbagliata")
    ultima = righe[-1].removeprefix("cppcryptfs: ") if righe else "nessun messaggio"
    return Errore(f"{cosa} non riuscito (cppcryptfs): {ultima}")


def _chiave_da_testo(testo):
    gruppi = re.findall(r"\b[0-9a-f]{8}\b", testo.split("master key", 1)[-1])
    return "-".join(gruppi[:8]) if len(gruppi) >= 8 else ""


def _conf_scrivibile(conf):
    with contextlib.suppress(OSError):
        os.chmod(conf, stat.S_IWRITE)


def _metti_da_parte_bak(cif):
    """cppcryptfsctl --recover non parte se c'è già gocryptfs.conf.bak (resto di un recupero interrotto)."""
    bak = Path(cif) / "gocryptfs.conf.bak"
    if bak.exists():
        bak.rename(bak.with_name(f"gocryptfs.conf.bak-{int(time.time())}"))


def _ripristina_conf(cif, originale):
    conf, bak = Path(cif) / "gocryptfs.conf", Path(cif) / "gocryptfs.conf.bak"
    _conf_scrivibile(conf)
    conf.write_bytes(originale)
    os.chmod(conf, stat.S_IREAD)
    if bak.exists():
        _conf_scrivibile(bak)
        bak.unlink()


def _decifra(mp, cif, prova):
    """True se il caveau aperto in mp si legge (con una chiave principale sbagliata si apre, ma vuoto)."""
    if prova:
        return any((Path(mp) / x).exists() for x in prova)
    pieno = any(not x.name.startswith("gocryptfs.") for x in Path(cif).iterdir())
    return not pieno or any(Path(mp).iterdir())


def _monta_win(cif, mp, password):
    _residente()
    codice, testo = _ctl(["-m", cif, "-d", mp, "-p", password or ""])
    if codice != 0 or not os.path.ismount(mp):
        raise _errore_ctl(testo, "sblocco")
    # appena montato, Dokany risponde ancora per un attimo con «parametro non corretto»: si aspetta che legga
    for _ in range(80):
        try:
            os.listdir(mp)
            return
        except OSError:
            time.sleep(0.125)
    smonta(mp)
    raise Errore("cppcryptfs ha aperto il caveau ma non risponde")


def _recupera_win(cif, mp, recupero, prova):
    """Apre con la chiave di recupero: cppcryptfs non monta con la chiave principale, quindi la si usa per
    chiudere la chiave con una password temporanea, si apre e si rimette il gocryptfs.conf di prima
    (il caveau aperto non lo rilegge): alla fine niente è cambiato, come con gocryptfs -masterkey."""
    conf = Path(cif) / "gocryptfs.conf"
    originale = conf.read_bytes()
    _metti_da_parte_bak(cif)
    temporanea = secrets.token_hex(16)
    try:
        codice, testo = _ctl([f"--recover={cif}"], [_chiave_recupero(recupero), temporanea, temporanea])
        if codice != 0:
            raise _errore_ctl(testo, "recupero")
        _monta_win(cif, mp, temporanea)
    finally:
        _ripristina_conf(cif, originale)
    if not _decifra(mp, cif, prova):
        smonta(mp)
        raise Errore("chiave di recupero sbagliata (o di un altro caveau)")


def _fusermount():
    return shutil.which("fusermount3") or shutil.which("fusermount") or "fusermount3"


def fido2_possibile():
    """La chiave di sicurezza FIDO2 si può usare (solo Linux: cppcryptfs non la conosce)."""
    return not WINDOWS


def disponibile():
    """"" se si possono usare i caveau, altrimenti cosa manca."""
    if WINDOWS:
        if not cartella_cppcryptfs():
            return "manca cppcryptfs (github.com/bailey27/cppcryptfs): serve per proteggere"
        if not dokan_installato():
            return "manca Dokany, il driver che serve a cppcryptfs per aprire le cartelle protette"
        return ""
    if os.name != "posix" or not os.path.exists("/proc"):
        return "la protezione c'è solo su Linux e Windows"
    if not shutil.which(GOCRYPTFS):
        return "manca gocryptfs (pacchetto «gocryptfs»): serve per proteggere"
    if not (shutil.which("fusermount3") or shutil.which("fusermount")) or not os.path.exists("/dev/fuse"):
        return "manca FUSE (pacchetto «fuse3»): serve per aprire le cartelle protette"
    if not shutil.which("script"):
        return "manca «script» (pacchetto «util-linux»): serve per dare la password a gocryptfs"
    return ""


def chiavi_fido2():
    """[(dispositivo, descrizione)] delle chiavi FIDO2 collegate (YubiKey, Token2…). Vuoto se nessuna
    o se mancano gli strumenti di libfido2 (fido2-token)."""
    if WINDOWS or not shutil.which("fido2-token"):
        return []
    try:
        r = subprocess.run(["fido2-token", "-L"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for riga in r.stdout.splitlines():
        m = re.match(r"(/dev/\S+?):\s*(.*)", riga.strip())
        if m:
            d = re.search(r"\((.*)\)", m.group(2))
            out.append((m.group(1), d.group(1) if d else m.group(2)))
    return out


_RICHIESTA = re.compile(r"(password|repeat|pin)[^\n]*:\s*$", re.I)
_TOCCO = re.compile(r"(touch|interact|tocca)", re.I)


def _terminale(args, risposte=(), avviso=None, timeout=240):
    """gocryptfs in un terminale finto (con «script» di util-linux: niente fork dentro Python, che ha più
    thread): password e PIN della chiave FIDO2 (chiesto da fido2-cred/-assert su /dev/tty) si danno lì.
    risposte: in ordine, una per ogni richiesta (Password:, Repeat:, PIN). avviso(testo): per dire
    all'utente di toccare la chiave. Ritorna (codice d'uscita, testo scritto)."""
    import select
    import shlex
    risposte = list(risposte)
    p = subprocess.Popen(["script", "-qfec", shlex.join(args), "/dev/null"], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    fd = p.stdout.fileno()
    buf, scritto, avvisato = "", "", False
    scadenza = time.monotonic() + timeout
    try:
        while True:
            if time.monotonic() > scadenza:
                raise Errore("nessuna risposta in tempo (la chiave non è stata toccata?)")
            pronti, _, _ = select.select([fd], [], [], 0.3)
            if not pronti:
                if p.poll() is not None:
                    break
                continue
            dati = os.read(fd, 4096)
            if not dati:
                break
            t = re.sub(r"\x1b\[[0-9;]*m", "", dati.decode("utf-8", "replace")).replace("\r", "")
            buf += t
            scritto += t
            if avviso and not avvisato and _TOCCO.search(buf):
                avviso("tocca la chiave di sicurezza (lampeggia)")
                avvisato = True
            if _RICHIESTA.search(buf[-300:]):
                if not risposte:
                    raise Errore("gocryptfs chiede un PIN o una password che non è stata data: "
                                 + buf.strip().splitlines()[-1])
                p.stdin.write((risposte.pop(0) + "\n").encode())
                p.stdin.flush()
                buf, avvisato = "", False
    except BaseException:
        p.kill()
        p.wait()
        raise
    finally:
        with contextlib.suppress(OSError):
            p.stdin.close()
        p.stdout.close()
    return p.wait(), scritto


def _errore(codice, testo, cosa):
    if codice == 12:
        return Errore("password sbagliata")
    righe = [r.strip() for r in testo.splitlines() if r.strip()]
    if any("pin" in r.lower() and ("invalid" in r.lower() or "fido_err_pin" in r.lower()) for r in righe):
        return Errore("PIN della chiave sbagliato (dopo troppi tentativi la chiave si blocca)")
    return Errore(f"{cosa} non riuscito (gocryptfs {codice}): {righe[-1] if righe else 'nessun messaggio'}")


def _opzioni_fido2(dispositivo, pin):
    """Le stesse opzioni di fido2-assert alla creazione e a ogni apertura: il segreto che la chiave dà
    cambia con o senza verifica del PIN."""
    return ["-fido2", dispositivo, "-fido2-assert-option", f"pin={'true' if pin else 'false'}"]


def _dispositivo_fido2(dispositivo=None):
    """La chiave scelta dall'utente. Mai un'altra al suo posto: il PIN di una chiave provato su un'altra
    ne consuma i tentativi. Senza scelta va bene solo se ce n'è una sola."""
    chiavi = chiavi_fido2()
    if not chiavi:
        raise Errore("nessuna chiave di sicurezza collegata (YubiKey, Token2…): collegala e riprova")
    if dispositivo:
        if any(d == dispositivo for d, _ in chiavi):
            return dispositivo
        raise Errore("la chiave scelta non è più collegata: ricollegala e sceglila di nuovo")
    if len(chiavi) > 1:
        raise Errore("ci sono più chiavi di sicurezza collegate: scegli quale usare")
    return chiavi[0][0]


def scegli_chiave_terminale():
    """Dal terminale: l'elenco numerato delle chiavi collegate e la scelta dell'utente (anche se è una sola)."""
    chiavi = chiavi_fido2()
    if not chiavi:
        raise Errore("nessuna chiave di sicurezza collegata (YubiKey, Token2…): collegala e riprova")
    for i, (dev, descr) in enumerate(chiavi, 1):
        print(f"  {i}. {descr}  ({dev})")
    scelta = input("Quale chiave usare? Numero: ").strip()
    if scelta not in [str(i) for i in range(1, len(chiavi) + 1)]:
        raise Errore("nessuna chiave scelta: serve uno dei numeri dell'elenco")
    return chiavi[int(scelta) - 1][0]


def _controlla_chiave(cif, dispositivo):
    """Errore se la chiave non è quella del caveau. Si chiede alla chiave senza PIN e senza tocco, PRIMA di
    mandarle il PIN: così una scelta sbagliata non consuma tentativi. Nel dubbio si va avanti: decide gocryptfs."""
    cred = ((leggi_json(Path(cif) / "gocryptfs.conf", {}) or {}).get("FIDO2") or {}).get("CredentialID")
    if not cred or not shutil.which("fido2-assert"):
        return
    sfida = base64.b64encode(os.urandom(32)).decode()
    try:
        r = subprocess.run(["fido2-assert", "-G", "-t", "up=false", dispositivo], input=f"{sfida}\ngocryptfs\n{cred}\n",
                           capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return
    if r.returncode and "FIDO_ERR_NO_CREDENTIALS" in r.stderr:
        raise Errore("la chiave scelta non è quella giusta (il PIN non le è stato mandato: nessun tentativo consumato)")


def controlla_segreto(metodo, password):
    if metodo not in ("password", "fido2"):
        raise Errore(f"metodo di protezione sconosciuto: {metodo}")
    if metodo == "password" and len(password or "") < 8:
        raise Errore("la password deve avere almeno 8 caratteri")
    if "\n" in (password or "") or "\r" in (password or ""):
        raise Errore("la password non può contenere un a capo")
    if WINDOWS and metodo == "fido2":
        raise Errore("su Windows si protegge solo con la password (cppcryptfs non conosce le chiavi di sicurezza)")
    if WINDOWS and password:
        try:
            password.encode(_codifica_ansi(), "strict")
        except UnicodeEncodeError:
            strani = "".join(sorted({c for c in password if not _ansi_ok(c)}))
            raise Errore(f"su Windows la password non può contenere questi caratteri: {strani}") from None


def _ansi_ok(c):
    try:
        c.encode(_codifica_ansi(), "strict")
        return True
    except UnicodeEncodeError:
        return False


def _chiave_recupero(recupero):
    chiave = re.sub(r"[^0-9a-fA-F]", "", recupero or "").lower()
    if len(chiave) != 64:
        raise Errore("la chiave di recupero è di 64 cifre esadecimali (8 gruppi da 8, con i trattini)")
    return chiave


def metodo_di(cif):
    """"fido2" o "password", letto dal gocryptfs.conf del caveau (che non contiene segreti in chiaro)."""
    d = leggi_json(Path(cif) / "gocryptfs.conf", {}) or {}
    return "fido2" if "FIDO2" in d or "FIDO2" in (d.get("FeatureFlags") or []) else "password"


# ================================================================ un caveau

def crea(cif, metodo, password=None, pin=None, dispositivo=None, avviso=None):
    """Crea il caveau cifrato vuoto in cif. Ritorna la chiave di recupero (chiave principale di gocryptfs)."""
    controlla_segreto(metodo, password)
    cif = Path(cif)
    cif.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        codice, testo = _ctl(["-I", cif], [password, password])
        if codice != 0:
            raise _errore_ctl(testo, "creazione del caveau")
        codice, testo = _ctl([f"--printmasterkey={cif}"], [password])
        return _chiave_da_testo(testo) if codice == 0 else ""
    if metodo == "fido2":
        args = [GOCRYPTFS, "-init"] + _opzioni_fido2(_dispositivo_fido2(dispositivo), bool(pin)) + [str(cif)]
        risposte = [pin] * 3 if pin else []
    else:
        args, risposte = [GOCRYPTFS, "-init", str(cif)], [password, password]
    codice, testo = _terminale(args, risposte, avviso)
    if codice != 0:
        raise _errore(codice, testo, "creazione del caveau")
    m = re.search(r"master key is:\s*((?:[0-9a-f]{8}-\s*){7}[0-9a-f]{8})", testo)
    return re.sub(r"\s+", "", m.group(1)) if m else ""


def monta(cif, mp, metodo="password", password=None, pin=None, recupero=None, avviso=None, prova=(),
          dispositivo=None):
    """Apre il caveau cif nella cartella mp. prova: nomi di file che devono esserci dentro (con una
    chiave di recupero sbagliata gocryptfs monta lo stesso, ma non decifra niente). dispositivo: la chiave
    di sicurezza scelta."""
    mp = Path(mp)
    if os.path.ismount(mp):
        return
    if not (Path(cif) / "gocryptfs.conf").exists():
        raise Errore(f"il caveau non c'è più: {cif} (disco scollegato o cartella spostata?)")
    mp.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(mp.parent, 0o700)
    mp.mkdir(exist_ok=True)
    if any(mp.iterdir()):
        raise Errore(f"la cartella di apertura {mp} non è vuota")
    if WINDOWS:
        try:
            if recupero:
                _recupera_win(cif, mp, recupero, prova)
            elif metodo == "fido2":
                raise Errore("è protetto con una chiave di sicurezza: su Windows si apre solo con la chiave di recupero")
            else:
                _monta_win(cif, mp, password)
        except BaseException:
            if not os.path.ismount(mp):
                with contextlib.suppress(OSError):
                    mp.rmdir()
            raise
        return
    try:
        if recupero:
            r = subprocess.run([GOCRYPTFS, "-q", "-masterkey=stdin", str(cif), str(mp)],
                               input=_chiave_recupero(recupero) + "\n", capture_output=True, text=True, timeout=120)
            codice, testo = r.returncode, r.stdout + r.stderr
        elif metodo == "fido2":
            dispositivo = _dispositivo_fido2(dispositivo)
            _controlla_chiave(cif, dispositivo)
            codice, testo = _terminale([GOCRYPTFS] + _opzioni_fido2(dispositivo, True) + [str(cif), str(mp)],
                                       [pin] * 2 if pin else [], avviso)
        else:
            r = subprocess.run([GOCRYPTFS, "-q", str(cif), str(mp)], input=password or "",
                               capture_output=True, text=True, timeout=120)
            codice, testo = r.returncode, r.stdout + r.stderr
    except BaseException:
        if not os.path.ismount(mp):
            with contextlib.suppress(OSError):
                mp.rmdir()
        raise
    if codice != 0 or not os.path.ismount(mp):
        with contextlib.suppress(OSError):
            mp.rmdir()
        if codice == 12 and metodo == "fido2" and not recupero:
            raise Errore("la chiave di sicurezza non apre questo caveau (è quella giusta?)")
        raise _errore(codice, testo, "sblocco")
    if recupero and prova and not any((mp / x).exists() for x in prova):
        smonta(mp)
        raise Errore("chiave di recupero sbagliata (o di un altro caveau)")


def smonta(mp):
    """Richiude un caveau aperto in mp. Se qualcosa tiene un file aperto riprova, poi lo stacca appena
    possibile (fusermount -z). Ritorna True se è chiuso."""
    mp = Path(mp)
    if WINDOWS and os.path.ismount(mp):
        for _ in range(10):
            if _ctl(["-u", mp])[0] == 0:
                break
            time.sleep(0.3)
        else:
            _ctl(["-u", mp, "-f"])
    elif os.path.ismount(mp):
        for _ in range(10):
            if subprocess.run([_fusermount(), "-u", str(mp)], capture_output=True).returncode == 0:
                break
            time.sleep(0.3)
        else:
            subprocess.run([_fusermount(), "-u", "-z", str(mp)], capture_output=True)
    if not os.path.ismount(mp):
        with contextlib.suppress(OSError):
            mp.rmdir()
        return True
    return False


def smonta_tutti(aperti):
    for mp in (Path(aperti).iterdir() if Path(aperti).is_dir() else []):
        if os.path.ismount(mp):
            smonta(mp)
    if WINDOWS and cartella_cppcryptfs():
        with contextlib.suppress(OSError, subprocess.SubprocessError, Errore):
            _ctl(["-x"])          # cppcryptfs si chiude se non ha più niente aperto (anche di altri programmi)


def cambia_password(cif, vecchia=None, nuova=None, recupero=None, prova=()):
    """Nuova password (caveau con password); con la chiave di recupero al posto della vecchia password.
    La chiave di recupero resta la stessa. Né gocryptfs né cppcryptfs controllano che la chiave di
    recupero sia giusta: si prova ad aprire con la nuova password e, se non si legge, si rimette il
    gocryptfs.conf di prima. prova: nomi che devono esserci dentro (con la chiave sbagliata può comparire, per
    caso, un nome senza senso: circa 1 volta su 256 per ogni file)."""
    if metodo_di(cif) != "password":
        raise Errore("la password si cambia solo nei caveau protetti con password (per la chiave: «cambia metodo»)")
    controlla_segreto("password", nuova)
    conf, bak = Path(cif) / "gocryptfs.conf", Path(cif) / "gocryptfs.conf.bak"
    if not recupero:
        if WINDOWS:
            codice, testo = _ctl([f"--changepassword={cif}"], [vecchia or "", nuova, nuova])
            if codice != 0:
                raise _errore_ctl(testo, "cambio della password")
        else:
            r = subprocess.run([GOCRYPTFS, "-passwd", str(cif)], input=f"{vecchia or ''}\n{nuova}\n",
                               capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                raise _errore(r.returncode, r.stdout + r.stderr, "cambio della password")
            bak.unlink(missing_ok=True)       # la chiave chiusa con la vecchia password
        return
    chiave = _chiave_recupero(recupero)
    originale = conf.read_bytes()
    _metti_da_parte_bak(cif)
    ok = False
    try:
        if WINDOWS:
            codice, testo = _ctl([f"--recover={cif}"], [chiave, nuova, nuova])
            if codice != 0:
                raise _errore_ctl(testo, "cambio della password")
        else:
            r = subprocess.run([GOCRYPTFS, "-passwd", "-masterkey=stdin", str(cif)], input=f"{chiave}\n{nuova}\n",
                               capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                raise _errore(r.returncode, r.stdout + r.stderr, "cambio della password")
        mp = Path(tempfile.mkdtemp(prefix="caveau-prova-")) / "aperto"
        try:
            monta(cif, mp, "password", nuova)
            ok = _decifra(mp, cif, prova)
        finally:
            smonta(mp)
            with contextlib.suppress(OSError):
                mp.rmdir()
            with contextlib.suppress(OSError):
                mp.parent.rmdir()
    finally:
        if ok:
            _conf_scrivibile(bak)
            bak.unlink(missing_ok=True)
        else:
            _ripristina_conf(cif, originale)
    if not ok:
        raise Errore("chiave di recupero sbagliata (o di un altro caveau)")


def nome_nascosto(nome, sale):
    """Nome della cartella cifrata di un elemento nascosto: ricavato dal nome (scrypt, lento da indovinare)."""
    return hashlib.scrypt(nome.encode("utf-8"), salt=sale.encode("utf-8"), n=2**14, r=8, p=1, dklen=16).hex()


# ================================================================ copie verificate

def dimensione(percorsi):
    return sum(os.path.getsize(p) for p in percorsi if os.path.isfile(p))


def dimensione_cartella(c, salta=()):
    return sum(f.stat().st_size for f in Path(c).rglob("*") if f.is_file() and not f.is_symlink()
               and not any(dentro(f, Path(c) / s) for s in salta))


def controlla_spazio(dove, serve):
    p = Path(dove)
    while not p.exists() and p != p.parent:
        p = p.parent
    libero = shutil.disk_usage(p).free
    if serve * 1.03 + 200 * 2**20 > libero:
        raise Errore(f"spazio insufficiente in {p}: liberi {human(libero)}, servono circa {human(serve)} "
                     "(si può scegliere un'altra cartella per il caveau)")


def stessi_byte(a, b, blocco=1 << 20):
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            while True:
                x, y = fa.read(blocco), fb.read(blocco)
                if x != y:
                    return False
                if not x:
                    return True
    except OSError:
        return False


def copia_file(mappa, avanzamento=None, fermati=None, saltati_uguali=False):
    """Copia ogni sorgente -> destinazione e controlla che i byte siano uguali. Ritorna le destinazioni
    create (per toglierle se l'operazione non va a buon fine). avanzamento(fatti_byte, totale_byte, nome)."""
    totale, fatti, creati = dimensione(mappa), 0, []
    try:
        for src, dst in mappa.items():
            if fermati and fermati():
                raise Interrotto("operazione interrotta: niente è cambiato")
            dst = Path(dst)
            if saltati_uguali and dst.exists() and stessi_byte(src, dst):
                fatti += os.path.getsize(src)
                continue
            if dst.exists():
                raise Errore(f"esiste già {dst}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            creati.append(dst)
            if not stessi_byte(src, dst):
                raise Errore(f"la copia di {src} non è uguale all'originale")
            fatti += os.path.getsize(src)
            if avanzamento:
                avanzamento(fatti, totale, Path(src).name)
    except BaseException:
        for f in creati:
            f.unlink(missing_ok=True)
        raise
    return creati


def mappa_cartella(da, a, salta=()):
    """{file: copia} per tutti i file di una cartella (salta: nomi in cima da lasciare fuori)."""
    da, a = Path(da), Path(a)
    return {str(f): str(a / f.relative_to(da)) for f in da.rglob("*")
            if f.is_file() and not f.is_symlink() and f.relative_to(da).parts[0] not in salta}


def svuota(c, tranne=()):
    for x in Path(c).iterdir():
        if x.name in tranne:
            continue
        if x.is_dir() and not x.is_symlink():
            cancella(x)
        else:
            with contextlib.suppress(OSError):
                os.chmod(x, stat.S_IWRITE)
            x.unlink()


def rifai(mp, cif, metodo, password=None, pin=None, dispositivo=None, avviso=None, avanzamento=None,
          fermati=None):
    """Rifà il caveau cif (aperto in mp) con un altro metodo o un'altra chiave: copia tutto in un caveau
    nuovo, lo controlla, chiude e scambia. Alla fine il caveau è CHIUSO. Ritorna la NUOVA chiave di recupero."""
    cif, mp = Path(cif), Path(mp)
    controlla_segreto(metodo, password)
    cif_nuovo = cif.with_name(cif.name + ".nuovo")
    mp_nuovo = mp.with_name(f".{mp.name}.nuovo")
    smonta(mp_nuovo)
    cancella(cif_nuovo)
    controlla_spazio(cif.parent, dimensione_cartella(mp))
    try:
        chiave = crea(cif_nuovo, metodo, password, pin, dispositivo, avviso)
        monta(cif_nuovo, mp_nuovo, metodo, password, pin, avviso=avviso, dispositivo=dispositivo)
        copia_file(mappa_cartella(mp, mp_nuovo), avanzamento, fermati)
    except BaseException:
        smonta(mp_nuovo)
        cancella(cif_nuovo)
        raise
    smonta(mp_nuovo)
    if not smonta(mp):
        cancella(cif_nuovo)
        raise Errore("è ancora in uso: chiudi i programmi che hanno aperto i suoi file e riprova")
    vecchio = cif.with_name(cif.name + ".vecchio")
    cancella(vecchio)
    cif.rename(vecchio)
    cif_nuovo.rename(cif)
    cancella(vecchio)
    return chiave


# ================================================================ elementi protetti

class Custode:
    """Elementi (sessioni, progetti…) che stanno ognuno in una cartella base/<nome>, con un file
    principale (es. sessione.json). Un elemento protetto:
      - base/<nome>/caveau.json (metodo e posizione del caveau, nessun segreto): la sola cosa in chiaro;
      - cifrati()/<nome>/: il caveau, con dentro il contenuto di prima;
      - aperto in cartella_aperti(app)/<nome>.
    Nascosto: niente in base/, il caveau si chiama nome_nascosto(nome) e si trova solo dal nome esatto.

    cifrati: funzione che dà la cartella dei caveau scelta ora; registro: file json (in chiaro) con le
    cartelle dei caveau usate finora (servono per ritrovare i nascosti); sale: diverso per programma."""

    def __init__(self, base, app, cifrati, registro, sale, principale, cosa="l'elemento"):
        self.base, self.app, self._cifrati = Path(base), app, cifrati
        self.registro, self.sale, self.principale, self.cosa = Path(registro), sale, principale, cosa
        self._nomi = {}

    # -- dove
    def cifrati(self):
        return Path(self._cifrati()).expanduser()

    def aperti(self):
        return cartella_aperti(self.app)

    def punto(self, nome):
        return self.aperti() / nome

    def aperto(self, nome):
        return os.path.ismount(self.punto(nome))

    def nascosto_id(self, nome):
        if nome not in self._nomi:
            self._nomi[nome] = nome_nascosto(nome, self.sale)
        return self._nomi[nome]

    def cartelle_usate(self):
        out = [self.cifrati()]
        for x in (leggi_json(self.registro, {}) or {}).get("cartelle", []):
            if Path(x) not in out:
                out.append(Path(x))
        return out

    def _ricorda(self, c):
        d = leggi_json(self.registro, {}) or {}
        usate = d.get("cartelle", [])
        if str(c) not in usate:
            d["cartelle"] = usate + [str(c)]
            scrivi_atomico(self.registro, json.dumps(d, ensure_ascii=False, indent=1))

    # -- stato
    def marcatore(self, nome):
        f = self.base / nome / MARCATORE
        if not (f.exists() or f.with_name(f.name + ".bak").exists()):
            return None
        d = leggi_json(f)
        return d if isinstance(d, dict) else {"metodo": "password", "cifrato": str(self.cifrati() / nome)}

    def trova_nascosto(self, nome):
        if not nome or "/" in nome or "\\" in nome or nome in (".", ".."):
            return None
        h = self.nascosto_id(nome)
        for c in self.cartelle_usate():
            if (c / h / "gocryptfs.conf").exists():
                return {"metodo": metodo_di(c / h), "cifrato": str(c / h), "nascosto": True}
        return None

    def protezione(self, nome):
        """{"metodo", "cifrato", "nascosto"?} se l'elemento è protetto, altrimenti None."""
        return self.marcatore(nome) or self.trova_nascosto(nome)

    def visibili(self):
        """I nomi degli elementi protetti che compaiono nell'elenco."""
        return sorted(c.name for c in self.base.iterdir() if c.is_dir() and (c / MARCATORE).exists()) \
            if self.base.is_dir() else []

    def cartella(self, nome):
        """La cartella da usare per l'elemento: quella aperta se è protetto (Bloccato se è chiuso)."""
        if self.protezione(nome):
            if not self.aperto(nome):
                raise Bloccato(nome, self.cosa)
            return self.punto(nome)
        return self.base / nome

    def e_protetta(self, cartella):
        """True se la cartella è quella di un elemento protetto aperto."""
        return Path(cartella).parent == self.aperti()

    def nome_disponibile(self, nome):
        return not ((self.base / nome).exists() or (self.cifrati() / nome).exists()
                    or self.trova_nascosto(nome) or self.aperto(nome))

    # -- aprire e chiudere
    def sblocca(self, nome, password=None, pin=None, recupero=None, avviso=None, dispositivo=None):
        prot = self.protezione(nome)
        if not prot:
            raise Errore(f"{self.cosa} «{nome}» non è protetto")
        msg = disponibile()
        if msg:
            raise Errore(msg)
        mp = self.punto(nome)
        monta(prot["cifrato"], mp, prot.get("metodo", "password"), password, pin, recupero, avviso,
              prova=(self.principale, self.principale + ".bak"), dispositivo=dispositivo)
        return mp

    def blocca(self, nome):
        return smonta(self.punto(nome))

    def blocca_tutti(self):
        smonta_tutti(self.aperti())

    # -- proteggere e togliere la protezione
    def proteggi(self, nome, metodo, password=None, pin=None, dispositivo=None, nascosto=False, avviso=None,
                 avanzamento=None, fermati=None, adatta=None):
        """Copia base/<nome> in un caveau nuovo, controlla ogni file e solo dopo cancella il chiaro.
        adatta(cartella_aperta): per sistemare dentro i percorsi che cambiano. Alla fine l'elemento è
        aperto. Ritorna (cartella aperta, chiave di recupero)."""
        if self.protezione(nome):
            raise Errore(f"{self.cosa} «{nome}» è già protetto")
        msg = disponibile()
        if msg:
            raise Errore(msg)
        controlla_segreto(metodo, password)
        chiaro = self.base / nome
        if not chiaro.is_dir():
            raise Errore(f"{self.cosa} «{nome}» non esiste")
        cif = self.cifrati() / (self.nascosto_id(nome) if nascosto else nome)
        if cif.exists() and any(cif.iterdir()):
            raise Errore(f"nel caveau c'è già una cartella «{cif.name}»: {cif}")
        controlla_spazio(cif, dimensione_cartella(chiaro))
        mp = self.punto(nome)
        creato = not cif.exists()
        try:
            chiave = crea(cif, metodo, password, pin, dispositivo, avviso)
            monta(cif, mp, metodo, password, pin, avviso=avviso, dispositivo=dispositivo)
            copia_file(mappa_cartella(chiaro, mp), avanzamento, fermati)
            if adatta:
                adatta(mp)
        except BaseException:
            smonta(mp)
            if creato:
                cancella(cif)
            else:
                svuota(cif)
            raise
        prot = {"versione": 1, "metodo": metodo, "cifrato": str(cif), "creato": adesso()}
        if nascosto:
            self._ricorda(cif.parent)
            cancella(chiaro)
        else:
            self._ricorda(cif.parent)
            scrivi_atomico(chiaro / MARCATORE, json.dumps(prot, ensure_ascii=False, indent=1))
            svuota(chiaro, tranne=(MARCATORE,))
        return mp, chiave

    def togli(self, nome, avanzamento=None, fermati=None, adatta=None):
        """Rimette l'elemento (aperto) in chiaro in base/<nome> e cancella il caveau. adatta(cartella)."""
        prot = self.protezione(nome)
        if not prot or not self.aperto(nome):
            raise Errore(f"{self.cosa} «{nome}» non è protetto (o non è aperto)")
        mp, chiaro = self.punto(nome), self.base / nome
        chiaro.mkdir(parents=True, exist_ok=True)
        controlla_spazio(chiaro, dimensione_cartella(mp))
        try:
            copia_file(mappa_cartella(mp, chiaro), avanzamento, fermati)
            if adatta:
                adatta(chiaro)
        except BaseException:
            svuota(chiaro, tranne=(MARCATORE, MARCATORE + ".bak"))
            if prot.get("nascosto"):
                cancella(chiaro)
            raise
        for x in (MARCATORE, MARCATORE + ".bak"):
            (chiaro / x).unlink(missing_ok=True)
        self.blocca(nome)
        cancella(prot["cifrato"])
        return chiaro

    def cambia_password(self, nome, vecchia=None, nuova=None, recupero=None):
        prot = self.protezione(nome)
        if not prot:
            raise Errore(f"{self.cosa} «{nome}» non è protetto")
        cambia_password(prot["cifrato"], vecchia, nuova, recupero, (self.principale, self.principale + ".bak"))

    def cambia_metodo(self, nome, metodo, password=None, pin=None, dispositivo=None, avviso=None,
                      avanzamento=None, fermati=None):
        """Nuovo metodo o nuova chiave (anche dopo l'apertura con la chiave di recupero). Alla fine è
        riaperto. Ritorna la NUOVA chiave di recupero (la vecchia non vale più)."""
        prot = self.protezione(nome)
        if not prot or not self.aperto(nome):
            raise Errore(f"{self.cosa} «{nome}» non è protetto (o non è aperto)")
        chiave = rifai(self.punto(nome), prot["cifrato"], metodo, password, pin, dispositivo, avviso,
                       avanzamento, fermati)
        if not prot.get("nascosto"):
            nuovo = {k: v for k, v in prot.items() if k != "nascosto"}
            nuovo.update(metodo=metodo, creato=adesso())
            scrivi_atomico(self.base / nome / MARCATORE, json.dumps(nuovo, ensure_ascii=False, indent=1))
        self.sblocca(nome, password, pin, avviso=avviso, dispositivo=dispositivo)
        return chiave

    # -- elenco: nascondere, mostrare, rinominare, eliminare
    def nascondi(self, nome):
        """Toglie l'elemento dall'elenco e lo chiude: si riapre solo scrivendone il nome esatto."""
        prot = self.protezione(nome)
        if not prot:
            raise Errore("si possono nascondere solo gli elementi protetti")
        if prot.get("nascosto"):
            return
        if not self.blocca(nome):
            raise Errore("è ancora in uso: chiudi i programmi che hanno aperto i suoi file e riprova")
        cif = Path(prot["cifrato"])
        dest = cif.with_name(self.nascosto_id(nome))
        if dest != cif:
            if dest.exists():
                raise Errore(f"esiste già {dest}")
            cif.rename(dest)
        self._ricorda(dest.parent)
        cancella(self.base / nome)

    def mostra(self, nome):
        """Rimette nell'elenco un elemento nascosto."""
        prot = self.protezione(nome)
        if not prot or not prot.get("nascosto"):
            return
        prot = {k: v for k, v in prot.items() if k != "nascosto"}
        prot.update(versione=1, creato=adesso())
        scrivi_atomico(self.base / nome / MARCATORE, json.dumps(prot, ensure_ascii=False, indent=1))

    def rinomina(self, nome, nuovo):
        """Cambia nome a un elemento protetto (lo chiude, se era aperto: si riapre con il nome nuovo)."""
        prot = self.protezione(nome)
        if not prot:
            raise Errore(f"{self.cosa} «{nome}» non è protetto")
        if not self.nome_disponibile(nuovo):
            raise Errore(f"il nome «{nuovo}» non è disponibile: scegline un altro")
        if not self.blocca(nome):
            raise Errore("è ancora in uso: chiudi i programmi che hanno aperto i suoi file e riprova")
        cif = Path(prot["cifrato"])
        if prot.get("nascosto"):
            dest = cif.with_name(self.nascosto_id(nuovo))
        else:
            dest = cif.with_name(nuovo) if cif.name == nome else cif
        if dest != cif:
            cif.rename(dest)
        if not prot.get("nascosto"):
            (self.base / nome).rename(self.base / nuovo)
            prot["cifrato"] = str(dest)
            scrivi_atomico(self.base / nuovo / MARCATORE, json.dumps(prot, ensure_ascii=False, indent=1))

    def elimina(self, nome):
        """Cancella il caveau dell'elemento (e la sua voce nell'elenco)."""
        prot = self.protezione(nome)
        if not prot:
            return
        if not self.blocca(nome):
            raise Errore("è ancora in uso: chiudi i programmi che hanno aperto i suoi file e riprova")
        cancella(prot["cifrato"])
        cancella(self.base / nome)
