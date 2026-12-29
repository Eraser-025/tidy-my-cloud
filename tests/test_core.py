"""Test del motore con dati finti: nessuna rete, nessun cloud, nessun rclone.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp(prefix="tidymycloud-test-")
os.environ.setdefault("ERASER_LINGUA", "it")
os.environ["TMC_DATI"] = os.path.join(TMP, "dati")
os.environ["TMC_CONF"] = os.path.join(TMP, "conf")
os.environ["RCLONE_CONFIG"] = os.path.join(TMP, "rclone-vuoto.conf")   # mai i cloud veri
Path(os.environ["RCLONE_CONFIG"]).write_text("")
os.environ["CAVEAU_APERTI"] = os.path.join(TMP, "aperti")                # caveau di prova
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tidymycloud import core  # noqa: E402

# password finte dei test (costanti: il controllo anti-segreti non le scambia per vere)
PW_LUNGA = "password-lunga"
PW_PRIMA = "prima-password"
PW_SECONDA = "seconda-password"
PW_TERZA = "terza-password"
PW_QUARTA = "quarta-password"
PW_QUINTA = "quinta-password"
PW_SBAGLIATA = "sbagliata!!"


def voce(p, s, h, t="2015-01-01T00:00:00Z"):
    return {"Path": p, "Name": p.rsplit("/", 1)[-1], "Size": s, "ModTime": t, "IsDir": False,
            "Hashes": {"quickxor": h}}


INVENTARIO = [
    voce("Backup telefono/Nexus 5/DCIM/IMG_1.jpg", 100, "h1"),
    voce("Backup telefono/Nexus5 copia/DCIM/IMG_1.jpg", 100, "h1"),
    voce("Backup telefono/Nexus5 copia/DCIM/IMG_9.jpg", 50, "h9"),
    voce("PC Dell/tesi.doc", 10, "ht"),
    voce("Roba/tesi.doc", 10, "ht"),
    voce("Roba/Thumbs.db", 3, "hz"),
    voce("A/foto.jpg", 5, "ha"),
    voce("B/foto.jpg", 6, "hb"),
]


class TestMotore(unittest.TestCase):
    def setUp(self):
        self.s = core.Sessione.nuova(f"t{self.id().rsplit('.', 1)[-1]}", "Finto:")
        tmp = self.s.dir / "inv.tmp"
        tmp.write_text(json.dumps(INVENTARIO))
        self.s.registra_inventario(tmp)

    def risposta(self, spost, **extra):
        d = {"spostamenti": spost, "da_decidere": [], "preferisci_tenere": []}
        d.update(extra)
        return "```json\n" + json.dumps(d) + "\n```"

    def test_analisi(self):
        a = self.s.analisi()
        self.assertEqual(len(a.gruppi), 2)
        self.assertEqual(a.recuperabile, 110)
        self.assertEqual([f.p for f in a.spazzatura], ["Roba/Thumbs.db"])
        self.assertEqual([n for n, _ in a.omonimi], ["foto.jpg"])
        self.assertIn("telefono: Nexus 5", a.testo)

    def test_risposta_scarta_cartelle_inventate(self):
        err = self.s.applica_risposta(self.risposta([{"da": "Inventata", "a": "X"},
                                                     {"da": "PC Dell", "a": "Vecchi PC/Dell"}]), "manuale")
        self.assertEqual([r["da"] for r in self.s.d["regole"]], ["PC Dell"])
        self.assertTrue(any("Inventata" in e for e in err))
        # la risposta resta in sessione: niente nuove richieste
        self.assertIsNotNone(core.Sessione.apri(self.s.nome).risposta_salvata())

    def test_regola_manuale_vince_su_ia(self):
        self.s.imposta_regola("PC Dell", "Vecchi PC/Dell Inspiron")
        self.s.applica_risposta(self.risposta([{"da": "PC Dell", "a": "Altro"}]), "manuale")
        self.assertEqual(self.s.regola_di("PC Dell")["a"], "Vecchi PC/Dell Inspiron")

    def test_preferisci_tenere(self):
        self.s.applica_risposta(self.risposta([], preferisci_tenere=["Backup telefono/Nexus5 copia"]), "m")
        pl = self.s.piano()
        self.assertIn("Backup telefono/Nexus 5/DCIM/IMG_1.jpg", [x[0] for x in pl.elimina])

    def test_identici_uniti_non_sono_conflitto(self):
        self.s.applica_risposta(self.risposta([
            {"da": "Backup telefono/Nexus 5", "a": "Vecchi telefoni/Nexus 5"},
            {"da": "Backup telefono/Nexus5 copia", "a": "Vecchi telefoni/Nexus 5"}]), "m")
        g = next(g for g in self.s.analisi().gruppi if g.s == 100)
        self.s.d["doppioni"][g.chiave] = {"tieni": [f.p for f in g.files]}   # "tieni tutte"
        pl = self.s.piano()
        self.assertEqual(pl.conflitti, {})
        self.assertTrue(pl.eseguibile)

    def test_conflitto_blocca_poi_rinomina(self):
        self.s.applica_risposta(self.risposta([{"da": "A", "a": "Unita"}, {"da": "B", "a": "Unita"}]), "m")
        pl = self.s.piano()
        self.assertIn("Unita/foto.jpg", pl.conflitti)
        self.assertFalse(pl.eseguibile)
        with self.assertRaises(core.Errore):
            core.inizia_esecuzione(self.s, {})
        self.s.d["conflitti"]["Unita/foto.jpg"] = "rinomina"
        pl = self.s.piano()
        self.assertTrue(pl.eseguibile)
        self.assertEqual(pl.rinomina, [("B/foto.jpg", "B/foto (2).jpg")])
        self.assertEqual(pl.finale["B/foto.jpg"], "Unita/foto (2).jpg")

    def test_destinazione_dentro_cartella_spostata(self):
        self.s.applica_risposta(self.risposta([{"da": "A", "a": "B/A"}, {"da": "B", "a": "Z"}]), "m")
        self.assertTrue(self.s.piano().errori)

    def test_esecuzione_congelata_e_ripresa(self):
        self.s.applica_risposta(self.risposta([{"da": "PC Dell", "a": "Vecchi PC/Dell"}]), "m")
        ex = core.inizia_esecuzione(self.s, {"doppioni": True, "spostamenti": True})
        core.segna_fatta(self.s, ex["ops"][0]["id"])
        # "riavvio": la sessione riletta da disco riprende la stessa esecuzione
        s2 = core.Sessione.apri(self.s.nome)
        ex2 = core.inizia_esecuzione(s2, {"doppioni": False})
        self.assertEqual(ex2["ops"], ex["ops"])
        self.assertEqual(ex2["fatti"], [ex["ops"][0]["id"]])
        for op in ex2["ops"][1:]:
            core.segna_fatta(s2, op["id"])
        with self.assertRaises(core.Errore):   # già eseguita: serve una nuova scansione
            core.inizia_esecuzione(s2, {})
        self.assertTrue((s2.dir / ("annulla_spostamenti.cmd" if core.sistema.WINDOWS
                                   else "annulla_spostamenti.sh")).exists())

    def test_sessione_danneggiata_usa_copia(self):
        self.s.d["note_ia"] = "prima"
        self.s.salva()
        self.s.d["note_ia"] = "dopo"
        self.s.salva()
        self.s.file.write_text("{rotto")
        s2 = core.Sessione.apri(self.s.nome)
        self.assertEqual(s2.d["note_ia"], "prima")

    def test_operazioni_e_elenco_eliminati(self):
        self.s.d["spazzatura"]["attiva"] = True
        pl = self.s.piano()
        ops = core.operazioni(self.s, pl, {"doppioni": True, "spostamenti": True})
        self.assertEqual(ops[0]["args"][:2], ["delete", "Finto:"])
        self.assertIn("Roba/Thumbs.db", core.leggi_elenco(ops[0]["args"][-1]))

    def test_scansione_con_avvisi_e_incompleta(self):
        s = core.Sessione.nuova("tscan", "Finto:")
        s.scansione_parziale.write_text(json.dumps(INVENTARIO))
        self.assertTrue(s.scansione_recuperabile())
        s.registra_inventario(s.scansione_parziale, ["ERROR : Vault personale: error listing"])
        self.assertEqual(s.d["inventario"]["file"], len(INVENTARIO))
        self.assertEqual(len(s.d["inventario"]["avvisi"]), 1)
        self.assertFalse(s.scansione_recuperabile())
        # rclone finito con errori: manca solo la "]" finale -> si ripara
        s.scansione_parziale.write_text("[\n" + ",\n".join(json.dumps(v) for v in INVENTARIO[:3]) + "\n")
        # più recente dell'inventario anche su un disco veloce (stessa ora di modifica)
        m = s.inv.stat().st_mtime
        os.utime(s.scansione_parziale, (m + 5, m + 5))
        self.assertFalse(s.scansione_recuperabile())     # potrebbe essere stata interrotta: ogni voce è intera
        s.segna_scansione_finita()
        self.assertTrue(s.scansione_recuperabile())
        s.registra_inventario(s.scansione_parziale)
        self.assertEqual(s.d["inventario"]["file"], 3)
        s.scansione_parziale.write_text('[{"Path": "a"')       # interrotta a metà
        with self.assertRaises(core.Errore):
            s.registra_inventario(s.scansione_parziale)
        self.assertEqual(s.d["inventario"]["file"], 3)   # l'inventario buono resta

    def test_nessuna_copia(self):
        g = next(g for g in self.s.analisi().gruppi if g.s == 100)
        self.s.d["doppioni"][g.chiave] = {"tieni": [], "nessuna": True}
        pl = self.s.piano()
        eliminati = {x[0]: x[1] for x in pl.elimina}
        for f in g.files:
            self.assertIn("TUTTE", eliminati[f.p])

    def test_riscansione_cartella(self):
        nuova = self.s.dir / "c.json"
        nuova.write_text(json.dumps([voce("Documenti/nuovo.doc", 7, "hn")]))   # tesi.doc cancellata a mano
        prima, dopo = self.s.unisci_scansione_cartella("PC Dell", nuova)
        self.assertEqual((prima, dopo), (1, 1))
        percorsi = {f.p for f in self.s.files()}
        self.assertIn("PC Dell/Documenti/nuovo.doc", percorsi)
        self.assertNotIn("PC Dell/tesi.doc", percorsi)
        self.assertEqual(len(self.s.analisi(ricalcola=True).gruppi), 1)   # tesi.doc non è più doppia
        # cartella sparita del tutto
        self.s.unisci_scansione_cartella("Roba", non_trovata=True)
        self.assertFalse(any(p.startswith("Roba/") for p in (f.p for f in self.s.files())))
        self.assertEqual(len(self.s.d["inventario"]["aggiornamenti"]), 2)

    def test_togli_dall_inventario(self):
        self.s.d["omonimi_elimina"] = ["A/foto.jpg"]
        self.s.togli_dall_inventario(["A/foto.jpg", "Roba/Thumbs.db"])
        percorsi = {f.p for f in self.s.files()}
        self.assertNotIn("A/foto.jpg", percorsi)
        self.assertEqual(self.s.d["inventario"]["file"], len(INVENTARIO) - 2)
        self.assertEqual(self.s.d["omonimi_elimina"], [])

    def test_senza_altre_copie(self):
        self.assertEqual(core.senza_altre_copie(self.s, ["Roba/tesi.doc"]), (0, 0))
        self.assertEqual(core.senza_altre_copie(self.s, ["Roba/tesi.doc", "PC Dell/tesi.doc"]), (0, 1))
        self.assertEqual(core.senza_altre_copie(self.s, ["A/foto.jpg"]), (1, 0))

    def test_inventario_bloccato_durante_esecuzione(self):
        core.inizia_esecuzione(self.s, {"doppioni": True})
        with self.assertRaises(core.Errore):
            self.s.togli_dall_inventario(["A/foto.jpg"])




@unittest.skipIf(core.caveau.disponibile(), "gocryptfs/FUSE non disponibili")
class TestProtetti(unittest.TestCase):
    """Sessioni protette con gocryptfs vero (password; la chiave FIDO2 va provata a mano)."""

    def tearDown(self):
        core.CUSTODE.blocca_tutti()

    def _sessione(self, nome):
        s = core.Sessione.nuova(nome, "Finto:")
        s.d["regole"] = [{"prova": "segreta"}]
        s.salva()
        (s.dir / "inventario.json").write_text(json.dumps(INVENTARIO))
        return s

    def test_proteggi_blocca_togli(self):
        s = self._sessione("prot-uno")
        mp, chiave = core.CUSTODE.proteggi(s.nome, "password", password=PW_LUNGA)
        self.assertRegex(chiave, r"^([0-9a-f]{8}-){7}[0-9a-f]{8}$")
        self.assertEqual([x.name for x in (core.SESSIONI / s.nome).iterdir()], ["caveau.json"])
        s2 = core.Sessione.apri(s.nome)
        self.assertTrue(s2.protetta)
        self.assertEqual(s2.dir, mp)
        self.assertEqual(s2.d["regole"], [{"prova": "segreta"}])
        self.assertTrue(s2.inv.exists())
        voce_el = next(x for x in core.Sessione.elenco() if x["nome"] == s.nome)
        self.assertTrue(voce_el["aperta"])
        self.assertEqual(voce_el["remote"], "Finto:")
        # chiusa: illeggibile, l'ultima sessione chiede di sbloccare
        self.assertTrue(core.CUSTODE.blocca(s.nome))
        with self.assertRaises(core.Bloccato):
            core.Sessione.apri(s.nome)
        with self.assertRaises(core.Bloccato):
            core.Sessione.ultima()
        self.assertIsInstance(core.Bloccato(s.nome), core.Errore)
        cif = Path(core.CUSTODE.protezione(s.nome)["cifrato"])
        self.assertFalse(any("segreta".encode() in f.read_bytes() for f in cif.rglob("*") if f.is_file()))
        self.assertFalse(any("sessione.json" in str(f) for f in cif.rglob("*")))
        with self.assertRaisesRegex(core.Errore, "password sbagliata"):
            core.CUSTODE.sblocca(s.nome, password=PW_SBAGLIATA)
        with self.assertRaisesRegex(core.Errore, "esiste già"):
            core.Sessione.nuova(s.nome, "Finto:")
        core.CUSTODE.sblocca(s.nome, recupero=chiave)
        s3 = core.Sessione.apri(s.nome)
        s3.d["regole"].append({"prova": "dopo"})
        s3.salva()
        # di nuovo in chiaro
        core.CUSTODE.togli(s.nome)
        self.assertIsNone(core.CUSTODE.protezione(s.nome))
        self.assertFalse(cif.exists())
        s4 = core.Sessione.apri(s.nome)
        self.assertFalse(s4.protetta)
        self.assertEqual(len(s4.d["regole"]), 2)

    def test_nascosta_ed_elimina(self):
        s = self._sessione("prot-nascosta")
        core.CUSTODE.proteggi(s.nome, "password", password=PW_LUNGA, nascosto=True)
        self.assertFalse((core.SESSIONI / s.nome).exists())
        core.Sessione.apri(s.nome).segna_ultima()
        self.assertEqual(core.ULTIMA.read_text().strip(), "")      # il nome non resta in giro
        self.assertNotIn(s.nome, [x["nome"] for x in core.Sessione.elenco()])
        core.CUSTODE.blocca(s.nome)
        self.assertTrue(core.CUSTODE.protezione(s.nome)["nascosto"])
        self.assertIsNone(core.CUSTODE.protezione("prot-Nascosta"))
        core.CUSTODE.mostra(s.nome)
        self.assertIn(s.nome, [x["nome"] for x in core.Sessione.elenco()])
        cif = Path(core.CUSTODE.protezione(s.nome)["cifrato"])
        core.Sessione.elimina(s.nome)
        self.assertIsNone(core.CUSTODE.protezione(s.nome))
        self.assertFalse(cif.exists())

    def test_recupero_sbagliato_con_un_nome_leggibile_per_caso(self):
        s = self._sessione("prot-caso")
        _mp, chiave = core.CUSTODE.proteggi(s.nome, "password", password=PW_PRIMA)
        core.CUSTODE.blocca(s.nome)
        vero = core.caveau.monta

        def monta(cif, mp, *a, **k):            # la chiave sbagliata fa comparire un nome senza senso
            vero(cif, mp, *a, **k)
            (Path(mp) / "nome a caso").write_text("")
        with mock.patch.object(core.caveau, "monta", monta), self.assertRaisesRegex(core.Errore, "recupero sbagliata"):
            core.CUSTODE.cambia_password(s.nome, nuova=PW_SECONDA, recupero="0" * 8 + chiave[8:])
        core.CUSTODE.sblocca(s.nome, password=PW_PRIMA)       # la password di prima vale ancora

    def test_password_recupero_e_metodo(self):
        s = self._sessione("prot-cambi")
        _mp, chiave = core.CUSTODE.proteggi(s.nome, "password", password=PW_PRIMA)
        core.CUSTODE.blocca(s.nome)
        core.CUSTODE.cambia_password(s.nome, PW_PRIMA, PW_SECONDA)
        with self.assertRaisesRegex(core.Errore, "password sbagliata"):
            core.CUSTODE.cambia_password(s.nome, PW_PRIMA, PW_TERZA)
        core.CUSTODE.cambia_password(s.nome, nuova=PW_TERZA, recupero=chiave)
        sbagliata = "0" * 8 + chiave[8:]
        with self.assertRaisesRegex(core.Errore, "recupero sbagliata"):
            core.CUSTODE.sblocca(s.nome, recupero=sbagliata)
        with self.assertRaisesRegex(core.Errore, "recupero sbagliata"):
            core.CUSTODE.cambia_password(s.nome, nuova=PW_QUARTA, recupero=sbagliata)
        core.CUSTODE.sblocca(s.nome, password=PW_TERZA)       # il recupero sbagliato non ha rovinato niente
        nuova_chiave = core.CUSTODE.cambia_metodo(s.nome, "password", password=PW_QUINTA)
        self.assertNotEqual(nuova_chiave, chiave)
        self.assertTrue(core.CUSTODE.aperto(s.nome))
        core.CUSTODE.rinomina(s.nome, "prot-cambi-2")
        core.CUSTODE.sblocca("prot-cambi-2", recupero=nuova_chiave)
        self.assertEqual(core.Sessione.apri("prot-cambi-2").d["regole"], [{"prova": "segreta"}])
        core.Sessione.elimina("prot-cambi-2")
        self.assertIsNone(core.CUSTODE.protezione("prot-cambi-2"))


class TestCaveauTesti(unittest.TestCase):
    """Le risposte di cppcryptfsctl (Windows) lette su qualunque sistema."""

    def test_chiave_di_recupero_di_cppcryptfs(self):
        testo = ("Reading password from stdin\n\nYour master key is as follows.  Keep it in a safe place.\n\n"
                 "    d7c1e136-e7f872e9-458a7e83-15b37953-\n    8b3b6eb2-4e5138fe-52ec865a-452406bc\n")
        self.assertEqual(core.caveau._chiave_da_testo(testo),
                         "d7c1e136-e7f872e9-458a7e83-15b37953-8b3b6eb2-4e5138fe-52ec865a-452406bc")
        self.assertEqual(core.caveau._chiave_da_testo("password incorrect"), "")

    def test_errori_di_cppcryptfs(self):
        self.assertEqual(str(core.caveau._errore_ctl("cppcryptfs: Password incorrect\n", "sblocco")), "password sbagliata")
        self.assertIn("Mount point", str(core.caveau._errore_ctl("cppcryptfs: Mount point X is already in use.", "sblocco")))


if __name__ == "__main__":
    unittest.main()


class TestRispostaIA(unittest.TestCase):
    def setUp(self):
        self.s = core.Sessione.nuova(f"ia{self.id().rsplit('.', 1)[-1]}", "Finto:")
        tmp = self.s.dir / "inv.tmp"
        tmp.write_text(json.dumps(INVENTARIO))
        self.s.registra_inventario(tmp)

    def test_richiesta_incollata_per_sbaglio(self):
        prompt = self.s.prompt()
        with self.assertRaisesRegex(core.Errore, "RICHIESTA"):
            core.estrai_json(prompt)
        self.assertTrue(core.e_la_richiesta(prompt))

    def test_richiesta_piu_risposta(self):
        risposta = json.dumps({"spostamenti": [{"da": "PC Dell", "a": "Vecchi PC/Dell"}]})
        dec = core.estrai_json(self.s.prompt() + "\n\nRisposta:\n" + risposta + "\nfine")
        self.assertEqual(dec["spostamenti"][0]["da"], "PC Dell")

    def test_risposta_vuota_non_cancella_le_regole(self):
        self.s.applica_risposta(json.dumps({"spostamenti": [{"da": "PC Dell", "a": "Vecchi PC/Dell"}]}), "m")
        with self.assertRaises(core.Errore):
            self.s.applica_risposta(json.dumps({"spostamenti": [{"da": "Inventata", "a": "X"}]}), "m")
        self.assertEqual([r["da"] for r in self.s.d["regole"]], ["PC Dell"])

    def test_destinazione_da_decidere_non_e_uno_spostamento(self):
        err = self.s.applica_risposta(json.dumps({"spostamenti": [
            {"da": "PC Dell", "a": "Vecchi PC/Dell"},
            {"da": "Roba", "a": "da_decidere/Roba", "motivo": "non so"}]}), "m")
        self.assertEqual([r["da"] for r in self.s.d["regole"]], ["PC Dell"])
        self.assertEqual(self.s.d["da_decidere"], [{"cartella": "Roba", "domanda": "non so"}])
        self.assertTrue(any("da_decidere" in e for e in err))

    def test_risposta_salvata_ignora_la_richiesta(self):
        self.s.d["ia"]["risposte"][self.s.chiave_prompt()] = {"testo": self.s.prompt(), "provider": "manuale"}
        self.assertIsNone(self.s.risposta_salvata())


class TestCartellaLocale(unittest.TestCase):
    def setUp(self):
        self.radice = Path(tempfile.mkdtemp(prefix="tmc-locale-"))
        grande = os.urandom(299_999) + b"g"      # fine fissa: a caso, 1 volta su 256 era «x» e «diverso» diventava uguale
        for rel, dati in {"a/uno.bin": grande, "b/copia.bin": grande,
                          "b/diverso.bin": grande[:-1] + b"x",          # stessa dimensione, contenuto diverso
                          "c/piccolo.txt": b"ciao", "c/piccolo2.txt": b"ciao",
                          "c/unico.txt": b"solo io", ".Trash-1000/files/vecchio.txt": b"ciao"}.items():
            f = self.radice / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(dati)
        try:
            (self.radice / "collegamento").symlink_to(self.radice / "a")     # da saltare
        except OSError:
            pass          # Windows senza permesso per i collegamenti simbolici
        self.s = core.Sessione.nuova(f"loc{self.id().rsplit('.', 1)[-1]}", str(self.radice))
        self.scansiona()

    def scansiona(self):
        tmp = self.s.dir / "inv.tmp"
        self.avvisi = core.scansiona_locale(self.s.remote, tmp)
        self.s.registra_inventario(tmp, self.avvisi)

    def test_riconosciuta_come_locale(self):
        self.assertTrue(self.s.locale)
        self.assertEqual(self.s.tipo, "locale")
        self.assertTrue(core.e_locale("/home/x"))
        self.assertTrue(core.e_locale("~/Documenti"))
        self.assertFalse(core.e_locale("Marco-Live:Cartella/sotto"))
        self.assertEqual(core.cestino_di(self.s), "cestino del PC")
        with self.assertRaises(core.Errore):
            core.comando_scansione(str(self.radice))      # niente rclone per le cartelle del PC

    def test_percorsi_windows(self):
        with mock.patch.object(core.sistema, "WINDOWS", True):
            self.assertTrue(core.e_locale(r"C:\Users\io\OneDrive"))
            self.assertTrue(core.e_locale("D:/Foto"))
            self.assertTrue(core.e_locale(r"\\nas\condivisa"))
            self.assertFalse(core.e_locale("OneDrive:Foto"))
        with mock.patch.object(core.sistema, "WINDOWS", False):
            self.assertFalse(core.e_locale("C:"))  # su Linux «C:» è un remote rclone chiamato C

    def test_scansione_salta_cestino_e_collegamenti(self):
        percorsi = sorted(f.p for f in self.s.files())
        self.assertEqual(percorsi, ["a/uno.bin", "b/copia.bin", "b/diverso.bin", "c/piccolo.txt",
                                    "c/piccolo2.txt", "c/unico.txt"])

    def test_hash_solo_dove_serve(self):
        self.assertEqual(self.s.hash_mancanti(), 5)
        n = self.s.completa_hash_locali()
        self.assertEqual(n, 4)          # diverso.bin non coincide nemmeno nell'impronta veloce
        a = self.s.analisi(ricalcola=True)
        gruppi = sorted(sorted(f.p for f in g.files) for g in a.gruppi)
        self.assertEqual(gruppi, [["a/uno.bin", "b/copia.bin"], ["c/piccolo.txt", "c/piccolo2.txt"]])
        self.assertEqual(self.s.hash_mancanti(), 1)
        self.assertTrue(self.s.d["inventario"]["hash_completi"])

    def test_file_solo_online_mai_aperti(self):
        # OneDrive su Windows: un file «solo online» viene segnato in scansione e non viene mai aperto
        online = lambda st: st.st_size == 300_000       # noqa: E731 - i tre file grandi sono «online»
        with mock.patch.object(core.sistema, "attributi_online", online):
            self.scansiona()
        aperti = []
        vero_open = open

        def spia(f, *a, **k):
            aperti.append(str(f))
            return vero_open(f, *a, **k)
        with mock.patch("builtins.open", spia):
            self.s.completa_hash_locali()
        self.assertFalse([x for x in aperti if x.endswith(".bin")])
        self.assertEqual(self.s.d["inventario"]["solo_online"], 3)
        gruppi = [sorted(f.p for f in g.files) for g in self.s.analisi(ricalcola=True).gruppi]
        self.assertEqual(gruppi, [["c/piccolo.txt", "c/piccolo2.txt"]])

    def test_ricontrollo_prima_di_aprire(self):
        with mock.patch.object(core.sistema, "solo_online", lambda p: str(p).endswith(".bin")):
            self.s.completa_hash_locali()
        gruppi = [sorted(f.p for f in g.files) for g in self.s.analisi(ricalcola=True).gruppi]
        self.assertEqual(gruppi, [["c/piccolo.txt", "c/piccolo2.txt"]])

    def test_fermato_e_ripreso(self):
        self.s.completa_hash_locali(fermati=lambda: True)
        self.assertFalse(self.s.d["inventario"]["hash_completi"])
        self.s.completa_hash_locali()
        self.assertEqual(len(self.s.analisi(ricalcola=True).gruppi), 2)

    def test_esecuzione_completa_e_annulla(self):
        self.s.completa_hash_locali()
        self.s.imposta_regola("b", "Archivio/b")
        self.s.imposta_regola("c", "a")               # unione con una cartella che esiste già
        cestino = self.radice.parent / (self.radice.name + "-cestino")
        cestino.mkdir()

        def finto_cestino(percorsi):
            for p in percorsi:
                os.rename(p, cestino / Path(p).name)
            return len(percorsi), []
        pl = self.s.piano()
        self.assertTrue(pl.eseguibile, pl.conflitti)
        ex = core.inizia_esecuzione(self.s, {"doppioni": True, "spostamenti": True, "vuote": True})
        righe = []
        with mock.patch.object(core.sistema, "nel_cestino", finto_cestino):
            for op in ex["ops"]:
                self.assertEqual(op["programma"], "locale")
                self.assertEqual(core.esegui_locale(self.s, op, False, righe.append), 0, righe)
                core.segna_fatta(self.s, op["id"])
        resta = sorted(f.relative_to(self.radice).as_posix() for f in self.radice.rglob("*")
                       if f.is_file() and ".Trash" not in str(f) and not f.is_symlink())
        self.assertEqual(len(resta) + len(list(cestino.iterdir())), 6)
        self.assertIn("Archivio/b/diverso.bin", resta)
        self.assertFalse((self.radice / "c").exists())           # unita e poi tolta perché vuota
        rimessi, problemi = core.annulla_spostamenti(self.s, righe.append)
        self.assertEqual(problemi, 0)
        self.assertTrue((self.radice / "b/diverso.bin").exists())
        self.assertFalse((self.radice / "Archivio").exists())

    def test_unione_non_sovrascrive(self):
        (self.radice / "d").mkdir()
        (self.radice / "d/unico.txt").write_text("io sono diverso")
        righe = []
        n = core.esegui_locale(self.s, {"azione": "sposta", "args": ["d", "c"]}, False, righe.append)
        self.assertEqual(n, 1)
        self.assertEqual((self.radice / "c/unico.txt").read_bytes(), b"solo io")
        self.assertTrue((self.radice / "d/unico.txt").exists())

    def test_percorsi_fuori_rifiutati(self):
        lista = self.s.dir / "fuori.txt"
        lista.write_text("../../etc/passwd\n")
        righe = []
        n = core.esegui_locale(self.s, {"azione": "cestino", "args": [str(lista)]}, True, righe.append)
        self.assertEqual(n, 1)
        self.assertIn("fuori dalla cartella", righe[0])
        with self.assertRaises(core.Errore):
            core.esegui_locale(self.s, {"azione": "rinomina", "args": ["c/unico.txt", "../fuori.txt"]})

    def _elimina(self, percorsi):
        tolti = []
        with mock.patch.object(core.sistema, "nel_cestino", lambda p: (tolti.extend(p), (len(p), []))[1]):
            try:
                core.elimina_subito(self.s, percorsi)
            except core.Errore as e:
                return tolti, str(e)
        return tolti, ""

    def test_copia_da_tenere_sparita_o_cambiata(self):
        self.s.completa_hash_locali()
        self.assertEqual(len(self._elimina(["c/piccolo2.txt"])[0]), 1)       # la copia c'è: si elimina
        self.scansiona()
        self.s.completa_hash_locali()
        tenuta = self.radice / "a/uno.bin"
        st = tenuta.stat()
        tenuta.write_bytes(b"z" * st.st_size)                                # stessa dimensione, riscritta dopo
        os.utime(tenuta, (st.st_atime, st.st_mtime + 60))
        tolti, errore = self._elimina(["b/copia.bin"])
        self.assertEqual(tolti, [])
        self.assertIn("a/uno.bin", errore)
        tenuta.unlink()
        self.assertEqual(self._elimina(["b/copia.bin"])[0], [])
        self.assertTrue((self.radice / "b/copia.bin").exists())
        # eliminarle tutte e due è una scelta esplicita (già confermata): non si blocca
        self.assertEqual(len(self._elimina(["a/uno.bin", "b/copia.bin"])[0]), 1)

    def test_piano_si_ferma_se_la_copia_tenuta_non_c_e_piu(self):
        self.s.completa_hash_locali()
        tenuti = {t for _p, _m, t, _b in self.s.piano().elimina if t}
        ops = core.inizia_esecuzione(self.s, {"doppioni": True})["ops"]
        (self.radice / sorted(tenuti)[0]).unlink()
        cestino, righe = mock.Mock(return_value=(0, [])), []
        with mock.patch.object(core.sistema, "nel_cestino", cestino):
            self.assertEqual(core.esegui_locale(self.s, ops[0], False, righe.append), 1)
        cestino.assert_not_called()
        self.assertIn("non ho eliminato nulla", righe[0])

    def test_prova_non_tocca_nulla(self):
        self.s.completa_hash_locali()
        pl = self.s.piano()
        prima = sorted(self.radice.rglob("*"))
        for op in core.operazioni(self.s, pl, {"doppioni": True, "spostamenti": True, "vuote": True}):
            core.esegui_locale(self.s, op, True, lambda r: None)
        self.assertEqual(sorted(self.radice.rglob("*")), prima)


class TestCopieNelCloud(unittest.TestCase):
    """verifica_copie su un cloud, con le risposte di rclone finte."""

    def setUp(self):
        self.s = core.Sessione.nuova(f"cc{self.id().rsplit('.', 1)[-1]}", "Finto:")
        tmp = self.s.dir / "inv.tmp"
        tmp.write_text(json.dumps(INVENTARIO))
        self.s.registra_inventario(tmp)

    def elimina(self, voci, codice=0):
        """Elimina Roba/tesi.doc quando rclone dice che nel cloud ci sono 'voci'. Ritorna i comandi lanciati."""
        comandi = []

        def finto(cmd, **_k):
            comandi.append(cmd[2] if cmd[1] == "-v" else cmd[1])
            testo = "[\n" + ",\n".join(json.dumps(v) for v in voci) + "\n]\n" if "lsjson" in cmd else ""
            return core.subprocess.CompletedProcess(cmd, codice if "lsjson" in cmd else 0, testo, "guasto di rete")
        with mock.patch.object(core.subprocess, "run", finto):
            try:
                core.elimina_subito(self.s, ["Roba/tesi.doc"])
            except core.Errore as e:
                self.assertIn("non ho eliminato nulla", str(e))
        return comandi

    def test_copia_presente(self):
        self.assertEqual(self.elimina([voce("PC Dell/tesi.doc", 10, "ht")]), ["lsjson", "delete"])

    def test_copia_sparita(self):
        self.assertEqual(self.elimina([]), ["lsjson"])

    def test_copia_cambiata(self):
        self.assertEqual(self.elimina([voce("PC Dell/tesi.doc", 10, "altro")]), ["lsjson"])
        self.assertEqual(self.elimina([voce("PC Dell/tesi.doc", 11, "ht")]), ["lsjson"])

    def test_controllo_non_riuscito(self):
        self.assertEqual(self.elimina([], 1), ["lsjson"])


    def test_file_da_eliminare_modificato_dopo_la_scansione(self):
        self.assertEqual(self.elimina([voce("PC Dell/tesi.doc", 10, "ht"), voce("Roba/tesi.doc", 12, "nuovo")]),
                         ["lsjson"])


class TestSicurezzaSpostamenti(unittest.TestCase):
    """Niente file persi: maiuscole, spostamenti senza eliminazioni, interruzioni, nomi strani."""

    def sessione(self, voci, tipo="onedrive"):
        s = core.Sessione.nuova(f"ss{self.id().rsplit('.', 1)[-1]}", "Finto:")
        s.d["tipo"] = tipo
        tmp = s.dir / "inv.tmp"
        tmp.write_text(json.dumps(voci))
        s.registra_inventario(tmp)
        return s

    def test_maiuscole_diverse_stesso_posto(self):
        voci = [voce("A/Foto.jpg", 5, "ha"), voce("B/foto.JPG", 6, "hb")]
        for tipo, conflitti in (("onedrive", 1), ("drive", 0)):
            s = self.sessione(voci, tipo)
            s.imposta_regola("A", "Unita")
            s.imposta_regola("B", "unita")
            pl = s.piano()
            self.assertEqual(len(pl.conflitti), conflitti, tipo)
            if conflitti:
                s.d["conflitti"][next(iter(pl.conflitti))] = "rinomina"
                self.assertEqual(len(s.piano().rinomina), 1)
                self.assertTrue(s.piano().eseguibile)
            core.Sessione.elimina(s.nome)

    def test_spostare_senza_eliminare(self):
        s = self.sessione([voce("A/x.jpg", 5, "h1"), voce("C/x.jpg", 5, "h1"), voce("B/x.jpg", 6, "h2")])
        s.d["doppioni"]["quickxor:h1:5"] = {"tieni": ["C/x.jpg"]}
        s.imposta_regola("A", "Z")
        s.imposta_regola("B", "Z")
        self.assertTrue(s.piano().eseguibile)          # A/x.jpg viene eliminato: nessun conflitto
        with self.assertRaisesRegex(core.Errore, "senza eliminare"):
            core.inizia_esecuzione(s, {"doppioni": False, "spostamenti": True})
        self.assertIsNone(s.d["esecuzione"])

    def test_omonimo_scelto_non_toglie_l_ultima_copia(self):
        s = self.sessione([voce("A/x.jpg", 5, "h1"), voce("C/x.jpg", 5, "h1"), voce("B/x.jpg", 6, "h2")])
        tenuto = next(iter(s.piano().tieni_auto.values()))[0]
        s.d["omonimi_elimina"] = [tenuto]
        via = {x[0] for x in s.piano().elimina}
        self.assertEqual(via, {tenuto})                # si tiene l'altra copia
        s.d["omonimi_elimina"] = ["A/x.jpg", "C/x.jpg"]
        self.assertEqual({x[0] for x in s.piano().elimina}, {"A/x.jpg", "C/x.jpg"})   # scelte tutte a mano

    def test_la_prova_non_cambia_l_elenco_confermato(self):
        s = self.sessione(INVENTARIO)
        op = core.inizia_esecuzione(s, {"doppioni": True})["ops"][0]
        prima = core.leggi_elenco(op["args"][-1])
        s.d["spazzatura"]["attiva"] = True
        core.operazioni(s, s.piano(), {"doppioni": True})
        self.assertEqual(core.leggi_elenco(op["args"][-1]), prima)

    def test_interrotta_a_meta_della_prima_operazione(self):
        s = self.sessione(INVENTARIO)
        core.inizia_esecuzione(s, {"doppioni": True})
        core.segna_avviata(s)
        core.abbandona_esecuzione(s)
        with self.assertRaises(core.Errore):            # qualcosa può essere cambiato: serve una scansione
            core.inizia_esecuzione(s, {})

    def test_nome_con_a_capo(self):
        elenco = Path(TMP) / "elenco.txt"
        core.scrivi_elenco(elenco, ["a\nb.txt", " c.txt"], True)
        self.assertEqual(core.leggi_elenco(elenco), ["a\nb.txt", " c.txt"])
        with self.assertRaises(core.Errore):
            core.scrivi_elenco(elenco, ["a\nb.txt"], False)

    def test_spazi_nel_nome_restano(self):
        s = self.sessione([voce(" a.txt", 5, "h1"), voce("a.txt", 6, "h2")])
        self.assertEqual({f.p for f in s.files()}, {" a.txt", "a.txt"})

    @unittest.skipUnless(__import__("shutil").which("rclone"), "serve rclone")
    def test_rclone_vero_non_sovrascrive(self):
        """rclone vero, ma solo su cartelle temporanee e con la configurazione vuota."""
        radice = Path(tempfile.mkdtemp(prefix="tmc-rclone-"))
        for rel, testo in {"A/x.txt": "nuovo nuovo", "Z/x.txt": "vecchio", "A/solo.txt": "s", "r1": "uno", "r2": "due!"}.items():
            (radice / rel).parent.mkdir(exist_ok=True)
            (radice / rel).write_text(testo)
        s = self.sessione(INVENTARIO)
        s.d["remote"] = str(radice)
        with mock.patch.object(core.Sessione, "locale", False):
            pl = core.Piano(rinomina=[("r1", "r2")], spostamenti=[{"da": "A", "a": "Z"}])
            ops = core.operazioni(s, pl, {"doppioni": False})
        codici = [core.subprocess.run(core.comando_rclone(op, False), capture_output=True).returncode for op in ops]
        self.assertNotEqual(codici[1], 0)
        self.assertEqual((radice / "Z/x.txt").read_text(), "vecchio")
        self.assertEqual((radice / "A/x.txt").read_text(), "nuovo nuovo")
        self.assertEqual((radice / "Z/solo.txt").read_text(), "s")
        self.assertEqual((radice / "r1").read_text() + (radice / "r2").read_text(), "unodue!")
        # ripresa dopo uno spostamento già riuscito: la partenza non c'è più, non è un errore
        ops[1]["args"][1] = str(radice / "sparita")
        codice = core.subprocess.run(core.comando_rclone(ops[1], False), capture_output=True).returncode
        self.assertEqual(core.esito_rclone(ops[1], codice), 0)


@unittest.skipIf(core.sistema.WINDOWS, "nomi e cartelle di Linux")
class TestCartellaLocaleLinux(unittest.TestCase):
    def setUp(self):
        self.radice = Path(tempfile.mkdtemp(prefix="tmc-linux-"))
        self.s = core.Sessione.nuova(f"lx{self.id().rsplit('.', 1)[-1]}", str(self.radice))

    def test_nome_di_un_vecchio_disco(self):
        (self.radice / "buono.txt").write_text("x")
        Path(os.fsdecode(os.fsencode(self.radice) + b"/caff\xe8.txt")).write_text("y")
        tmp = self.s.dir / "inv.tmp"
        avvisi = core.scansiona_locale(self.radice, tmp)
        self.s.registra_inventario(tmp, avvisi)
        self.assertEqual([f.p for f in self.s.files()], ["buono.txt"])
        self.assertIn("caratteri non validi", avvisi[0])

    def test_scansione_fermata_non_passa_per_completa(self):
        for i in range(4):
            (self.radice / f"d{i}").mkdir()
            (self.radice / f"d{i}/f").write_text("x")
        giri = iter([False, False, False, True])
        with self.assertRaises(core.Errore):
            core.scansiona_locale(self.radice, self.s.scansione_parziale, lambda: next(giri))
        self.assertFalse(self.s.scansione_recuperabile())
        with self.assertRaises(core.Errore):
            self.s.registra_inventario(self.s.scansione_parziale)

    def test_cartelle_vuote_di_git_e_annulla(self):
        for d in ("progetto/.git/refs/tags", "mia vuota", "da"):
            (self.radice / d).mkdir(parents=True)
        (self.radice / "da/f.txt").write_text("x")
        tmp = self.s.dir / "inv.tmp"
        self.s.registra_inventario(tmp, core.scansiona_locale(self.radice, tmp))
        self.s.imposta_regola("da", "nuova/a")
        ex = core.inizia_esecuzione(self.s, {"spostamenti": True})
        core.esegui_locale(self.s, ex["ops"][0], False, lambda _r: None)
        self.assertEqual(core.annulla_spostamenti(self.s), (1, 0))
        self.assertTrue((self.radice / "da/f.txt").exists())
        self.assertTrue((self.radice / "mia vuota").exists())       # non l'abbiamo svuotata noi
        self.assertFalse((self.radice / "nuova").exists())
        core.esegui_locale(self.s, {"azione": "vuote", "args": []}, False, lambda _r: None)
        self.assertFalse((self.radice / "mia vuota").exists())
        self.assertTrue((self.radice / "progetto/.git/refs/tags").exists())


@unittest.skipUnless(__import__("shutil").which("git"), "serve git")
class TestAggiornamenti(unittest.TestCase):
    """Repository finti in locale: 'origin' è una cartella bare, nessuna rete."""

    def git(self, *args, cwd):
        import subprocess
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                       capture_output=True)

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="tmc-agg-"))
        self.git("init", "-q", "--bare", "-b", "main", str(self.base / "origin.git"), cwd=self.base)
        lavoro = self.base / "lavoro"
        self.git("clone", "-q", str(self.base / "origin.git"), str(lavoro), cwd=self.base)
        (lavoro / "VERSION").write_text("1.0.0\n")
        (lavoro / "tidy-my-cloud-update").write_text('#!/bin/sh\ngit -C "$ERASER_SRC" pull -q --ff-only\necho FATTO\n')
        self.git("add", ".", cwd=lavoro)
        self.git("commit", "-qm", "primo", cwd=lavoro)
        self.git("push", "-q", "origin", "HEAD:main", cwd=lavoro)
        self.installata = self.base / "installata"
        self.git("clone", "-q", str(self.base / "origin.git"), str(self.installata), cwd=self.base)
        self.lavoro = lavoro
        self._vecchia = core.SORGENTE
        core.SORGENTE = self.installata

    def tearDown(self):
        core.SORGENTE = self._vecchia

    def test_nessuna_novita_poi_versione_nuova_e_installazione(self):
        self.assertFalse(core.controlla_aggiornamenti()["disponibile"])
        (self.lavoro / "VERSION").write_text("1.1.0\n")
        self.git("commit", "-qam", "versione nuova", cwd=self.lavoro)
        self.git("push", "-q", "origin", "HEAD:main", cwd=self.lavoro)
        info = core.controlla_aggiornamenti()
        self.assertTrue(info["disponibile"])
        self.assertEqual(info["ultima"], "1.1.0")
        self.assertTrue(any("versione nuova" in n for n in info["novita"]))
        self.assertEqual((self.installata / "VERSION").read_text().strip(), "1.0.0")   # fetch non tocca i file
        uscita = core.installa_aggiornamento()
        if not core.sistema.WINDOWS:            # su Windows niente script sh: basta git pull
            self.assertIn("FATTO", uscita)
        self.assertEqual((self.installata / "VERSION").read_text().strip(), "1.1.0")
        self.assertFalse(core.controlla_aggiornamenti()["disponibile"])

    def test_copia_non_git(self):
        """Senza .git (installata da Eraser Launcher) chiede all'organizzazione; qui gh finto che fallisce."""
        core.SORGENTE = self.base
        vecchio = core._gh
        core._gh = lambda: None
        try:
            with self.assertRaises(core.Errore) as e:
                core.controlla_aggiornamenti()
            self.assertIn("gh", str(e.exception))
        finally:
            core._gh = vecchio

    def test_copia_non_git_dall_organizzazione(self):
        import subprocess
        import types
        core.SORGENTE = self.base
        (self.base / "tidy-my-cloud-update").write_text("")
        vecchi = core._gh, subprocess.run
        core._gh = lambda: "gh"
        uscita = '{"tagName": "v99.0.0", "body": "- novità"}'
        core.subprocess.run = lambda *a, **k: types.SimpleNamespace(returncode=0, stdout=uscita, stderr="")
        try:
            info = core.controlla_aggiornamenti()
        finally:
            core._gh, core.subprocess.run = vecchi
        self.assertEqual((info["da"], info["ultima"], info["disponibile"], info["aggiornabile"]),
                         ("org", "99.0.0", True, True))


