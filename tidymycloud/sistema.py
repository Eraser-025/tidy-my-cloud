"""Tutto ciò che cambia tra Linux e Windows, in un posto solo. Solo libreria standard.

- cartelle dei dati e delle impostazioni;
- file «solo online» di OneDrive per Windows (segnaposto di File su richiesta): mai aperti, perché
  leggerli li farebbe scaricare;
- cestino del sistema (gio trash su Linux, Cestino di Windows con SHFileOperationW);
- avvio automatico all'accesso.
Il resto del programma non deve chiedersi su che sistema gira: usa queste funzioni.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path


def _(testo):
    from .lingua import _ as tradotto      # qui e non in cima: lingua usa le cartelle di questo modulo
    return tradotto(testo)



def _(testo):
    from .lingua import _ as tradotto      # qui e non in cima: lingua usa le cartelle di questo modulo
    return tradotto(testo)


WINDOWS = sys.platform == "win32"
CONGELATO = bool(getattr(sys, "frozen", False))      # eseguibile creato con PyInstaller


def _cartelle_rclone_windows():
    """Dove può trovarsi rclone.exe installato con winget, in ordine di probabilità:
    - WinGet\\Links: il collegamento che winget crea per i pacchetti «portable»;
    - il PATH dell'utente e di sistema scritto nel registro: se Windows non permette a winget di creare
      il collegamento (niente Modalità sviluppatore), winget aggiunge lì la cartella del pacchetto, ma il
      PATH di un programma già avviato non cambia;
    - la cartella del pacchetto stesso (WinGet\\Packages\\Rclone.Rclone_*), per utente o per il computer."""
    locale = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    cartelle = [locale / "Microsoft/WinGet/Links"]
    try:
        import winreg
        for radice, chiave in ((winreg.HKEY_CURRENT_USER, "Environment"),
                               (winreg.HKEY_LOCAL_MACHINE,
                                r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            try:
                with winreg.OpenKey(radice, chiave) as k:
                    valore = winreg.QueryValueEx(k, "Path")[0]
            except OSError:
                continue
            cartelle += [Path(os.path.expandvars(x)) for x in valore.split(";") if x.strip()]
    except ImportError:
        pass
    for base in (locale / "Microsoft/WinGet/Packages",
                 Path(os.environ.get("ProgramFiles") or "C:/Program Files") / "WinGet/Packages",
                 Path(os.environ.get("ProgramFiles") or "C:/Program Files") / "rclone"):
        try:
            cartelle += sorted({x.parent for x in base.glob("Rclone.Rclone*/**/rclone.exe")} |
                               {x.parent for x in base.glob("rclone.exe")}, reverse=True)
        except OSError:
            pass
    return cartelle


def trova_rclone():
    """Windows: se rclone non è nel PATH del processo, lo cerca dove winget lo mette e aggiunge la sua
    cartella al PATH (così «rclone» funziona in tutto il programma). Ritorna il percorso o None."""
    trovato = shutil.which("rclone")
    if trovato or not WINDOWS:
        return trovato
    for cartella in _cartelle_rclone_windows():
        try:
            if (cartella / "rclone.exe").is_file():
                os.environ["PATH"] = str(cartella) + os.pathsep + os.environ.get("PATH", "")
                return shutil.which("rclone") or str(cartella / "rclone.exe")
        except OSError:
            continue
    return None


trova_rclone()


def installa_rclone():
    """Windows: installa rclone con winget (per l'utente, senza permessi di amministratore se possibile).
    Ritorna l'output; solleva RuntimeError se non riesce. Se winget dice che è già installato va bene lo
    stesso: conta solo che poi rclone.exe si trovi."""
    if trova_rclone():
        return _("rclone already present")
    winget = shutil.which("winget")
    if not winget:
        raise RuntimeError(_("winget is missing: install rclone from https://rclone.org/downloads/"))
    r = subprocess.run([winget, "install", "--id", "Rclone.Rclone", "-e", "--silent",
                        "--accept-source-agreements", "--accept-package-agreements"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                       **senza_console())
    if not trova_rclone():
        raise RuntimeError(_("winget has finished but rclone.exe cannot be found. Close and reopen Tidy My Cloud (or restart your "
                             "PC) and try again.\n\nLast lines from winget:\n{x}").format(x=(r.stdout + r.stderr).strip()[-600:]))
    return r.stdout


# ---------------------------------------------------------------- cartelle

def cartella_dati():
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "tidy-my-cloud"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "tidy-my-cloud"


def cartella_conf():
    if WINDOWS:
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "tidy-my-cloud"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "tidy-my-cloud"


def cartelle_onedrive():
    """Cartelle di OneDrive del client ufficiale di Windows (personale e lavoro/scuola), se ci sono."""
    if not WINDOWS:
        return []
    out = []
    for var in ("OneDriveConsumer", "OneDrive", "OneDriveCommercial"):
        v = os.environ.get(var)
        if v and Path(v).is_dir() and Path(v) not in out:
            out.append(Path(v))
    return out


# ---------------------------------------------------------------- file solo online (OneDrive su Windows)

# Attributi di Windows (winnt.h): un file con uno di questi va scaricato dal cloud per essere letto.
FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
ATTRIBUTI_ONLINE = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS


def attributi_online(st):
    """True se lo stat (anche quello di os.scandir, che non apre il file) indica un file solo online."""
    return bool(getattr(st, "st_file_attributes", 0) & ATTRIBUTI_ONLINE)


def solo_online(percorso):
    """Controllo immediatamente prima di aprire un file: os.stat legge solo i metadati (non scarica)."""
    if not WINDOWS:
        return False
    try:
        return attributi_online(os.stat(percorso, follow_symlinks=False))
    except OSError:
        return True      # nel dubbio non si apre


# ---------------------------------------------------------------- cestino

class CestinoNonDisponibile(Exception):
    pass


def _cestino_windows(percorsi):
    """Cestino di Windows (SHFileOperationW con FOF_ALLOWUNDO). Ritorna il codice (0 = riuscito)."""
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
    FO_DELETE = 3
    FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 0x4, 0x10, 0x40, 0x400
    FOF_WANTNUKEWARNING = 0x4000     # se un file non può andare nel cestino, chiede invece di eliminarlo per sempre
    op = SHFILEOPSTRUCTW()
    op.wFunc = FO_DELETE
    op.pFrom = "\0".join(str(p) for p in percorsi) + "\0\0"     # elenco doppiamente terminato
    op.fFlags = FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI | FOF_WANTNUKEWARNING
    codice = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if op.fAnyOperationsAborted:
        return 1223      # ERROR_CANCELLED
    return codice


def nel_cestino(percorsi):
    """Sposta i percorsi nel cestino del sistema, a blocchi. Mai eliminazione definitiva: se il cestino
    non c'è si ferma. Ritorna (fatti, [errori])."""
    percorsi = [str(p) for p in percorsi]
    fatti, errori = 0, []
    if WINDOWS:
        for i in range(0, len(percorsi), 200):
            blocco = [p for p in percorsi[i:i + 200] if os.path.lexists(p)]
            if not blocco:
                continue
            codice = _cestino_windows(blocco)
            if codice:
                errori.append(_("Windows Recycle Bin: error {codice} (batch of {blocco} files)").format(codice=codice, blocco=len(blocco)))
            else:
                fatti += len(blocco)
        return fatti, errori
    gio = shutil.which("gio")
    if not gio:
        raise CestinoNonDisponibile(_("the 'gio' command is missing (glib2 package): no files touched"))
    for i in range(0, len(percorsi), 200):
        blocco = [p for p in percorsi[i:i + 200] if os.path.lexists(p)]
        if not blocco:
            continue
        r = subprocess.run([gio, "trash", "--"] + blocco, capture_output=True, text=True)
        if r.returncode != 0:
            errori.append(f"gio trash: {r.stderr.strip()[-500:]}")
        else:
            fatti += len(blocco)
    return fatti, errori


# ---------------------------------------------------------------- testo nel terminale

def output_sicuro():
    """Su Windows, con l'output rediretto in un file o in una pipe, Python usa la codifica della console
    (es. cp1252) e i simboli (▶ ✔ ◢◤) farebbero fallire print: si scrive in UTF-8. Nella console vera
    Python usa già l'API Unicode di Windows."""
    if not WINDOWS:
        return
    for flusso in (sys.stdout, sys.stderr):
        try:
            if flusso is not None and not flusso.isatty():
                flusso.reconfigure(encoding="utf-8", errors="replace")
            elif flusso is not None:
                flusso.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


# ---------------------------------------------------------------- processi senza finestra (Windows)

def senza_console():
    """Argomenti per subprocess: su Windows niente finestra nera per ogni comando (rclone, git)."""
    return {"creationflags": 0x08000000} if WINDOWS else {}     # CREATE_NO_WINDOW


# ---------------------------------------------------------------- avvio automatico (Windows)

_CHIAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
_VALORE_RUN = "Tidy My Cloud"


def comando_avvio_windows():
    if CONGELATO:
        return f'"{sys.executable}" --tray'
    gui = Path(__file__).resolve().parents[1] / "tidy-my-cloud-gui"
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pythonw if pythonw.exists() else sys.executable}" "{gui}" --tray'


def avvio_windows_attivo():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CHIAVE_RUN) as k:
            winreg.QueryValueEx(k, _VALORE_RUN)
            return True
    except OSError:
        return False


def imposta_avvio_windows(attivo):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _CHIAVE_RUN) as k:
        if attivo:
            winreg.SetValueEx(k, _VALORE_RUN, 0, winreg.REG_SZ, comando_avvio_windows())
        else:
            try:
                winreg.DeleteValue(k, _VALORE_RUN)
            except OSError:
                pass
