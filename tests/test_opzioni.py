"""Comando «opzioni» (per Eraser Launcher): il programma vero, con HOME e cartelle temporanee."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "serve PyQt6: fra le voci ci sono i temi della finestra")
@unittest.skipIf(sys.platform == "win32", "su Windows si prova il programma compilato (windows.yml)")
class Opzioni(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.casa = Path(t.name)
        # TMPDIR: la connessione con la finestra già aperta sta lì, mai quella vera
        self.env = {"PATH": os.environ["PATH"], "HOME": t.name, "XDG_CONFIG_HOME": f"{t.name}/conf",
                    "XDG_DATA_HOME": f"{t.name}/dati", "XDG_RUNTIME_DIR": t.name, "TMPDIR": t.name, "LANG": "C.UTF-8",
                    "PYTHONDONTWRITEBYTECODE": "1", "QT_QPA_PLATFORM": "offscreen"}

    def lancia(self, *argomenti):
        r = subprocess.run([sys.executable, "tidy-my-cloud", "opzioni", *argomenti], cwd=RADICE, env=self.env, capture_output=True, text=True,
                           timeout=60)
        return r.returncode, r.stdout

    def valori(self, *argomenti):
        codice, out = self.lancia(*argomenti)
        self.assertEqual(codice, 0, out)
        return {o["id"]: o["value"] for o in json.loads(out)["options"]}

    def test_legge_e_cambia(self):
        prima = self.valori()
        self.assertEqual(set(prima), {"lingua", "avvio", "chiudi_in_tray", "cerca_aggiornamenti", "tema_auto", "tema", "barra"})
        self.assertFalse(prima["avvio"])
        for chiave, valore in [x for x in prima.items() if isinstance(x[1], bool)]:
            nuovo = not valore
            atteso = {**prima, chiave: nuovo}
            self.assertEqual(self.valori(f"{chiave}={str(nuovo).lower()}"), atteso)
            self.assertEqual(self.valori(), atteso)                    # resta scritto
            self.assertEqual(self.valori(f"{chiave}={str(valore).lower()}"), prima)
        self.assertEqual(self.valori("lingua=de")["lingua"], "de")
        self.assertEqual(self.valori("lingua="), prima)

    def test_scelte_della_versione_di_prima(self):
        """Fino alla 0.13: lingua e finestra in file separati, barra del titolo sì/no."""
        conf = self.casa / "conf/tidy-my-cloud"
        conf.mkdir(parents=True)
        (conf / "impostazioni.json").write_text(json.dumps({"icona": "5-spunta", "chiudi_in_tray": False, "cerca_aggiornamenti": False,
                                                            "barra_sistema": True, "esclusioni": {"schemi": ["*.tmp"]}}))
        (conf / "lingua.json").write_text(json.dumps({"lingua": "de", "aggiorna_lingue": False}))
        (conf / "gui.json").write_text(json.dumps({"geometria": "01d9", "pagina": 2}))
        v = self.valori()
        self.assertEqual((v["lingua"], v["barra"], v["chiudi_in_tray"], v["cerca_aggiornamenti"]), ("de", "sistema", False, False))
        self.valori("chiudi_in_tray=true")
        d = json.loads((conf / "impostazioni.json").read_text())
        self.assertEqual((d["icona"], d["esclusioni"], d["lingua"], d["aggiorna_lingue"], d["geometria"], d["chiudi_in_tray"]),
                         ("5-spunta", {"schemi": ["*.tmp"]}, "de", False, "01d9", True))
        self.assertEqual(self.valori("lingua=")["lingua"], "")             # il file vecchio non torna a comandare

    def test_avvio(self):
        self.valori("avvio=true")
        voce = next((self.casa / "conf/autostart").iterdir()).read_text()
        self.assertIn("--tray", voce)
        self.valori("avvio=false")
        self.assertEqual(list((self.casa / "conf/autostart").iterdir()), [])

    def test_sbagliate_non_cambiano_niente(self):
        prima = self.valori()
        for cattive in (["boh=true"], ["avvio"], ["avvio=forse"], ["avvio=true", "chiudi_in_tray=7"]):
            codice, out = self.lancia(*cattive)
            self.assertEqual(codice, 1)
            self.assertIn("error", json.loads(out))
        self.assertEqual(self.valori(), prima)

    def test_risposta_in_un_file(self):
        f = self.casa / "risposta.json"
        self.assertEqual(self.lancia("--su", str(f)), (0, ""))
        self.assertIn("options", json.loads(f.read_text(encoding="utf-8")))

    def test_conserva_il_resto(self):
        f = self.casa / "conf/tidy-my-cloud/impostazioni.json"
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"mia": [1, 2]}))
        self.valori("chiudi_in_tray=false")
        self.assertEqual(json.loads(f.read_text())["mia"], [1, 2])


if __name__ == "__main__":
    unittest.main()
