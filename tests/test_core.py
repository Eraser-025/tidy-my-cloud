"""Test del motore con dati finti: nessuna rete, nessun cloud, nessun rclone.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="tidymycloud-test-")
os.environ["TMC_DATI"] = os.path.join(TMP, "dati")
os.environ["TMC_CONF"] = os.path.join(TMP, "conf")
os.environ["RCLONE_CONFIG"] = os.path.join(TMP, "rclone-vuoto.conf")   # mai i cloud veri
Path(os.environ["RCLONE_CONFIG"]).write_text("")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tidymycloud import core  # noqa: E402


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
        self.assertTrue((s2.dir / "annulla_spostamenti.sh").exists())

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
        righe = (self.s.dir / "da_eliminare.txt").read_text().splitlines()
        self.assertIn("Roba/Thumbs.db", righe)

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
        grande = os.urandom(300_000)
        for rel, dati in {"a/uno.bin": grande, "b/copia.bin": grande,
                          "b/diverso.bin": grande[:-1] + b"x",          # stessa dimensione, contenuto diverso
                          "c/piccolo.txt": b"ciao", "c/piccolo2.txt": b"ciao",
                          "c/unico.txt": b"solo io"}.items():
            f = self.radice / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(dati)
        self.s = core.Sessione.nuova(f"loc{self.id().rsplit('.', 1)[-1]}", str(self.radice))
        # inventario come lo darebbe rclone lsjson senza --hash
        voci = [{"Path": str(f.relative_to(self.radice)), "Name": f.name, "Size": f.stat().st_size,
                 "ModTime": "2020-01-01T00:00:00Z", "IsDir": False}
                for f in self.radice.rglob("*") if f.is_file()]
        tmp = self.s.dir / "inv.tmp"
        tmp.write_text(json.dumps(voci))
        self.s.registra_inventario(tmp)

    def test_riconosciuta_come_locale(self):
        self.assertTrue(self.s.locale)
        self.assertEqual(self.s.tipo, "locale")
        self.assertTrue(core.e_locale("/home/x"))
        self.assertTrue(core.e_locale("~/Documenti"))
        self.assertFalse(core.e_locale("Marco-Live:Cartella/sotto"))
        self.assertNotIn("--hash", core.comando_scansione(str(self.radice)))
        self.assertEqual(core.cestino_di(self.s), "cestino del PC")

    def test_hash_solo_dove_serve(self):
        self.assertEqual(self.s.hash_mancanti(), 5)
        n = self.s.completa_hash_locali()
        self.assertEqual(n, 4)                      # diverso.bin non coincide nemmeno nell'impronta? sì: ultimi KB
        a = self.s.analisi(ricalcola=True)
        gruppi = sorted(sorted(f.p for f in g.files) for g in a.gruppi)
        self.assertEqual(gruppi, [["a/uno.bin", "b/copia.bin"], ["c/piccolo.txt", "c/piccolo2.txt"]])
        self.assertEqual(self.s.hash_mancanti(), 1)  # resta solo diverso.bin, che non serve
        self.assertTrue(self.s.d["inventario"]["hash_completi"])

    def test_fermato_e_ripreso(self):
        self.s.completa_hash_locali(fermati=lambda: True)
        self.assertFalse(self.s.d["inventario"]["hash_completi"])
        self.s.completa_hash_locali()
        self.assertEqual(len(self.s.analisi(ricalcola=True).gruppi), 2)

    def test_eliminazione_va_nel_cestino_del_sistema(self):
        self.s.completa_hash_locali()
        pl = self.s.piano()
        ops = core.operazioni(self.s, pl, {"doppioni": True, "spostamenti": False})
        self.assertEqual(ops[0]["programma"], "cestino")
        cmd = core.comando_rclone(ops[0], prova=True)
        self.assertIn("--prova", cmd)
        import subprocess
        r = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("andrebbero nel cestino", r.stdout)
        self.assertTrue(all((self.radice / p).exists() for p, *_ in pl.elimina))   # prova: nulla toccato

    def test_cestino_rifiuta_percorsi_fuori(self):
        import subprocess
        lista = self.s.dir / "fuori.txt"
        lista.write_text("../../etc/passwd\n")
        r = subprocess.run([sys.executable, str(core.CESTINO_PY), str(self.radice), str(lista), "--prova"],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("fuori dalla cartella", r.stderr)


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
        (lavoro / "tidy-my-cloud-update").write_text('#!/bin/sh\ngit -C "$TMC_SRC" pull -q --ff-only\necho FATTO\n')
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
        self.assertIn("FATTO", core.installa_aggiornamento())
        self.assertEqual((self.installata / "VERSION").read_text().strip(), "1.1.0")
        self.assertFalse(core.controlla_aggiornamenti()["disponibile"])

    def test_copia_non_git(self):
        core.SORGENTE = self.base
        with self.assertRaises(core.Errore):
            core.controlla_aggiornamenti()


class TestPercorsoSulPC(unittest.TestCase):
    def test_cloud_montato_tutto_o_in_parte(self):
        class S:
            locale = False
            remote = "Live:"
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
