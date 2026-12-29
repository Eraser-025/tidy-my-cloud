"""Prova «di fumo» della finestra e delle parti di sistema (usata su Windows da GitHub Actions e nella VM).

    QT_QPA_PLATFORM=offscreen python tests/fumo_windows.py [cartella_per_le_schermate]

Crea una cartella di prova con doppioni, apre la finestra su una sessione locale, fa scansione, confronto,
piano ed esecuzione reale (su Windows con il Cestino vero), poi annulla gli spostamenti. Esce con codice 1
al primo problema. Non tocca nessun cloud né i dati dell'utente (cartelle temporanee).
"""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

if sys.platform == "win32":
    TMP = Path(tempfile.mkdtemp(prefix="tmc-fumo-"))
else:
    # gio non ha un cestino per /tmp: cartella sul disco della home, con un cestino finto lì dentro
    cache = Path.home() / ".cache"
    cache.mkdir(exist_ok=True)
    TMP = Path(tempfile.mkdtemp(prefix="tmc-fumo-", dir=cache))
    os.environ["XDG_DATA_HOME"] = str(TMP / "share")
os.environ.setdefault("ERASER_LINGUA", "it")
os.environ["TMC_DATI"] = str(TMP / "dati")
os.environ["TMC_CONF"] = str(TMP / "conf")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtWidgets import QApplication  # noqa: E402

from tidymycloud import core, gui, sistema  # noqa: E402
from tidymycloud.base import temi  # noqa: E402

SCHERMATE = Path(sys.argv[1]) if len(sys.argv) > 1 else None
sistema.output_sicuro()
app = QApplication(sys.argv[:1])
gestore = temi.avvia(app)
gui.messaggio = lambda *a, **k: print("MESSAGGIO:", a[1:])
gui.chiedi_conferma = lambda *a, **k: True


def controlla(cond, cosa):
    print(("OK   " if cond else "ERRORE ") + cosa, flush=True)
    if not cond:
        sys.exit(1)


def attendi(cond, sec=120):
    fine = time.time() + sec
    while not cond() and time.time() < fine:
        app.processEvents()
        time.sleep(0.05)
    return cond()


def schermata(w, nome):
    if SCHERMATE:
        SCHERMATE.mkdir(parents=True, exist_ok=True)
        w.grab().save(str(SCHERMATE / f"{nome}.png"))


radice = TMP / "Documenti di prova"
dati = os.urandom(200_000)
for rel, contenuto in {"Foto/vacanze.jpg": dati, "Backup vecchio/Foto/vacanze.jpg": dati,
                       "Backup vecchio/note.txt": b"ciao", "Lavoro/note.txt": b"ciao",
                       "Lavoro/relazione è.docx": b"diverso", "Lavoro/Thumbs.db": b"x"}.items():
    f = radice / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(contenuto)

print(f"sistema: {sys.platform}, Windows={sistema.WINDOWS}, dati in {core.DATI}")
controlla(core.e_locale(str(radice)), f"cartella riconosciuta come locale: {radice}")
s = core.Sessione.nuova("fumo", str(radice))
gui.Finestra.sessione_chiesta = "fumo"
w = gui.Finestra(gestore)
w.resize(1400, 860)
w.mostra()
controlla(attendi(lambda: w.sess is not None, 30), "finestra aperta sulla sessione")
pag = w.pagine[0]
pag.avvia()
controlla(attendi(lambda: pag.proc is None and pag.hash_in_corso is None and w.analisi is not None
                  and not w._occupato), "scansione e confronto completati")
a = w.analisi
controlla(a.totale_file == 6, f"6 file trovati ({a.totale_file})")
controlla(len(a.gruppi) == 2, f"2 gruppi di doppioni ({len(a.gruppi)})")
for i in range(7):
    w.nav.setCurrentRow(i)
    app.processEvents()
    schermata(w, f"{i + 1:02d}-{w.pagine[i].titolo.lower()}")
controlla(True, "tutte le pagine si aprono")

s = w.sess
s.imposta_regola("Backup vecchio", "Archivio/Backup vecchio")
w.cambiato()
attendi(lambda: w.piano() is not None, 10)
es = w.pagine[6]
w.nav.setCurrentRow(6)
app.processEvents()
es.avvia(False)
attendi(lambda: es.proc is None and not w._occupato, 120)
testo = es.console.toPlainText()
print(testo[-1500:])
controlla((s.d.get("esecuzione") or {}).get("finita"), "esecuzione reale completata")
rimasti = sorted(str(p.relative_to(radice)).replace("\\", "/") for p in radice.rglob("*") if p.is_file())
print("rimasti:", rimasti)
controlla("Archivio/Backup vecchio" in " ".join(rimasti) or not (radice / "Backup vecchio").exists(),
          "cartella spostata in Archivio")
controlla(len(rimasti) == 6 - len(w.piano().elimina) if w.piano() else True, "eliminati solo i doppioni scelti")
schermata(w, "08-esecuzione")
rimessi, problemi = core.annulla_spostamenti(s)
controlla(problemi == 0 and (radice / "Lavoro/relazione è.docx").exists(), f"annulla: {rimessi} file rimessi")

# percorso sul PC e file manager (solo la traduzione: non si apre Esplora file in automatico)
p, motivo = core.percorso_sul_pc(s, "Lavoro")
controlla(p is not None and p.exists(), f"percorso sul PC: {p} {motivo}")

if sistema.WINDOWS:
    prova = TMP / "da cestinare.txt"
    prova.write_text("prova")
    fatti, errori = sistema.nel_cestino([prova])
    controlla(fatti == 1 and not errori and not prova.exists(), f"Cestino di Windows: {fatti} {errori}")
    print("cartelle OneDrive:", sistema.cartelle_onedrive())
    print("avvio automatico prima:", sistema.avvio_windows_attivo())
    sistema.imposta_avvio_windows(True)
    controlla(sistema.avvio_windows_attivo(), "avvio automatico attivato")
    sistema.imposta_avvio_windows(False)
    controlla(not sistema.avvio_windows_attivo(), "avvio automatico disattivato")
print("TUTTO OK")
w._esci = True
w.close()
shutil.rmtree(TMP, ignore_errors=True)      # solo se è andato tutto bene: altrimenti resta da guardare
