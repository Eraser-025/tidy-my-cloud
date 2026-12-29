"""La cassaforte: le cose dell'app (sessioni, progetti…) in cartelle cifrate con gocryptfs, una per ognuna. Modulo facoltativo.

  CUSTODE = cassaforte.custode(DATI / "progetti", "progetto.json")     ogni elemento è una cartella, col suo file principale
  CUSTODE.cartella(nome)          dove leggere e scrivere (Bloccato se è protetto e chiuso)
  CUSTODE.blocca_tutti()          da chiamare in puo_chiudere() e nascosta()

caveau.py e caveau_qt.py sono gli stessi file di Transcriber e Tidy My Cloud; le finestre sono in cassaforte_qt.py.
"""
import os
from pathlib import Path

from . import CONF, SLUG, Errore, caveau, impostazioni


class Interrotto(Errore):
    """Fermato dall'utente: niente è cambiato."""


Bloccato = caveau.configura(Errore, Interrotto)
impostazioni.predefinite(cartella_caveau="")


def predefinita():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / SLUG / "caveau"


def dove():
    """La cartella delle cose cifrate: quella scelta nelle impostazioni, altrimenti la solita."""
    return Path(impostazioni.leggi("cartella_caveau") or predefinita()).expanduser()


def custode(base, principale, sale=SLUG):
    """sale: entra nei nomi delle cose nascoste. Un'app che aveva già la sua cassaforte deve dare quello di prima."""
    return caveau.Custode(base, SLUG, dove, CONF / "caveau.json", sale, principale)
