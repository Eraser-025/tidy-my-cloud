"""I testi nella lingua scelta: nel codice sono in inglese, le traduzioni stanno in lang/.

  _("Close")                              il testo nella lingua scelta (nelle Impostazioni, altrimenti quella del sistema)
  ngettext("{n} hour", "{n} hours", n)    col plurale giusto; {n} si riempie dopo con .format(n=n)

Si legge una volta, all'avvio: per questo _() va bene anche nelle costanti, e una lingua nuova vale dalla prossima apertura.
Quello che si salva o si confronta (stati, motori, codici delle lingue) resta com'è: si traduce solo mostrandolo.
languages.py, languages_qt.py e lang/ vengono da eraser-lingue: si cambia lì. ERASER_LINGUA (per le prove) vince su tutto.
"""
import functools
import json
import os
import re
from pathlib import Path

from . import languages, sistema

FILE = Path(os.environ.get("TMC_CONF") or sistema.cartella_conf()) / "lingua.json"
LANG = Path(__file__).resolve().parent / "lang"
# per le richieste all'IA, che sono in italiano
IN_ITALIANO = {"it": "italiano", "en": "inglese", "de": "tedesco", "fr": "francese", "es": "spagnolo", "pt": "portoghese",
               "ru": "russo", "ar": "arabo", "zh_CN": "cinese semplificato", "ja": "giapponese"}


def _leggi():
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def scelta():
    """Il codice scelto, "" = quella del sistema."""
    v = _leggi().get("lingua")
    return v if isinstance(v, str) else ""


def aggiornamenti():
    """Cercare da soli le traduzioni nuove?"""
    return _leggi().get("aggiorna_lingue") is not False


def salva(lingua=None, aggiorna=None):
    d = _leggi()
    if lingua is not None:
        d["lingua"] = lingua
    if aggiorna is not None:
        d["aggiorna_lingue"] = aggiorna
    FILE.parent.mkdir(parents=True, exist_ok=True)
    nuovo = FILE.with_suffix(".nuovo")
    nuovo.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(nuovo, FILE)


@functools.cache
def testi():
    return languages.Texts(LANG, os.environ.get("ERASER_LINGUA") or scelta())


def _(testo):
    return testi().tr(testo)


def N_(testo):
    """Segna un testo da tradurre che si userà dopo, con _()."""
    return testo


def ngettext(uno, tanti, n):
    return testi().ntr(uno, tanti, n)


def possibili():
    """[(codice, nome)] da mostrare in un elenco; il primo è la lingua del sistema."""
    return [("", _("Language of the system")), *sorted(testi().available().items(), key=lambda x: x[1].lower())]


def per_ia():
    """Il nome della lingua in cui l'IA deve scrivere, dentro una richiesta in italiano."""
    codice = testi().code
    return IN_ITALIANO.get(codice) or languages.LANGUAGES.get(codice, ("", codice))[1]


@functools.cache
def _in_ogni_lingua(testo):
    forme = {testo, testi().tr(testo)}
    for f in LANG.glob("*.json"):
        pronti = json.loads(f.read_text(encoding="utf-8")).get("texts", {})
        forme |= set(pronti.get(testo) or []) if isinstance(pronti, dict) else set()
    return re.compile("|".join(".*?".join(map(re.escape, re.split(r"\{[^}]*\}", x))) for x in forme if x), re.S)


def era(salvato, testo):
    """Un testo già scritto in un archivio, forse in un'altra lingua, viene dal modello `testo`?"""
    return bool(_in_ogni_lingua(testo).fullmatch(salvato))