class TestPercorsoSulPC(unittest.TestCase):
    def test_cloud_montato_tutto_o_in_parte(self):
        class S:
            locale = False
            remote = "Live:"
            tipo = ""
        mounts = [("Live:Sandbox", "/home/io/Cloud/Live"), ("Altro Cloud:", "/home/io/Cloud/Altro Cloud")]
        self.assertEqual(core.percorso_sul_pc(S(), "Sandbox/a b/x.jpg", mounts)[0],
                         Path("/home/io/Cloud/Live/a b/x.jpg"))
        p, motivo = core.percorso_sul_pc(S(), "Foto/x.jpg", mounts)
        self.assertIsNone(p)
        self.assertIn("in parte", motivo)
        S.remote = "Altro Cloud:Doc"
        self.assertEqual(core.percorso_sul_pc(S(), "x.pdf", mounts)[0], Path("/home/io/Cloud/Altro Cloud/Doc/x.pdf"))
        S.remote = "Nessuno:"
        self.assertIn("non è montato", core.percorso_sul_pc(S(), "x", mounts)[1])

    def test_mounts_con_spazi(self):
        f = Path(TMP) / "mounts"
        f.write_text("Villa\\040Cambiaso: /home/io/Cloud/Villa\\040Cambiaso fuse.rclone rw 0 0\n"
                     "/dev/sda1 / ext4 rw 0 0\n")
        self.assertEqual(core.mount_rclone(str(f)), [("Villa Cambiaso:", "/home/io/Cloud/Villa Cambiaso")])

    def test_cartella_locale(self):
        radice = Path(tempfile.mkdtemp(prefix="tmc-pc-"))
        (radice / "a").mkdir()
        s = core.Sessione.nuova("pcloc", str(radice))
        self.assertEqual(core.percorso_sul_pc(s, "a")[0], radice / "a")
        self.assertIsNone(core.percorso_sul_pc(s, "sparita")[0])


