"""Stile cyberpunk della finestra: palette (la stessa dello splash di audio-guida-generate),
caratteri inclusi (Orbitron e Rajdhani, licenza OFL) e foglio di stile Qt."""

from pathlib import Path

from PyQt6.QtGui import QColor, QFontDatabase

BG = "#07080d"
PANEL = "#0d1019"
PANEL2 = "#131829"
BORDO = "#222b46"
YEL = "#fcee09"
CYA = "#00f0ff"
MAG = "#ff00a8"
RED = "#ff3355"
GRN = "#39ff14"
ORG = "#ff9600"
TXT = "#e6ecff"
DIM = "#6b7490"

TITOLO = "Orbitron"
UI = "Rajdhani"
MONO = "Hack"


def colore(h, alfa=255):
    c = QColor(h)
    c.setAlpha(alfa)
    return c


def carica_caratteri():
    global TITOLO, UI, MONO
    cartella = Path(__file__).resolve().parent / "fonts"
    fam = set()
    for f in sorted(cartella.glob("*.ttf")):
        i = QFontDatabase.addApplicationFont(str(f))
        if i >= 0:
            fam.update(QFontDatabase.applicationFontFamilies(i))
    tutte = set(QFontDatabase.families())
    if "Orbitron" not in fam:
        TITOLO = "Noto Sans Mono"
    if "Rajdhani" not in fam:
        UI = "Noto Sans"
    for m in ("Hack", "JetBrains Mono", "Noto Sans Mono", "DejaVu Sans Mono", "Monospace"):
        if m in tutte:
            MONO = m
            break


def foglio():
    return f"""
* {{ font-family: "{UI}"; font-size: 15px; color: {TXT}; }}
QMainWindow, QDialog {{ background: {BG}; }}
QToolTip {{ background: {PANEL2}; color: {TXT}; border: 1px solid {CYA}; padding: 6px; }}

QLabel#sezione {{ font-family: "{TITOLO}"; font-size: 12px; font-weight: 700; letter-spacing: 3px;
                  color: {YEL}; padding: 6px 0 4px 0; border-bottom: 1px solid {BORDO}; }}
QLabel#nota {{ color: {DIM}; font-size: 14px; }}
QLabel#avviso {{ color: {ORG}; font-weight: 600; }}
QLabel#errore {{ color: {RED}; font-weight: 600; }}
QLabel#grande {{ font-family: "{TITOLO}"; font-size: 20px; color: {CYA}; }}

QFrame#pannello {{ background: {PANEL}; border: 1px solid {BORDO}; }}
QFrame#banner {{ background: rgba(255,0,168,0.10); border: 1px solid {MAG}; border-left: 4px solid {MAG}; }}

QPushButton {{ font-family: "{UI}"; font-weight: 700; font-size: 14px; letter-spacing: 2px;
               text-transform: uppercase; color: {CYA}; background: rgba(0,240,255,0.05);
               border: 1px solid {CYA}; padding: 7px 16px; }}
QPushButton:hover {{ background: rgba(0,240,255,0.16); color: #ffffff; }}
QPushButton:pressed {{ background: {CYA}; color: {BG}; }}
QPushButton:disabled {{ color: {DIM}; border-color: {BORDO}; background: transparent; }}
QPushButton#primario {{ color: {BG}; background: {YEL}; border: 1px solid {YEL}; }}
QPushButton#primario:hover {{ background: #fff87a; }}
QPushButton#primario:disabled {{ background: #3b3a14; color: #807d30; border-color: #3b3a14; }}
QPushButton#pericolo {{ color: {RED}; border-color: {RED}; background: rgba(255,51,85,0.07); }}
QPushButton#pericolo:hover {{ background: {RED}; color: {BG}; }}
QPushButton#apri {{ color: {GRN}; border-color: {GRN}; background: rgba(57,255,20,0.07); }}
QPushButton#apri:hover {{ background: rgba(57,255,20,0.22); color: #fff; }}
QPushButton#apri:disabled {{ color: {DIM}; border-color: {BORDO}; background: transparent; }}
QPushButton#magenta {{ color: {MAG}; border-color: {MAG}; background: rgba(255,0,168,0.06); }}
QPushButton#magenta:hover {{ background: rgba(255,0,168,0.2); color: #fff; }}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {{
    background: {PANEL2}; border: 1px solid {BORDO}; padding: 5px 7px; selection-background-color: {MAG};
    font-family: "{MONO}"; font-size: 13px; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{ border: 1px solid {CYA}; }}
QComboBox QAbstractItemView {{ background: {PANEL2}; border: 1px solid {CYA}; selection-background-color: {MAG}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: none; border-left: 5px solid transparent; border-right: 5px solid transparent;
                         border-top: 7px solid {CYA}; margin-right: 6px; }}

QCheckBox, QRadioButton {{ spacing: 8px; font-weight: 600; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {CYA}; background: {BG}; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked {{ background: {YEL}; border-color: {YEL}; }}
QRadioButton::indicator:checked {{ background: {YEL}; border: 3px solid {BG}; outline: 1px solid {YEL}; }}

QTableView, QTreeWidget, QTreeView, QListWidget {{
    background: {PANEL}; alternate-background-color: #0f1320; border: 1px solid {BORDO};
    gridline-color: {BORDO}; selection-background-color: rgba(255,0,168,0.35); selection-color: #ffffff;
    font-family: "{MONO}"; font-size: 13px; outline: 0; }}
QTableView::item, QTreeView::item {{ padding: 3px 4px; }}
QHeaderView::section {{ background: {PANEL2}; color: {YEL}; border: none; border-right: 1px solid {BORDO};
    border-bottom: 1px solid {YEL}; padding: 5px 6px; font-family: "{UI}"; font-weight: 700;
    font-size: 13px; letter-spacing: 1px; text-transform: uppercase; }}
QTableCornerButton::section {{ background: {PANEL2}; border: none; }}

QTabWidget::pane {{ border: 1px solid {BORDO}; top: -1px; background: {PANEL}; }}
QTabBar::tab {{ background: transparent; color: {DIM}; padding: 8px 18px; font-weight: 700;
    letter-spacing: 2px; border: 1px solid transparent; border-bottom: none; }}
QTabBar::tab:selected {{ color: {YEL}; border-color: {BORDO}; border-top: 2px solid {YEL}; background: {PANEL}; }}
QTabBar::tab:hover {{ color: {TXT}; }}

QProgressBar {{ background: {PANEL2}; border: 1px solid {BORDO}; height: 14px; text-align: center;
    font-family: "{MONO}"; font-size: 11px; color: {TXT}; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {MAG}, stop:1 {YEL}); }}

QScrollBar:vertical {{ background: {BG}; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {BORDO}; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {CYA}; }}
QScrollBar:horizontal {{ background: {BG}; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {BORDO}; min-width: 30px; }}
QScrollBar::handle:horizontal:hover {{ background: {CYA}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QSplitter::handle {{ background: {BORDO}; }}
QSplitter::handle:hover {{ background: {CYA}; }}
QMenu {{ background: {PANEL2}; border: 1px solid {CYA}; }}
QMenu::item:selected {{ background: {MAG}; }}
QMessageBox QLabel {{ font-size: 15px; }}
"""
