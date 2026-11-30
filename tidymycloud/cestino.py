"""Sposta nel cestino del sistema i file elencati (cartelle del PC, non cloud).

Uso:  python3 cestino.py RADICE ELENCO [--prova]
ELENCO ha un percorso per riga, relativo a RADICE (come --files-from-raw di rclone).
Usa `gio trash` (GNOME/KDE/XFCE: il cestino è quello del file manager, recuperabile).
Senza gio si ferma: non elimina mai in modo definitivo. Solo libreria standard.
"""

import os
import shutil
import subprocess
import sys

BLOCCO = 200   # file per chiamata a gio


def main(argv):
    prova = "--prova" in argv
    argv = [a for a in argv if a != "--prova"]
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    radice, elenco = argv
    radice = os.path.realpath(os.path.expanduser(radice))
    with open(elenco, encoding="utf-8") as f:
        rel = [r.rstrip("\n") for r in f if r.strip()]
    percorsi, fuori = [], 0
    for r in rel:
        p = os.path.realpath(os.path.join(radice, r))
        if not p.startswith(radice + os.sep):     # mai fuori dalla cartella scelta
            fuori += 1
            print(f"ERROR : {r}: fuori dalla cartella, saltato", file=sys.stderr)
            continue
        percorsi.append(p)
    if prova:
        for p in percorsi:
            print(f"NOTICE: {os.path.relpath(p, radice)}: andrebbe nel cestino (prova)")
        print(f"INFO  : prova: {len(percorsi)} file andrebbero nel cestino")
        return 1 if fuori else 0
    gio = shutil.which("gio")
    if not gio:
        print("ERROR : manca il comando 'gio' (pacchetto glib2 / libglib2.0-bin): nessun file toccato",
              file=sys.stderr)
        return 2
    errori = fuori
    fatti = 0
    for i in range(0, len(percorsi), BLOCCO):
        blocco = [p for p in percorsi[i:i + BLOCCO] if os.path.lexists(p)]
        mancanti = len(percorsi[i:i + BLOCCO]) - len(blocco)
        if mancanti:
            print(f"NOTICE: {mancanti} file non c'erano più (già eliminati?)")
        if not blocco:
            continue
        r = subprocess.run([gio, "trash", "--"] + blocco, capture_output=True, text=True)
        if r.returncode != 0:
            errori += 1
            print(f"ERROR : gio trash: {r.stderr.strip()[-500:]}", file=sys.stderr)
        else:
            fatti += len(blocco)
        print(f"INFO  : nel cestino {fatti}/{len(percorsi)} file", flush=True)
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