class TestFunzioniDoppioni(unittest.TestCase):
    """Esclusioni, «non sono doppioni», regole di scelta, collegamenti fisici, memoria delle impronte."""

    def setUp(self):
        self.s = core.Sessione.nuova(f"fd{self.id().rsplit('.', 1)[-1]}", "Finto:")
        inv = INVENTARIO + [
            voce("Foto/mare (1).jpg", 70, "hm", "2018-05-01T10:00:00.123456789+02:00"),
            voce("Foto/mare.jpg", 70, "hm", "2019-05-01T10:00:00Z"),
            voce("Copia di Foto/vecchie/mare.jpg", 70, "hm", "2021-05-01T10:00:00Z"),
            voce("node_modules/x/a.js", 4, "hj"),
            voce("src/a.js", 4, "hj"),
        ]
        tmp = self.s.dir / "inv.tmp"
        tmp.write_text(json.dumps(inv))
        self.s.registra_inventario(tmp)
        self.addCleanup(lambda: core.salva_esclusioni(core.ESCLUSIONI_VUOTE))
        self.addCleanup(lambda: core.togli_non_doppioni())

    def gruppi(self):
        return {g.chiave.split(":")[1]: sorted(f.p for f in g.files) for g in self.s.analisi(ricalcola=True).gruppi}

    def test_esclusioni(self):
        testo_prima = self.s.analisi(ricalcola=True).testo
        core.salva_esclusioni({"schemi": ["node_modules", "*.db", "Backup telefono/Nexus5 copia"]})
        g = self.gruppi()
        self.assertNotIn("hj", g)                       # gruppo con una sola copia fuori dalle esclusioni
        self.assertNotIn("h1", g)                       # cartella esclusa con il percorso
        a = self.s.analisi()
        self.assertEqual(a.spazzatura, [])              # Thumbs.db escluso
        self.assertEqual(a.esclusi, 4)
        self.assertEqual(a.testo, testo_prima)          # la richiesta per l'IA non cambia
        core.salva_esclusioni({"schemi": [], "max_mb": 0, "nascosti": False})
        self.assertIsNone(core.filtro_esclusioni())     # nessuna esclusione: nessun filtro

    def test_esclusioni_nascosti_e_dimensione(self):
        f = core.File(".git/config", 10, "", "x")
        self.assertTrue(core.filtro_esclusioni({"schemi": [], "nascosti": True, "max_mb": 0})(f))
        grande = core.File("a/b.iso", 5 * 1024 * 1024, "", "x")
        self.assertTrue(core.filtro_esclusioni({"schemi": [], "nascosti": False, "max_mb": 4})(grande))
        self.assertFalse(core.filtro_esclusioni({"schemi": ["*/cache"], "nascosti": False, "max_mb": 0})(grande))
        self.assertTrue(core.filtro_esclusioni({"schemi": ["*/Cache"], "nascosti": False, "max_mb": 0})(
            core.File("app/cache/x.bin", 1, "", "x")))

    def test_non_doppioni_per_tutte_le_sessioni(self):
        a = self.s.analisi(ricalcola=True)
        g = next(gr for gr in a.gruppi if "hm" in gr.chiave)
        core.segna_non_doppioni([g])
        self.assertNotIn("hm", self.gruppi())
        altra = core.Sessione.nuova("fd-altra", "Finto:")
        tmp = altra.dir / "inv.tmp"
        tmp.write_text(json.dumps([voce("x/mare.jpg", 70, "hm"), voce("y/mare.jpg", 70, "hm")]))
        altra.registra_inventario(tmp)
        self.assertEqual(altra.analisi().gruppi, [])
        self.assertEqual(altra.analisi().ignorati, 1)
        self.assertEqual(core.togli_non_doppioni([g.chiave]), 1)
        self.assertIn("hm", self.gruppi())

    def tenuta(self, **opz):
        self.s.d["opzioni"].update(opz)
        a = self.s.analisi(ricalcola=True)
        g = next(gr for gr in a.gruppi if "hm" in gr.chiave)
        return core.tenuti_gruppo(g, self.s)[0][0]

    def test_regole_di_scelta(self):
        self.assertTrue(self.s.d["opzioni"]["nome_pulito"])          # sessione nuova: attivo
        self.assertEqual(self.tenuta(regola_copia="predefinita", nome_pulito=False), "Foto/mare (1).jpg")
        self.assertEqual(self.tenuta(nome_pulito=True), "Foto/mare.jpg")
        self.assertEqual(self.tenuta(regola_copia="recente", nome_pulito=False), "Copia di Foto/vecchie/mare.jpg")
        self.assertEqual(self.tenuta(regola_copia="recente", nome_pulito=True), "Foto/mare.jpg")
        self.assertEqual(self.tenuta(regola_copia="vecchia", nome_pulito=False), "Foto/mare (1).jpg")
        self.assertEqual(self.tenuta(regola_copia="vecchia", nome_pulito=True), "Foto/mare.jpg")
        self.assertEqual(self.tenuta(regola_copia="corto", nome_pulito=False), "Foto/mare.jpg")
        # sessione vecchia (salvata senza le nuove opzioni): riaperta, comportamento di prima
        del self.s.d["opzioni"]["regola_copia"], self.s.d["opzioni"]["nome_pulito"]
        self.s.salva()
        self.s = core.Sessione.apri(self.s.nome)
        self.assertFalse(self.s.d["opzioni"]["nome_pulito"])
        self.assertEqual(self.s.d["opzioni"]["regola_copia"], "predefinita")
        self.assertEqual(self.tenuta(), "Foto/mare (1).jpg")

    def test_nome_da_copia(self):
        for n in ("a/foto (1).jpg", "a/Copia di foto.jpg", "a/foto - Copia.jpg", "a/foto - Copy (2).jpg",
                  "a/foto_copy2.jpg", "Nuova cartella (2)/x.txt", "a/foto copia.jpg"):
            self.assertEqual(core.nome_da_copia(n), 1, n)
        for n in ("Vacanze 2014/foto.jpg", "a/copiatrice.pdf", "a/(1) intro.mp3", "a/.bashrc"):
            self.assertEqual(core.nome_da_copia(n), 0, n)
        self.assertIsNotNone(core.secondi_iso("2020-05-01T10:00:00.123456789+02:00"))
        self.assertIsNone(core.secondi_iso("boh"))


