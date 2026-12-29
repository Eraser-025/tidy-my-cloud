"""La finestra su App Base: ogni tema e pagina, impostazioni, chiusura prudente, aggiornamento dalla 0.13."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("ERASER_LINGUA", "it")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="tidymycloud-base-")
for _var, _nome in (("TMC_DATI", "dati"), ("TMC_CONF", "conf"), ("CAVEAU_APERTI", "aperti"), ("RCLONE_CONFIG", "rclone-vuoto.conf")):
    os.environ.setdefault(_var, os.path.join(_TMP, _nome))
Path(os.environ["RCLONE_CONFIG"]).touch()
RADICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RADICE))
STRUMENTO = RADICE.parent / "App Base/strumento/base.py"

try:
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
except ImportError:
    raise unittest.SkipTest("serve PyQt6") from None

from tidymycloud import core, gui
from tidymycloud.base import impostazioni, temi
from tidymycloud.base.impostazioni_qt import Impostazioni

app = QApplication.instance() or QApplication(sys.argv[:1])


class Base(unittest.TestCase):
    def setUp(self):
        impostazioni.imposta(cerca_aggiornamenti=False, chiudi_in_tray=False)
        self.gestore = getattr(app, "_temi", None) or temi.avvia(app)
        self.addCleanup(impostazioni.imposta, tema=impostazioni.leggi("tema"))
        gui.Finestra.sessione_chiesta = None
        self.w = gui.Finestra(self.gestore)
        self.addCleanup(app.sendPostedEvents, None, QEvent.Type.DeferredDelete)      # via subito: ogni tema ridipinge tutte le finestre vive
        self.addCleanup(self.w.deleteLater)

    @unittest.skipUnless(STRUMENTO.exists(), "App Base non è qui")
    def test_copia_uguale(self):
        r = subprocess.run([sys.executable, "-B", str(STRUMENTO), "controlla", "tidy-my-cloud"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_ogni_tema_e_ogni_pagina(self):
        with mock.patch.object(gui.Finestra, "_prima_apertura"):
            self.w.mostra()
            for ida, _nome in temi.nomi():
                impostazioni.imposta(tema=ida)
                self.gestore.applica()
                app.processEvents()
                self.assertEqual(self.gestore.adesso[0], ida)
                for i in range(len(self.w.pagine)):
                    self.w.nav.setCurrentRow(i)
                    self.assertFalse(self.w.grab().isNull())
        self.w.hide()

    def test_impostazioni_con_le_schede_dell_app(self):
        d = Impostazioni(self.w)
        self.addCleanup(d.deleteLater)
        nomi = [d.t.tabText(i) for i in range(d.t.count())]
        for n, _scheda in self.w.schede():
            self.assertIn(n, nomi)

    def test_nella_tray_non_apre_la_sessione(self):
        """Partita con il PC resta spenta: la sessione (che può chiedere la password) si apre quando la finestra si vede."""
        with mock.patch.object(gui.Finestra, "_avvio") as avvio:
            for _i in range(5):
                app.processEvents()
            avvio.assert_not_called()
            self.w._prima_apertura()
            avvio.assert_called_once_with(None)

    def test_operazione_in_corso(self):
        self.w._occupato = 1
        with mock.patch.object(gui, "chiedi_conferma", return_value=False), mock.patch.object(core.CUSTODE, "blocca_tutti") as blocca:
            self.assertFalse(self.w.puo_chiudere())
            blocca.assert_not_called()
        self.w._occupato = 0
        with mock.patch.object(core.CUSTODE, "blocca_tutti") as blocca:
            self.assertTrue(self.w.puo_chiudere())
            blocca.assert_called_once()

    def test_sessioni_protette_nei_posti_di_sempre(self):
        """Nomi, posti e sale non si toccano: chi ha già sessioni protette o nascoste deve poterle riaprire."""
        testo = (RADICE / "tidymycloud/core.py").read_text(encoding="utf-8")
        self.assertIn('caveau.Custode(SESSIONI, "tidy-my-cloud", cartella_caveau, CONF / "caveau.json"', testo)
        self.assertIn('"tidy-my-cloud-sessione-nascosta", "sessione.json")', testo)

    def test_versione_vecchia_ancora_aperta(self):
        """La finestra vecchia è un altro programma: riceve «mostra» e viene avanti."""
        nome = f"tidy-my-cloud-prova-{os.getpid()}"
        vecchia = subprocess.Popen([sys.executable, "-c", f"""
from PyQt6.QtCore import QCoreApplication
from PyQt6.QtNetwork import QLocalServer
app = QCoreApplication([])
s = QLocalServer()
assert s.listen({nome!r})
def nuova():
    c = s.nextPendingConnection()
    c.readyRead.connect(lambda: (print(bytes(c.readAll()).decode(), flush=True), app.quit()))
    if c.bytesAvailable():
        c.readyRead.emit()
s.newConnection.connect(nuova)
print("pronta", flush=True)
app.exec()
"""], stdout=subprocess.PIPE, text=True)
        self.addCleanup(vecchia.stdout.close)
        self.addCleanup(vecchia.kill)
        self.assertEqual(vecchia.stdout.readline().strip(), "pronta")
        vero = gui.QLocalSocket.connectToServer
        with mock.patch.object(gui.QLocalSocket, "connectToServer", lambda k, _n: vero(k, nome)):
            self.assertTrue(gui._versione_vecchia_aperta())
        self.assertEqual(vecchia.communicate(timeout=10)[0].strip(), "mostra")


class Aggiornamento(unittest.TestCase):
    def test_scelte_della_0_13(self):
        """Lingua, barra del sistema, icona ed esclusioni della versione di prima, lette dalla nuova."""
        with tempfile.TemporaryDirectory() as d:
            c = Path(d) / "conf"
            c.mkdir()
            (c / "lingua.json").write_text(json.dumps({"lingua": "de"}))
            (c / "impostazioni.json").write_text(json.dumps({"barra_sistema": True, "esclusioni": {"schemi": ["Foto"]}, "cartella_caveau": d}))
            r = subprocess.run([sys.executable, "-B", str(RADICE / "tidy-my-cloud"), "opzioni"], capture_output=True, text=True, timeout=60,
                               env={**{k: v for k, v in os.environ.items() if k != "TIDY_MY_CLOUD_CONF"}, "TMC_CONF": str(c), "TMC_DATI": d, "HOME": d, "XDG_CONFIG_HOME": d, "ERASER_LINGUA": ""})
            self.assertEqual(r.returncode, 0, r.stderr)
            voci = json.loads(r.stdout)["options"]
            valori = {o["id"]: o["value"] for o in voci}
            self.assertIn("Sprache", [o["label"] for o in voci])           # anche i testi, dalla prima apertura
            self.assertEqual((valori["lingua"], valori["barra"]), ("de", "sistema"))
            self.assertIn("Foto", (c / "impostazioni.json").read_text())


if __name__ == "__main__":
    unittest.main()
