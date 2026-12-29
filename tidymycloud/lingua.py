"""I testi nella lingua scelta: _() e ngettext() vengono da base/lingua.py; qui solo ciò che serve alle richieste all'IA e agli archivi.

Quello che si salva o si confronta (stati, motori, codici delle lingue) resta com'è: si traduce solo mostrandolo.
"""
import functools
import json
import re

from .base import PACCHETTO, languages
from .base.lingua import _, ngettext, testi

LANG = PACCHETTO / "lang"
# per le richieste all'IA, che sono in italiano
IN_ITALIANO = {"it": "italiano", "en": "inglese", "de": "tedesco", "fr": "francese", "es": "spagnolo", "pt": "portoghese",
               "ru": "russo", "ar": "arabo", "zh_CN": "cinese semplificato", "ja": "giapponese"}
__all__ = ["_", "era", "ngettext", "per_ia", "testi"]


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
