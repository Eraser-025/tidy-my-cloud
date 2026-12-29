"""Tidy My Cloud: doppioni e riorganizzazione cartelle con rclone, con un aiuto minimo dall'IA."""
import json
import os

from . import sistema

# la base comune (base/) legge le impostazioni dalla stessa cartella del resto del programma
os.environ.setdefault("TIDY_MY_CLOUD_CONF", os.environ.get("TMC_CONF") or str(sistema.cartella_conf()))

from .base import CONF, impostazioni  # noqa: E402 - legge TIDY_MY_CLOUD_CONF


def _da_vecchie(d):
    """Fino alla 0.13: barra del titolo sì/no, lingua e posto della finestra ognuno nel suo file."""
    if "barra_sistema" in d:
        d.setdefault("barra", "sistema" if d.pop("barra_sistema") else "auto")
    for f, chiavi in ((CONF / "lingua.json", ("lingua", "aggiorna_lingue")), (CONF / "gui.json", ("geometria",))):
        if all(k in d for k in chiavi):
            continue
        try:
            vecchie = json.loads(f.read_text(encoding="utf-8"))
            d.update({k: vecchie[k] for k in chiavi if k not in d and k in vecchie})
        except (OSError, ValueError, TypeError, AttributeError):
            pass


impostazioni.da_vecchie(_da_vecchie)          # qui e non in core: serve prima del primo testo, che sceglie la lingua una volta sola
