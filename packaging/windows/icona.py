"""Crea l'icona .ico di Windows (16-256 px) dalla variante SVG scelta. Uso: python icona.py [variante] [uscita.ico]"""
import sys
from pathlib import Path

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QSize
from PyQt6.QtGui import QGuiApplication, QIcon

app = QGuiApplication(sys.argv[:1])
base = Path(__file__).resolve().parents[2]
variante = sys.argv[1] if len(sys.argv) > 1 else "3-glitch"
uscita = Path(sys.argv[2] if len(sys.argv) > 2 else base / "packaging/windows/tidymycloud.ico")
icona = QIcon(str(base / "tidymycloud/icone" / f"{variante}.svg"))
# ICO con più immagini PNG: intestazione + directory + dati (formato documentato da Microsoft)
immagini = []
for lato in (16, 24, 32, 48, 64, 128, 256):
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    icona.pixmap(QSize(lato, lato)).toImage().save(buf, "PNG")
    immagini.append((lato, bytes(buf.data())))
intest = (0).to_bytes(2, "little") + (1).to_bytes(2, "little") + len(immagini).to_bytes(2, "little")
pos = 6 + 16 * len(immagini)
voci, dati = b"", b""
for lato, png in immagini:
    voci += bytes([lato % 256, lato % 256, 0, 0]) + (1).to_bytes(2, "little") + (32).to_bytes(2, "little") \
        + len(png).to_bytes(4, "little") + (pos + len(dati)).to_bytes(4, "little")
    dati += png
uscita.write_bytes(intest + voci + dati)
print(f"{uscita} ({len(immagini)} dimensioni)")
