"""Le lingue: ogni pagina si apre in tutte su una cartella vera, e ciò che si salva o si manda all'IA non dipende dalla lingua."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

QUI = Path(__file__).resolve().parents[1]
LANG = QUI / "tidymycloud" / "lang"
CODICI = ["en", *json.loads((LANG / "index.json").read_text(encoding="utf-8"))["languages"]]
APRI = """
import os, sys, time
from pathlib import Path
from PyQt6.QtWidgets import QApplication
from tidymycloud import core, gui, lingua
from tidymycloud.base import avvio, impostazioni
radice = Path(os.environ["TMC_DATI"]).parent / "roba"
for n in ("a", "b"):
    (radice / n).mkdir(parents=True)
    (radice / n / "uguale.txt").write_text("ciao")
(radice / "a" / "Thumbs.db").write_text("x")
s = core.Sessione.nuova("prova", str(radice))
tmp = s.dir / "inv.tmp"
s.registra_inventario(tmp, core.scansiona_locale(radice, tmp))
s.completa_hash_locali()
app = QApplication([])
impostazioni.imposta(cerca_aggiornamenti=False, chiudi_in_tray=False, aggiorna_lingue=False)
gui.Finestra.sessione_chiesta = "prova"
w = gui.Finestra(avvio.prepara(app))
w.mostra()
fine = time.time() + 20
while w.analisi is None and time.time() < fine:
    app.processEvents(); time.sleep(.01)
for i in range(len(w.pagine)):
    w.nav.setCurrentRow(i); app.processEvents()
# nessuna copia da tenere: l'avviso più importante non deve dipendere dalla lingua
g = w.sess.analisi().gruppi[0]
w.sess.d["doppioni"][g.chiave] = {"tieni": [], "nessuna": True}
detto = []
gui.chiedi_conferma = lambda *a, **k: detto.append(a) or False
w.cambiato(); w._piano = None
w.pagine[6].avvia(False)
assert len(detto) == 1 and detto[0][3] == core.SI and "\\u26a0" in detto[0][2], detto
assert core.ha_scritto_si(core.SI) and core.ha_scritto_si("YES") and not core.ha_scritto_si("no") and not core.ha_scritto_si("")
print("|".join(p.titolo for p in w.pagine))
print(w.sess.chiave_prompt(w.sess.prompt().replace(w.sess.d["istruzioni"].strip(), "")) if lingua.per_ia() == "italiano" else "-")
print(w.sess.analisi().testo.count("\\n"), w.sess.analisi().testo[:7])
sys.stdout.flush()
os._exit(0)
"""


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "PyQt6")
class Lingue(unittest.TestCase):
    def test_ogni_pagina_in_ogni_lingua(self):
        titoli, riepiloghi = set(), set()
        for codice in CODICI:
            with self.subTest(codice), tempfile.TemporaryDirectory(prefix="tmc-lingue-") as casa:
                amb = {**os.environ, "HOME": casa, "TMC_DATI": casa + "/dati", "TMC_CONF": casa + "/conf", "CAVEAU_APERTI": casa + "/aperti",
                       "RCLONE_CONFIG": casa + "/rclone.conf", "XDG_RUNTIME_DIR": casa, "QT_QPA_PLATFORM": "offscreen",
                       "ERASER_LINGUA": codice, "PYTHONIOENCODING": "utf-8"}
                Path(casa, "rclone.conf").touch()
                r = subprocess.run([sys.executable, "-B", "-c", APRI], cwd=QUI, env=amb, capture_output=True, text=True, encoding="utf-8", timeout=120)
                self.assertEqual(r.returncode, 0, r.stderr[-1200:])
                righe = r.stdout.strip().splitlines()
                titoli.add(righe[-3])
                riepiloghi.add(righe[-1])
        self.assertGreater(len(titoli), 7)                 # sono davvero tradotte
        self.assertEqual(len(riepiloghi), 1, riepiloghi)   # il riepilogo per l'IA è uguale in tutte: le risposte salvate restano valide


if __name__ == "__main__":
    unittest.main()
