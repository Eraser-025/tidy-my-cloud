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

WINDOWS = sys.platform == "win32"
CONGELATO = bool(getattr(sys, "frozen", False))      # eseguibile creato con PyInstaller


def _percorso_winget():
    """Windows: i programmi installati con winget (es. rclone) stanno qui; il PATH del processo già
    avviato non lo sa ancora, quindi lo si aggiunge."""
    if not WINDOWS:
        return
    links = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Microsoft/WinGet/Links"
    if links.is_dir() and str(links).lower() not in os.environ.get("PATH", "").lower():
        os.environ["PATH"] = str(links) + os.pathsep + os.environ.get("PATH", "")


_percorso_winget()


def installa_rclone():
    """Windows: installa rclone con winget (per l'utente, senza permessi di amministratore se possibile).
    Ritorna l'output; solleva RuntimeError se non riesce."""
    winget = shutil.which("winget")
    if not winget:
        raise RuntimeError("manca winget: installa rclone da https://rclone.org/downloads/")
    r = subprocess.run([winget, "install", "--id", "Rclone.Rclone", "-e", "--silent",
                        "--accept-source-agreements", "--accept-package-agreements"],
                       capture_output=True, text=True, timeout=900, **senza_console())
    _percorso_winget()
    if not shutil.which("rclone"):
        raise RuntimeError(f"installazione di rclone non riuscita:\n{(r.stdout + r.stderr).strip()[-600:]}")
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
                errori.append(f"Cestino di Windows: errore {codice} (blocco di {len(blocco)} file)")
            else:
                fatti += len(blocco)
        return fatti, errori
    gio = shutil.which("gio")
    if not gio:
        raise CestinoNonDisponibile("manca il comando 'gio' (pacchetto glib2): nessun file toccato")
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