@unittest.skipIf(core.sistema.WINDOWS, "os.scandir su Windows non dà inode e collegamenti")
class TestCollegamentiEMemoria(unittest.TestCase):
    def setUp(self):
        self.radice = Path(tempfile.mkdtemp(prefix="tmc-link-"))
        dati = os.urandom(200_000)
        (self.radice / "a").mkdir()
        (self.radice / "b").mkdir()
        (self.radice / "a/orig.bin").write_bytes(dati)
        os.link(self.radice / "a/orig.bin", self.radice / "b/link.bin")      # stessi dati, due nomi
        (self.radice / "b/copia.bin").write_bytes(dati)                      # copia vera
        (self.radice / "a/solo1.bin").write_bytes(b"x" * 5000)
        (self.radice / "b/solo2.bin").write_bytes(b"x" * 5000)

    def sessione(self, nome_s):
        s = core.Sessione.nuova(nome_s, str(self.radice))
        tmp = s.dir / "inv.tmp"
        s.registra_inventario(tmp, core.scansiona_locale(s.remote, tmp))
        return s

    def test_collegamenti_fisici_non_sono_doppioni(self):
        s = self.sessione("link1")
        s.completa_hash_locali()
        a = s.analisi(ricalcola=True)
        gr = next(g for g in a.gruppi if g.s == 200_000)
        self.assertEqual(sorted(f.p for f in gr.files), ["a/orig.bin", "b/copia.bin"])   # un nome per inode
        self.assertEqual(a.collegati, 1)
        self.assertEqual(a.recuperabile, 200_000 + 5000)

    def test_memoria_delle_impronte(self):
        s1 = self.sessione("mem1")
        self.assertEqual(s1.completa_hash_locali(), 5)
        s2 = self.sessione("mem2")
        self.assertEqual(s2.completa_hash_locali(), 0)          # niente da rileggere
        self.assertEqual(s2.impronte_riprese, 5)
        self.assertEqual(len(s2.analisi().gruppi), 2)
        (self.radice / "b/solo2.bin").write_bytes(b"y" * 5000)  # cambiato: si rilegge
        os.utime(self.radice / "b/solo2.bin", (1, 1))
        s3 = self.sessione("mem3")
        s3.completa_hash_locali()
        self.assertEqual(s3.impronte_riprese, 4)
        self.assertEqual(len(s3.analisi().gruppi), 1)


