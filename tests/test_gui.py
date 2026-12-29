"""Prove della finestra senza schermo: cartelle temporanee, nessun cloud, nessun cestino vero."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("ERASER_LINGUA", "it")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="tidymycloud-gui-")
for _var, _nome in (("TMC_DATI", "dati"), ("TMC_CONF", "conf"), ("CAVEAU_APERTI", "aperti"),
                    ("RCLONE_CONFIG", "rclone-vuoto.conf")):
    os.environ.setdefault(_var, os.path.join(_TMP, _nome))
Path(os.environ["RCLONE_CONFIG"]).touch()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from PyQt6.QtCore import QProcess
    from PyQt6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "serve PyQt6")
class TestFinestra(unittest.TestCase):
    def setUp(self):
        from tidymycloud import core, gui
        self.core, self.gui = core, gui
        self.app = QApplication.instance() or QApplication(sys.argv[:1])
        from tidymycloud.base import impostazioni, temi
        impostazioni.imposta(cerca_aggiornamenti=False, chiudi_in_tray=False)
        self.gestore = getattr(self.app, "_temi", None) or temi.avvia(self.app)
        self.detto = []
        for nome, finto in (("messaggio", lambda _p, t, _e=False: self.detto.append(t)),
                            ("chiedi_conferma", lambda *a, **_k: self.detto.append(a[2]) or True)):
            p = mock.patch.object(gui, nome, finto)
            p.start()
            self.addCleanup(p.stop)
        self.radice = Path(tempfile.mkdtemp(prefix="tmc-gui-"))
        for n in ("a", "b"):
            (self.radice / n).mkdir()
            (self.radice / n / "uguale.txt").write_text("ciao")
        self.s = core.Sessione.nuova(f"g{self.id().rsplit('.', 1)[-1]}", str(self.radice))
        tmp = self.s.dir / "inv.tmp"
        self.s.registra_inventario(tmp, core.scansiona_locale(self.radice, tmp))
        self.s.completa_hash_locali()
        gui.Finestra.sessione_chiesta = self.s.nome
        self.w = gui.Finestra(self.gestore)
        self.w.mostra()
        self.addCleanup(self.chiudi)
        self.aspetta(lambda: self.w.analisi is not None)
        self.s = self.w.sess

    def chiudi(self):
        self.w.esci()

    def aspetta(self, vero, secondi=10):
        fine = time.time() + secondi
        while not vero() and time.time() < fine:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(vero(), "tempo scaduto")

    def test_chiudere_durante_un_operazione_sul_pc(self):
        pag, finito = self.w.pagine[6], []

        def lento(percorsi):
            time.sleep(0.5)
            finito.append(len(percorsi))
            return len(percorsi), []
        with mock.patch.object(self.core.sistema, "nel_cestino", lento):
            pag.avvia(False)
            self.assertEqual(pag.proc, "locale")
            self.assertTrue(self.w.esci())
        self.assertEqual(finito, [1])                       # il blocco in corso è arrivato in fondo
        self.assertFalse(any(x.isRunning() for x in self.w._lavori))
        self.assertTrue(self.core.Sessione.apri(self.s.nome).d["esecuzione"]["avviata"])

    def test_ferma_non_resta_per_la_volta_dopo(self):
        pag = self.w.pagine[6]
        self.s.d["istruzioni"] = "x"
        self.s.imposta_regola("a", "z")
        self.w._piano = None
        pag._ferma_dopo = True
        pag.avvia(True)
        self.aspetta(lambda: pag.proc is None and not self.w._occupato)
        self.assertEqual(pag.fatti, {o["id"] for o in pag.ops})

    def test_nomi_con_simboli_nella_console(self):
        pag = self.w.pagine[6]
        pag._log("▶ Sposta <vecchi> & foto\nseconda riga", self.gui.CYA)
        self.assertIn("▶ Sposta <vecchi> & foto\nseconda riga", pag.console.toPlainText().replace("\u2028", "\n"))

    def test_avviso_cartelle_illeggibili_sul_pc(self):
        self.s.d["inventario"]["avvisi"] = ["ERROR : privata: Permission denied"]
        pag = self.w.pagine[0]
        pag.aggiorna()
        self.assertIn("privata", pag.avvisi.text())

    def test_programma_che_non_parte(self):
        esiti = []
        p = QProcess()
        self.gui.avvia_processo(p, ["/non/esiste/rclone"], lambda c, st: esiti.append((c, st)))
        self.aspetta(lambda: esiti)
        self.assertEqual(esiti, [(-1, QProcess.ExitStatus.CrashExit)])

    def test_percorso_non_valido_scritto_a_mano(self):
        self.assertEqual(self.w.cartelle_scritte(["../fuori", " a ", "a", ""]), ["a"])

    def test_una_operazione_alla_volta(self):
        self.w.occupato(True)
        self.w.pagine[0].riscansiona(["a"])
        self.w.pagine[6].avvia(False)
        self.w.occupato(False)
        self.assertEqual(len(self.detto), 2)
        self.assertIsNone(self.s.d["esecuzione"])

    def test_prima_sessione_scelta_anche_in_arabo(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication, QDialog
        QApplication.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.addCleanup(QApplication.setLayoutDirection, Qt.LayoutDirection.LeftToRight)
        d = self.gui.DialogoSessioni(self.w)
        self.addCleanup(QDialog.close, d)
        self.assertEqual(d.tab.dato_selezionato(), self.s.nome)

    def test_eliminare_la_sessione_aperta(self):
        from PyQt6.QtWidgets import QDialog
        d = self.gui.DialogoSessioni(self.w)
        self.addCleanup(QDialog.close, d)
        with mock.patch.object(d.tab, "dato_selezionato", lambda: self.s.nome):
            d.elimina()
        self.assertIsNone(self.w.sess)
        self.assertFalse(self.s.dir.exists())

    def test_risposta_sbagliata_non_si_perde(self):
        pag = self.w.pagine[2]
        pag.incolla.setPlainText("non è JSON")
        pag.importa()
        self.assertEqual(pag.incolla.toPlainText(), "non è JSON")
        pag.incolla.setPlainText(json.dumps({"spostamenti": [{"da": "a", "a": "z"}], "note": None}))
        pag.importa()
        self.assertEqual(pag.incolla.toPlainText(), "")

    def test_chiudi_tutto_dalle_impostazioni(self):
        """La sessione protetta in uso si lascia prima di richiuderla: un salvataggio dopo non deve ricreare la cartella in chiaro."""
        if self.core.caveau.disponibile():
            self.skipTest("gocryptfs o FUSE mancano")
        nome = self.s.nome
        self.core.CUSTODE.proteggi(nome, "password", password="x" * 12)
        self.w.apri_sessione(self.core.Sessione.apri(nome))
        self.aspetta(lambda: self.w.analisi is not None)
        aperte, punto = self.gui.Aperte(self.w), self.core.CUSTODE.punto(nome)
        self.w._occupato = 1
        aperte.blocca_tutti()
        self.assertTrue(self.core.CUSTODE.aperto(nome))
        self.w._occupato = 0
        aperte.blocca_tutti()
        self.assertFalse(self.core.CUSTODE.aperto(nome))
        self.assertIsNone(self.w.sess)
        for i in range(len(self.w.pagine)):
            self.w.nav.setCurrentRow(i)
        self.w.puo_chiudere()
        self.assertFalse(punto.exists())


if __name__ == "__main__":
    unittest.main()
