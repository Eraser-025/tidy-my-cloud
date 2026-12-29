"""I colori della finestra coi nomi di sempre, presi dal tema di adesso (base/temi.py), e il foglio di stile dei pezzi di questo programma."""

from PyQt6.QtGui import QColor, QFont

from .base import temi


class Tinta(str):
    """Il nome di un colore del tema: nei testi e nei fogli di stile diventa il colore di adesso, che può cambiare a finestra aperta."""
    __slots__ = ()

    def __str__(self):
        return temi.TEMA[str.__str__(self)]

    def __format__(self, _come):
        return str(self)


BG, PANEL, BORDO = Tinta("fondo"), Tinta("pannello"), Tinta("bordo")
YEL = Tinta("primario_testo")          # le scritte; per riempire c'è PIENO, con SU_PIENO sopra
PIENO, SU_PIENO = Tinta("primario"), Tinta("su_primario")
CYA, MAG = Tinta("secondario"), Tinta("accento")
RED, GRN, ORG = Tinta("pericolo"), Tinta("ok"), Tinta("avviso")
TXT, DIM = Tinta("testo"), Tinta("tenue")


def colore(tinta, alfa=255):
    c = QColor(str(tinta))
    c.setAlpha(alfa)
    return c


def carattere(quale, punti, peso=QFont.Weight.Normal):
    """quale: TITOLO | UI | MONO. Col tema del sistema resta quello del desktop."""
    f = QFont() if temi.TEMA["nome"] == temi.SISTEMA else QFont(getattr(temi, quale))
    f.setPixelSize(temi.px(round(punti * 1.25)))
    f.setWeight(peso)
    return f


def foglio(di_sistema):
    c, t, px = temi.TEMA, temi.trasparente, temi.px
    comune = f"""
QFrame#banner {{ background: {t('accento', 26)}; border: 1px solid {c['accento']}; border-left: 4px solid {c['accento']}; }}
QLabel#stato {{ color: {c['tenue']}; padding: 4px 8px; border-top: 1px solid {c['bordo']}; }}
QListWidget#nav {{ background: transparent; border: none; }}
QPushButton#percorso {{ text-transform: none; letter-spacing: 0; }}
QPlainTextEdit#console {{ color: {c['ok']}; background: {c['pannello']}; font-family: "{temi.MONO}"; }}
"""
    if di_sistema:
        return comune
    return comune + f"""
QLabel#stato {{ font-size: {px(14)}px; }}
QPushButton#apri {{ color: {c['ok']}; border-color: {c['ok']}; background: {t('ok', 18)}; }}
QPushButton#apri:hover {{ background: {t('ok', 56)}; color: {c['testo']}; }}
QPushButton#apri:disabled {{ color: {c['tenue']}; border-color: {c['bordo']}; background: transparent; }}
QPushButton#magenta {{ color: {c['accento']}; border-color: {c['accento']}; background: {t('accento', 15)}; }}
QPushButton#magenta:hover {{ background: {t('accento', 50)}; color: {c['testo']}; }}
QToolButton#icona {{ text-transform: none; letter-spacing: 0; padding: 6px; color: {c['testo']}; border-color: {c['bordo']}; background: {c['pannello']}; }}
QToolButton#icona:checked {{ border: 2px solid {c['primario']}; color: {c['primario_testo']}; }}
"""