class TestTrovaRclone(unittest.TestCase):
    """Windows: rclone installato da winget nella cartella del pacchetto (senza il collegamento in
    WinGet\\Links, che senza Modalità sviluppatore manca) va trovato lo stesso, senza riavviare."""

    def test_cartella_del_pacchetto(self):
        from tidymycloud import sistema
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Microsoft/WinGet/Packages/Rclone.Rclone_Microsoft.Winget.Source_8wekyb3d8bbwe" \
                / "rclone-v1.75.2-windows-amd64/rclone.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"")
            env = {"LOCALAPPDATA": tmp, "PATH": tmp, "ProgramFiles": tmp}
            with mock.patch.object(sistema, "WINDOWS", True), mock.patch.dict(os.environ, env, clear=False), \
                    mock.patch("shutil.which", return_value=None), \
                    mock.patch.dict(sys.modules, {"winreg": None}):
                self.assertEqual(sistema.trova_rclone(), str(exe))
                self.assertTrue(os.environ["PATH"].startswith(str(exe.parent)))


@unittest.skipIf(core.sistema.WINDOWS, "rclone finto scritto come script sh")
class TestCollegaOneDrive(unittest.TestCase):
    """rclone finto: risponde alle domande di «config create/update --non-interactive» come quello vero."""

    def setUp(self):
        self.bin = Path(tempfile.mkdtemp(prefix="tmc-rclone-"))
        self.log = self.bin / "chiamate.log"
        script = self.bin / "rclone"
        script.write_text(f"""#!/bin/sh
echo "$@" >> "{self.log}"
case "$*" in
  "listremotes --long") exit 0 ;;
  "config create"*) echo '{{"State":"s1","Option":{{"Name":"config_is_local","Default":true}}}}' ;;
  *"--state s1 --result true"*) echo 'login: http://127.0.0.1:53682/auth?state=xyz' >&2
     echo '{{"State":"s2","Option":{{"Name":"config_type","Default":"onedrive"}}}}' ;;
  *"--state s2 --result onedrive"*) echo '{{"State":"s3","Option":{{"Name":"config_driveid","Default":"b!aaa","Examples":[{{"Value":"b!aaa"}},{{"Value":"1234abcd"}}]}}}}' ;;
  *"--state s3 --result 1234abcd"*) echo '{{"State":"","Option":null}}' ;;
  "config delete"*) exit 0 ;;
  *) echo "inatteso: $*" >&2; exit 1 ;;
esac
""")
        script.chmod(0o755)
        self._path = os.environ["PATH"]
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{self._path}"

    def tearDown(self):
        os.environ["PATH"] = self._path

    def test_login_e_drive_giusto(self):
        link = []
        self.assertEqual(core.collega_onedrive("OneDrive", link.append), "OneDrive")
        self.assertEqual(link, ["http://127.0.0.1:53682/auth?state=xyz"])
        chiamate = self.log.read_text()
        self.assertIn("--result 1234abcd", chiamate)          # il drive «b!…» si prova per ultimo
        self.assertNotIn("config delete", chiamate)

    def test_errore_toglie_il_remote_a_meta(self):
        (self.bin / "rclone").write_text((self.bin / "rclone").read_text().replace(
            '*"--state s1 --result true"*)', '*"--state s1 --result true"*) echo "annullato" >&2; exit 1 ;;\n  NONE)'))
        with self.assertRaises(core.Errore):
            core.collega_onedrive("OneDrive")
        self.assertIn("config delete OneDrive", self.log.read_text())


