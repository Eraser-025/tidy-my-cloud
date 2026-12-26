"""Un errore in un pulsante non chiude il programma (senza schermo; saltato se manca PyQt6)."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

QUI = Path(__file__).resolve().parents[1]
MODULO = next(p for p in (QUI / "transcriber/errori_qt.py", QUI / "tidymycloud/errori_qt.py", QUI / "errori_qt.py",
                          QUI / "soulspark/errori_qt.py") if p.exists())
PROVA = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import errori_qt
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
registro = Path(sys.argv[2])
errori_qt.installa("Prova", registro)
for ms in (20, 40, 60):
    QTimer.singleShot(ms, lambda: 1 / 0)
def avvisi():
    return len([w for w in app.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible()])
def fine():
    print(avvisi(), "avviso")
    app.exit(0)
def guarda(giri=[0]):       # niente attesa fissa: su un PC lento l'avviso può arrivare dopo
    giri[0] += 1
    scritti = registro.read_text(encoding="utf-8").count("ZeroDivisionError") if registro.exists() else 0
    if (scritti >= 3 and avvisi()) or giri[0] > 400:
        orologio.stop()
        QTimer.singleShot(300, fine)            # il tempo di vedere se per sbaglio ne compare un secondo
orologio = QTimer()
orologio.timeout.connect(guarda)
orologio.start(50)
sys.exit(app.exec())
"""


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "PyQt6")
class Errori(unittest.TestCase):
    def test_resta_aperto_e_lo_scrive(self):
        with tempfile.TemporaryDirectory() as d:
            registro = Path(d) / "x" / "errori.log"
            r = subprocess.run([sys.executable, "-B", "-c", PROVA, str(MODULO.parent), str(registro)], capture_output=True,
                               text=True, timeout=60, env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "1 avviso"), r.stderr)
            self.assertEqual(registro.read_text(encoding="utf-8").count("ZeroDivisionError"), 3)


if __name__ == "__main__":
    unittest.main()