class TestGemini(unittest.TestCase):
    """Senza rete: _gemini finto."""

    def test_elenco_solo_modelli_di_testo_piu_nuovi_prima(self):
        modelli = {"models": [
            {"name": "models/gemini-2.5-flash", "displayName": "Gemini 2.5 Flash",
             "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.5-flash", "displayName": "Gemini 3.5 Flash",
             "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.5-flash-preview-tts", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.1-flash-image", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
            {"name": "models/gemma-4-31b-it", "supportedGenerationMethods": ["generateContent"]}]}
        with mock.patch.object(core, "_gemini", return_value=modelli):
            self.assertEqual(core.modelli_gemini("k"), [("gemini-3.5-flash", "Gemini 3.5 Flash"),
                                                         ("gemini-2.5-flash", "Gemini 2.5 Flash")])

    def test_risposta_interactions(self):
        r = {"steps": [{"type": "thought", "signature": "x"},
                       {"type": "model_output", "content": [{"type": "text", "text": '{"ok": true}'}]}]}
        with mock.patch.object(core, "_gemini", return_value=r) as g:
            self.assertEqual(core.chiama_gemini("ciao", "gemini-3.5-flash", "k"), '{"ok": true}')
        self.assertEqual(g.call_args[0][:2], ("POST", "interactions"))
        self.assertEqual(g.call_args[0][3]["model"], "gemini-3.5-flash")

    def test_risposta_vuota_errore(self):
        with mock.patch.object(core, "_gemini", return_value={"steps": []}):
            with self.assertRaises(core.Errore):
                core.chiama_gemini("ciao", "m", "k")

    def test_impronta_cambia_con_chiave_e_modello(self):
        a = core.impronta_gemini("m1", "k1")
        self.assertEqual(a, core.impronta_gemini("m1", "k1"))
        self.assertNotEqual(a, core.impronta_gemini("m2", "k1"))
        self.assertNotEqual(a, core.impronta_gemini("m1", "k2"))
        self.assertNotIn("k1", a)
