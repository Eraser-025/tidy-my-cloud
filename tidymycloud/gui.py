"""Finestra grafica di Tidy My Cloud (PyQt6), stile cyberpunk.

Ogni scelta viene scritta subito nella sessione (core.Sessione.salva, scrittura atomica):
chiudere la finestra, un crash o uno spegnimento non fanno perdere nulla, e le risposte
dell'IA restano salvate, quindi non vanno richieste di nuovo.
"""

import html
import json
import os
import random
import re
import sys
import time
from pathlib import Path

from PyQt6.QtCore import (QAbstractTableModel, QByteArray, QModelIndex, QSize, QPointF, QProcess, QRectF,
                          QSortFilterProxyModel, Qt, QThread, QTimer, QUrl, pyqtSignal)
from PyQt6.QtGui import (QAction, QBrush, QColor, QDesktopServices, QFont, QFontMetrics, QGuiApplication, QIcon,
                         QKeySequence, QPainter, QPen, QPixmap, QPolygonF)
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox,
                             QCompleter, QDialog, QDialogButtonBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                             QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
                             QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QRadioButton,
                             QSpinBox, QSplitter, QStackedWidget, QStyledItemDelegate, QTableView,
                             QSystemTrayIcon, QTabWidget, QToolButton, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from . import caveau_qt, core, cornice_qt, errori_qt, misure_qt, sistema, stile
from .core import Errore, Sessione, human, nome, padre, parts
from .stile import BG, BORDO, CYA, DIM, GRN, MAG, ORG, PANEL, RED, TXT, YEL, colore

GUI_CONF = core.CONF / "gui.json"
ATTESA_AGGIORNAMENTI_MS = 10_000   # controllo all'avvio: dopo l'accesso la rete deve avere il tempo di salire


# ====================================================================== mattoncini

def etichetta(testo, obj=None, wrap=False):
    l = QLabel(testo)
    if obj:
        l.setObjectName(obj)
    l.setWordWrap(wrap)
    return l


def sezione(testo):
    return etichetta("▌ " + testo.upper(), "sezione")


def bottone(testo, tipo=None, cb=None, tip=None):
    b = QPushButton(testo)
    if tipo:
        b.setObjectName(tipo)
    if cb:
        b.clicked.connect(cb)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def bottone_apri(win, vista, prendi, testo="📂 Apri percorso"):
    """Pulsante sempre visibile, grigio finché non c'è una selezione e verde quando c'è: apre nel file
    manager il percorso degli elementi scelti. prendi() -> [percorsi dell'inventario]."""
    b = bottone(testo, "apri", lambda: win.apri_percorsi(prendi()),
                "Apri nel file manager (cartella del PC o cloud montato da Cloud-sync)")
    b.setEnabled(False)

    def aggiorna(*_):
        try:
            b.setEnabled(bool(prendi()))
        except (RuntimeError, AttributeError):
            b.setEnabled(False)
    if isinstance(vista, QTreeWidget):
        vista.itemSelectionChanged.connect(aggiorna)
    else:
        vista.selectionModel().selectionChanged.connect(aggiorna)
        vista.modello.modelReset.connect(lambda: QTimer.singleShot(0, aggiorna))
    return b


def riga(*widgets, stretch_fine=True):
    h = QHBoxLayout()
    h.setSpacing(8)
    for w in widgets:
        if w is None:
            h.addStretch(1)
        elif isinstance(w, int):
            h.addSpacing(w)
        else:
            h.addWidget(w)
    if stretch_fine and widgets and widgets[-1] is not None:
        h.addStretch(1)
    return h


def pannello(layout=None, obj="pannello"):
    f = QFrame()
    f.setObjectName(obj)
    if layout is not None:
        f.setLayout(layout)
        layout.setContentsMargins(14, 12, 14, 12)
    return f


def data_breve(iso):
    """Data ISO (salvata in UTC) mostrata nell'ora locale."""
    try:
        from datetime import datetime
        return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return (iso or "")[:16].replace("T", " ")


def angolo_tagliato(r, t=12):
    """Rettangolo con l'angolo in alto a destra e in basso a sinistra tagliati."""
    return QPolygonF([QPointF(r.left(), r.top()), QPointF(r.right() - t, r.top()), QPointF(r.right(), r.top() + t),
                      QPointF(r.right(), r.bottom()), QPointF(r.left() + t, r.bottom()),
                      QPointF(r.left(), r.bottom() - t)])


class Sfondo(QWidget):
    """Griglia leggera e strisce diagonali nell'angolo: lo sfondo dell'intera finestra."""

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(BG))
        p.setPen(QPen(colore(CYA, 10), 1))
        for x in range(0, self.width(), 40):
            p.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), 40):
            p.drawLine(0, y, self.width(), y)
        p.setPen(QPen(colore(YEL, 22), 6))
        w, h = self.width(), self.height()
        for i in range(6):
            o = i * 16
            p.drawLine(w - 140 + o, h, w + o - 40, h - 100)


class Intestazione(QWidget):
    """Testata con il titolo al neon (sfarfalla all'avvio e ogni tanto ha un glitch)."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(78)
        self.sessione = "—"
        self.remote = ""
        self.tipo = "CLOUD"
        self.salvato = ""
        self.acceso = True
        self.glitch = 0
        self._t0 = time.time()
        self.timer = QTimer(self, timeout=self._tick, interval=60)
        self.timer.start()

    def _tick(self):
        t = time.time() - self._t0
        if t < 1.6:
            self.acceso = not any(a <= t < b for a, b in ((0.1, 0.18), (0.35, 0.4), (0.9, 0.97), (1.05, 1.2)))
        else:
            self.acceso = True
            if self.glitch:
                self.glitch -= 1
            elif random.random() < 0.006:
                self.glitch = 3
            if t > 2 and not self.glitch:
                self.timer.setInterval(250)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0, 0, -1, -1)
        p.fillRect(r, QColor(PANEL))
        # blocco giallo tagliato
        poly = QPolygonF([QPointF(0, 0), QPointF(330, 0), QPointF(300, r.height()), QPointF(0, r.height())])
        p.setBrush(QColor(YEL) if self.acceso else colore(YEL, 60))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(poly)
        # righe di scansione
        p.setPen(QPen(colore("#000000", 30), 1))
        for y in range(0, int(r.height()), 3):
            p.drawLine(0, y, 330, y)
        titolo = "TIDY MY CLOUD"
        dim = 21
        while dim > 12:
            f = QFont(stile.TITOLO, dim, QFont.Weight.Black)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
            if QFontMetrics(f).horizontalAdvance(titolo) <= 268:
                break
            dim -= 1
        p.setFont(f)
        if self.glitch:
            p.setPen(colore(CYA, 200))
            p.drawText(QRectF(22 + random.randint(-4, 4), 10, 300, 40), Qt.AlignmentFlag.AlignLeft, titolo)
            p.setPen(colore(MAG, 200))
            p.drawText(QRectF(18 + random.randint(-4, 4), 12, 300, 40), Qt.AlignmentFlag.AlignLeft, titolo)
        p.setPen(QColor(BG))
        p.drawText(QRectF(20, 11, 300, 40), Qt.AlignmentFlag.AlignLeft, titolo)
        f2 = QFont(stile.TITOLO, 9, QFont.Weight.Bold)
        f2.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 4)
        p.setFont(f2)
        p.drawText(QRectF(22, 48, 300, 20), Qt.AlignmentFlag.AlignLeft, f"//{self.tipo}  " + core.VERSIONE)
        # linea inferiore neon
        p.setPen(QPen(colore(CYA, 160), 2))
        p.drawLine(QPointF(300, r.height() - 1), QPointF(r.width(), r.height() - 1))
        # info sessione a destra
        p.setFont(QFont(stile.UI, 11, QFont.Weight.Bold))
        p.setPen(QColor(DIM))
        dx = r.width() - 520 - cornice_qt.margine()     # a sinistra dei pulsanti della finestra
        p.drawText(QRectF(dx, 12, 500, 20), Qt.AlignmentFlag.AlignRight, "SESSIONE  ·  REMOTE")
        f3 = QFont(stile.TITOLO, 12, QFont.Weight.Bold)
        p.setFont(f3)
        p.setPen(QColor(CYA))
        testo = QFontMetrics(f3).elidedText(f"{self.sessione}  ·  {self.remote}", Qt.TextElideMode.ElideMiddle, 500)
        p.drawText(QRectF(dx, 30, 500, 22), Qt.AlignmentFlag.AlignRight, testo)
        p.setFont(QFont(stile.MONO, 9))
        p.setPen(QColor(GRN) if self.salvato else QColor(DIM))
        p.drawText(QRectF(dx, 54, 500, 18), Qt.AlignmentFlag.AlignRight,
                   f"● SALVATO {self.salvato}" if self.salvato else "○ NESSUNA SESSIONE")


class Card(QWidget):
    """Riquadro statistico con l'angolo tagliato."""

    def __init__(self, titolo, accento=CYA):
        super().__init__()
        self.titolo, self.accento = titolo.upper(), accento
        self.valore, self.sotto = "—", ""
        self.setMinimumSize(150, 86)

    def imposta(self, valore, sotto="", accento=None):
        self.valore, self.sotto = str(valore), sotto
        if accento:
            self.accento = accento
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -2, -2)
        p.setBrush(QColor(PANEL))
        p.setPen(QPen(colore(self.accento, 150), 1))
        p.drawPolygon(angolo_tagliato(r, 14))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.accento))
        p.drawRect(QRectF(r.left(), r.top() + 14, 3, r.height() - 28))
        p.setPen(QColor(DIM))
        f = QFont(stile.UI, 10, QFont.Weight.Bold)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
        p.setFont(f)
        p.drawText(QRectF(14, 8, r.width() - 20, 18), Qt.AlignmentFlag.AlignLeft, self.titolo)
        p.setPen(QColor(self.accento))
        p.setFont(QFont(stile.TITOLO, 17, QFont.Weight.Bold))
        p.drawText(QRectF(14, 26, r.width() - 20, 32), Qt.AlignmentFlag.AlignLeft, self.valore)
        p.setPen(QColor(DIM))
        p.setFont(QFont(stile.MONO, 9))
        p.drawText(QRectF(14, 60, r.width() - 20, 18), Qt.AlignmentFlag.AlignLeft, self.sotto)


class DelegatoNav(QStyledItemDelegate):
    """Voci del menu laterale: numero, nome, contatore; quella attiva è un blocco giallo tagliato."""

    def sizeHint(self, opt, idx):
        s = super().sizeHint(opt, idx)
        s.setHeight(50)
        return s

    def paint(self, p, opt, idx):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(opt.rect).adjusted(6, 4, -6, -4)
        sel = bool(opt.state & opt.state.State_Selected)
        hover = bool(opt.state & opt.state.State_MouseOver)
        num, testo = idx.data(Qt.ItemDataRole.UserRole), idx.data()
        badge, col_badge = idx.data(Qt.ItemDataRole.UserRole + 1) or "", idx.data(Qt.ItemDataRole.UserRole + 2)
        if sel:
            p.setBrush(QColor(YEL))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPolygon(angolo_tagliato(r, 10))
        elif hover:
            p.setBrush(colore(CYA, 18))
            p.setPen(QPen(colore(CYA, 90), 1))
            p.drawPolygon(angolo_tagliato(r, 10))
        p.setFont(QFont(stile.TITOLO, 10, QFont.Weight.Bold))
        p.setPen(QColor(BG) if sel else colore(CYA, 200))
        p.drawText(r.adjusted(12, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, num)
        f = QFont(stile.UI, 12, QFont.Weight.Bold)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
        p.setFont(f)
        p.setPen(QColor(BG) if sel else QColor(TXT))
        p.drawText(r.adjusted(46, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, testo)
        if badge:
            p.setFont(QFont(stile.MONO, 9, QFont.Weight.Bold))
            p.setPen(QColor(BG) if sel else QColor(col_badge or DIM))
            p.drawText(r.adjusted(0, 0, -12, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, badge)
        p.restore()


class Modello(QAbstractTableModel):
    """Tabella semplice: righe = liste di valori; colonne opzionalmente spuntabili."""
    spunta = pyqtSignal(int, int, bool)   # riga, colonna, stato

    def __init__(self, intestazioni, spuntabili=()):
        super().__init__()
        self.h = intestazioni
        self.righe, self.dati, self.colori, self.check, self.tips = [], [], [], [], []
        self.spuntabili = set(spuntabili)

    def imposta(self, righe, dati=None, colori=None, check=None, tips=None):
        self.beginResetModel()
        self.righe = righe
        self.dati = dati or [None] * len(righe)
        self.colori = colori or [None] * len(righe)
        self.check = check or [{} for _ in righe]
        self.tips = tips or [None] * len(righe)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.righe)

    def columnCount(self, parent=QModelIndex()):
        return len(self.h)

    def headerData(self, s, o, role=Qt.ItemDataRole.DisplayRole):
        if o == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.h[s]
        return None

    def data(self, i, role=Qt.ItemDataRole.DisplayRole):
        r, c = i.row(), i.column()
        v = self.righe[r][c]
        if role == Qt.ItemDataRole.DisplayRole:
            if c in self.spuntabili:
                return None
            return human(v) if isinstance(v, Dimensione) else v
        if role == Qt.ItemDataRole.EditRole:     # per l'ordinamento
            return int(v) if isinstance(v, Dimensione) else v
        if role == Qt.ItemDataRole.CheckStateRole and c in self.spuntabili:
            return Qt.CheckState.Checked if self.check[r].get(c) else Qt.CheckState.Unchecked
        if role == Qt.ItemDataRole.ForegroundRole and self.colori[r]:
            col = self.colori[r]
            return QBrush(QColor(col.get(c, col.get(-1)))) if isinstance(col, dict) and col.get(c, col.get(-1)) \
                else (QBrush(QColor(col)) if isinstance(col, str) else None)
        if role == Qt.ItemDataRole.ToolTipRole:
            return self.tips[r] or (str(v) if isinstance(v, str) and len(v) > 40 else None)
        if role == Qt.ItemDataRole.UserRole:
            return self.dati[r]
        if role == Qt.ItemDataRole.TextAlignmentRole and isinstance(v, (int, Dimensione)):
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def flags(self, i):
        f = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if i.column() in self.spuntabili:
            f |= Qt.ItemFlag.ItemIsUserCheckable
        return f

    def setData(self, i, v, role=Qt.ItemDataRole.EditRole):
        if role == Qt.ItemDataRole.CheckStateRole and i.column() in self.spuntabili:
            stato = Qt.CheckState(v) == Qt.CheckState.Checked
            self.check[i.row()][i.column()] = stato
            self.dataChanged.emit(i, i)
            self.spunta.emit(i.row(), i.column(), stato)
            return True
        return False


class Dimensione(int):
    """Intero mostrato come dimensione leggibile ma ordinato come numero."""


COLONNE: dict = {}   # nome -> QHeaderView (larghezze salvate alla chiusura)
STATI_COLONNE: dict = {}   # nome -> stato salvato (esadecimale), caricato all'avvio


def regolabili(vista, nome_v, larghezze=None):
    """Colonne allargabili/stringibili col mouse; larghezze ricordate tra un avvio e l'altro."""
    hh = vista.header() if isinstance(vista, QTreeWidget) else vista.horizontalHeader()
    hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    hh.setStretchLastSection(True)
    hh.setMinimumSectionSize(40)
    COLONNE[nome_v] = hh
    vista._larghezze_ok = False
    st = STATI_COLONNE.get(nome_v)
    if st and hh.restoreState(QByteArray.fromHex(st.encode())):
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        vista._larghezze_ok = True
    elif larghezze:
        for i, w in enumerate(larghezze):
            hh.resizeSection(i, w)
        vista._larghezze_ok = True


def menu_contestuale(vista, voci):
    """voci: funzione che ritorna [(testo, callback), ...] (None = separatore)."""
    vista.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def apri(pos):
        el = voci()
        if not el:
            return
        m = QMenu(vista)
        for v in el:
            if v is None:
                m.addSeparator()
            else:
                m.addAction(v[0], v[1])
        m.exec(vista.viewport().mapToGlobal(pos))
    vista.customContextMenuRequested.connect(apri)


class Tabella(QTableView):
    def __init__(self, modello, ordina=None, nome_v=None, multipla=False):
        super().__init__()
        self.modello = modello
        self.proxy = QSortFilterProxyModel()
        self.proxy.setSourceModel(modello)
        self.proxy.setSortRole(Qt.ItemDataRole.EditRole)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setModel(self.proxy)
        self.setSortingEnabled(True)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if multipla
                              else QAbstractItemView.SelectionMode.SingleSelection)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(26)
        self.setShowGrid(False)
        self.setWordWrap(False)
        hh = self.horizontalHeader()
        hh.setHighlightSections(False)
        regolabili(self, nome_v or f"tabella-{id(self)}")
        modello.modelReset.connect(self._adatta)
        if ordina:
            self.sortByColumn(ordina[0], Qt.SortOrder.DescendingOrder if ordina[1] else Qt.SortOrder.AscendingOrder)
        else:
            self.sortByColumn(-1, Qt.SortOrder.AscendingOrder)   # ordine dei dati

    def _adatta(self):
        """Prima volta con dei dati: colonne larghe quanto il contenuto (massimo 520 px)."""
        if self._larghezze_ok or not self.modello.righe:
            return
        self.resizeColumnsToContents()
        hh = self.horizontalHeader()
        for i in range(hh.count()):
            hh.resizeSection(i, min(max(hh.sectionSize(i), 60), 520))
        self._larghezze_ok = True

    def dati_selezionati(self):
        ix = self.selectionModel().selectedRows() if self.selectionModel() else []
        return [self.modello.dati[self.proxy.mapToSource(i).row()] for i in ix]

    def riga_sorgente(self):
        ix = self.selectionModel().selectedRows() if self.selectionModel() else []
        return self.proxy.mapToSource(ix[0]).row() if ix else None

    def dato_selezionato(self):
        r = self.riga_sorgente()
        return None if r is None else self.modello.dati[r]

    def filtra(self, testo):
        self.proxy.setFilterFixedString(testo)


class Lavoratore(QThread):
    """Esegue una funzione lenta fuori dalla finestra (IA, analisi)."""
    finito = pyqtSignal(object)
    fallito = pyqtSignal(str)

    def __init__(self, fn, *a):
        super().__init__()
        self.fn, self.a = fn, a

    def run(self):
        try:
            self.finito.emit(self.fn(*self.a))
        except Errore as e:
            self.fallito.emit(str(e))
        except Exception as e:  # noqa: BLE001 - la finestra non deve chiudersi per un errore
            self.fallito.emit(f"{type(e).__name__}: {e}")


def avvia_processo(proc, cmd, fine):
    """Avvia un QProcess; fine(codice, stato) arriva sempre, anche se il programma non parte proprio."""
    proc.finished.connect(fine)
    proc.errorOccurred.connect(
        lambda e: e == QProcess.ProcessError.FailedToStart
        and QTimer.singleShot(0, lambda: fine(-1, QProcess.ExitStatus.CrashExit)))
    proc.start(cmd[0], cmd[1:])


def chiedi_conferma(parent, titolo, testo, parola=None):
    """Conferma; con 'parola' bisogna scriverla (per le azioni irreversibili)."""
    d = QDialog(parent)
    d.setWindowTitle(titolo)
    v = QVBoxLayout(d)
    v.addWidget(sezione(titolo))
    v.addWidget(etichetta(testo, wrap=True))
    campo = None
    if parola:
        v.addWidget(etichetta(f"Scrivi {parola} per confermare:", "avviso"))
        campo = QLineEdit()
        v.addWidget(campo)
    bb = QDialogButtonBox()
    ok = bottone("Conferma", "pericolo" if parola else "primario")
    bb.addButton(ok, QDialogButtonBox.ButtonRole.AcceptRole)
    bb.addButton(bottone("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
    bb.accepted.connect(d.accept)
    bb.rejected.connect(d.reject)
    v.addWidget(bb)
    if campo:
        ok.setEnabled(False)
        campo.textChanged.connect(lambda t: ok.setEnabled(t.strip() == parola))
    d.setMinimumWidth(480)
    return d.exec() == QDialog.DialogCode.Accepted


def chiedi_scelta(parent, titolo, testo, si):
    """Domanda con due pulsanti: «si» (primario) e Annulla. True se si sceglie il primo."""
    d = QDialog(parent)
    d.setWindowTitle(titolo)
    v = QVBoxLayout(d)
    v.addWidget(sezione(titolo))
    v.addWidget(etichetta(testo, wrap=True))
    bb = QDialogButtonBox()
    bb.addButton(bottone(si, "primario"), QDialogButtonBox.ButtonRole.AcceptRole)
    bb.addButton(bottone("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
    bb.accepted.connect(d.accept)
    bb.rejected.connect(d.reject)
    v.addWidget(bb)
    d.setMinimumWidth(480)
    return d.exec() == QDialog.DialogCode.Accepted


def messaggio(parent, testo, errore=False):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning if errore else QMessageBox.Icon.Information)
    box.setWindowTitle("Tidy My Cloud")
    box.setText(testo)
    box.exec()


caveau_qt.usa(bottone=bottone, sezione=sezione, etichetta=etichetta, riga=riga, messaggio=messaggio)


# ====================================================================== dialoghi sessione

class DialogoSessioni(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Sessioni")
        self.scelta = None
        self.resize(720, 460)
        v = QVBoxLayout(self)
        v.addWidget(sezione("Sessioni salvate"))
        v.addWidget(etichetta("Ogni sessione contiene inventario, risposte dell'IA e tutte le tue scelte. "
                              "Si salva da sola: puoi chiudere quando vuoi e riprendere da qui.", "nota", True))
        self.mod = Modello(["Nome", "Remote", "Ultima modifica"])
        self.tab = Tabella(self.mod, nome_v="sessioni")
        self.tab.doubleClicked.connect(self.apri)
        v.addWidget(self.tab, 1)
        v.addWidget(sezione("Nuova sessione"))
        self.nome = QLineEdit(time.strftime("pulizia-%Y-%m-%d"))
        self._nome_auto = True
        self.nome.textEdited.connect(lambda *_: setattr(self, "_nome_auto", False))
        self.remote = QComboBox()
        self.remote.setEditable(True)
        self.remote.setMinimumContentsLength(28)
        self.remote.lineEdit().setPlaceholderText(
            "cloud di rclone (es. OneDrive:) o cartella del PC ("
            + ("C:\\Users\\…" if sistema.WINDOWS else "/home/…") + ")")
        self.remoti = core.elenco_remote()
        for r in self.remoti:
            ic = QIcon(r["icona"]) if r["icona"] else QIcon()
            self.remote.addItem(ic, r["etichetta"], r["remote"])
            self.remote.setItemData(self.remote.count() - 1,
                                    f"rclone: {r['remote']} ({r['tipo']})" +
                                    (f"\nradice in Cloud-sync: {r['radice']}" if r["radice"] else ""),
                                    Qt.ItemDataRole.ToolTipRole)
        if not self.remoti:
            self.remote.setCurrentText("")
        self.remote.currentIndexChanged.connect(self._sorgente_cambiata)
        self.b_locale = bottone("📁 Cartella del PC…", None, self._scegli_locale,
                                "Lavora su una cartella del computer invece che su un cloud")
        self.sotto = QLineEdit()
        self.sotto.setPlaceholderText("sottocartella (vuoto = tutto)")
        self.b_sfoglia = bottone("Sfoglia…", None, self._sfoglia, "Scegli la sottocartella navigando")
        self.b_radice = bottone("", "magenta", self._usa_radice)
        self.b_radice.setStyleSheet("text-transform:none; letter-spacing:0;")
        self.b_radice.hide()
        g = QGridLayout()
        g.addWidget(etichetta("Nome"), 0, 0)
        g.addWidget(self.nome, 0, 1, 1, 2)
        g.addWidget(etichetta("Cloud o cartella"), 1, 0)
        g.addWidget(self.remote, 1, 1)
        g.addWidget(self.b_locale, 1, 2)
        g.addWidget(etichetta("Sottocartella"), 2, 0)
        g.addWidget(self.sotto, 2, 1)
        g.addWidget(self.b_sfoglia, 2, 2)
        g.addWidget(self.b_radice, 3, 1, 1, 2, Qt.AlignmentFlag.AlignLeft)
        # OneDrive: un clic. Si legge dal cloud con rclone (impronte di tutti i file, niente download);
        # le modifiche fatte sul cloud le riporta sul PC il client OneDrive (Windows) o Cloud-sync (Linux)
        self.riga_od = QHBoxLayout()
        g.addWidget(etichetta("OneDrive"), 4, 0)
        g.addLayout(self.riga_od, 4, 1, 1, 2)
        self._riempi_onedrive()
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        v.addWidget(etichetta("I cloud sono quelli già collegati in rclone (gli stessi nomi di Cloud-sync). "
                              "Con una cartella del PC i file eliminati vanno nel cestino del sistema. "
                              "OneDrive si controlla tutto dal cloud, senza scaricare nulla: le modifiche "
                              "arrivano poi sul PC da sole.", "nota", True))
        v.addLayout(riga(bottone("Crea", "primario", self.crea), bottone("Apri selezionata", None, self.apri),
                         bottone("Apri nascosta…", None, self.apri_nascosta,
                                 "Apre una sessione protetta tolta dall'elenco: serve il nome esatto"),
                         None, bottone("Elimina selezionata", "pericolo", self.elimina),
                         bottone("Chiudi", None, self.reject), stretch_fine=False))
        self.ricarica()
        self._sorgente_cambiata()

    def _riempi_onedrive(self):
        while self.riga_od.count():
            w = self.riga_od.takeAt(0).widget()
            if w:
                w.deleteLater()
        for r in [x for x in self.remoti if x["tipo"] == "onedrive"]:
            b = bottone(f"☁ {r['nome']}", "magenta", lambda _=False, r=r: self._scegli_remote(r["remote"]),
                        "Controlla questo OneDrive dal cloud: tutti i file, niente download")
            b.setStyleSheet("text-transform:none; letter-spacing:0;")
            self.riga_od.addWidget(b)
        self.riga_od.addWidget(bottone("＋ Collega OneDrive…", None, self._collega_onedrive,
                                       "Login Microsoft nel browser: poi il tuo OneDrive compare qui"))
        self.riga_od.addStretch(1)

    def _scegli_remote(self, remote):
        i = self.remote.findData(remote)
        if i >= 0:
            self.remote.setCurrentIndex(i)
        self.sotto.clear()
        self._sorgente_cambiata()

    def _collega_onedrive(self):
        win = self.parent()
        if not sistema.trova_rclone():
            if not sistema.WINDOWS:
                return messaggio(self, "Serve rclone: installalo (es. con Cloud-sync o il gestore pacchetti).", True)
            if not chiedi_conferma(self, "Installare rclone?",
                                   "Per leggere OneDrive dal cloud serve rclone (gratuito, open source). "
                                   "Lo installo adesso con winget? Ci vuole un minuto."):
                return
            self.setEnabled(False)

            def installato(_):
                self.setEnabled(True)
                self._collega_onedrive()

            def fallito(e):
                self.setEnabled(True)
                messaggio(self, str(e), True)
            return win.lavora(lambda: self._installa_rclone(), installato, fallito)
        if not chiedi_conferma(self, "Collega OneDrive",
                               "Si apre il browser: accedi con il tuo account Microsoft e consenti l'accesso a "
                               "rclone. Poi torna qui. (Hai 10 minuti.)"):
            return
        self.setEnabled(False)
        link = []

        def fatto(nome_r):
            self.setEnabled(True)
            self.remoti = core.elenco_remote()
            self.remote.clear()
            for r in self.remoti:
                self.remote.addItem(QIcon(r["icona"]) if r["icona"] else QIcon(), r["etichetta"], r["remote"])
            self._riempi_onedrive()
            self._scegli_remote(nome_r + ":")
            messaggio(self, f"✔ OneDrive collegato come «{nome_r}». Premi Crea per iniziare.")

        def fallito(e):
            self.setEnabled(True)
            messaggio(self, f"Collegamento non riuscito: {e}" + (f"\n\nIndirizzo del login: {link[0]}" if link else ""),
                      True)
        win.lavora(lambda: core.collega_onedrive("OneDrive", link.append), fatto, fallito)

    @staticmethod
    def _installa_rclone():
        try:
            return sistema.installa_rclone()
        except RuntimeError as e:
            raise Errore(str(e))

    def _sorgente(self):
        """Il remote (o la cartella) scelto: dalla lista o scritto a mano."""
        i = self.remote.currentIndex()
        testo = self.remote.currentText().strip()
        if i >= 0 and self.remote.itemText(i) == testo and self.remote.itemData(i):
            return self.remote.itemData(i)
        r = next((x for x in self.remoti if testo in (x["nome"], x["etichetta"])), None)
        return r["remote"] if r else testo

    def _info_remote(self):
        src = self._sorgente()
        return next((x for x in self.remoti if x["remote"] == src), None)

    def _sorgente_cambiata(self, *_):
        r = self._info_remote()
        if r and r["radice"]:
            self.b_radice.setText(f"Usa la radice di Cloud-sync: {r['radice']}")
            self.b_radice.show()
        else:
            self.b_radice.hide()
        if self._nome_auto:
            src = self._sorgente()
            base = r["nome"] if r else (Path(src).name if src else "pulizia")
            self.nome.setText(Sessione.nome_valido(f"{base or 'pulizia'}-{time.strftime('%Y-%m-%d')}"))

    def _usa_radice(self):
        r = self._info_remote()
        if r:
            self.sotto.setText(r["radice"])

    def _scegli_locale(self):
        d = QFileDialog.getExistingDirectory(self, "Cartella del PC da riordinare", str(Path.home()))
        if d:
            self._usa_locale(str(Path(d)))

    def _usa_locale(self, d):
        i = self.remote.findData(d)
        if i < 0:
            self.remote.addItem(QIcon.fromTheme("folder"), d, d)
            i = self.remote.count() - 1
        self.remote.setCurrentIndex(i)
        self.sotto.clear()
        self._sorgente_cambiata()

    def _sfoglia(self):
        src = self._sorgente()
        if not src:
            return messaggio(self, "Scegli prima un cloud o una cartella del PC.", True)
        d = DialogoSfoglia(self, src, self.sotto.text())
        if d.exec() == QDialog.DialogCode.Accepted:
            self.sotto.setText(d.percorso)

    def ricarica(self):
        el = Sessione.elenco()
        self.mod.imposta([[("🔓 " if x.get("aperta") else "🔒 " if x.get("protetta") else "") + x["nome"],
                           x["remote"], data_breve(x["aggiornata"])] for x in el],
                         dati=[x["nome"] for x in el])
        if el:
            self.tab.selectRow(0)

    def apri(self, *_):
        n = self.tab.dato_selezionato()
        if not n:
            return
        try:
            self.scelta = Sessione.apri(n)
        except core.Bloccato:
            if not caveau_qt.sblocca(self, core.CUSTODE, n):
                return
            self.scelta = Sessione.apri(n)
        except Errore as e:
            return messaggio(self, str(e), True)
        self.accept()

    def apri_nascosta(self):
        n = caveau_qt.apri_nascosta(self, core.CUSTODE, "sessione")
        if n:
            try:
                self.scelta = Sessione.apri(n)
            except Errore as e:
                return messaggio(self, str(e), True)
            self.accept()

    def crea(self):
        rem = self._sorgente()
        if not rem:
            return messaggio(self, "Scegli un cloud di rclone (es. OneDrive:) o una cartella del PC.", True)
        if not core.e_locale(rem) and not any(rem.split(":", 1)[0] + ":" == x["remote"] for x in self.remoti):
            if not chiedi_conferma(self, "Cloud sconosciuto", f"«{rem.split(':', 1)[0]}:» non è tra i cloud "
                                   "configurati in rclone. Creo comunque la sessione?"):
                return
        sub = "/".join(parts(self.sotto.text()))
        if sub:
            rem = core.rpath(rem, sub)
        try:
            self.scelta = Sessione.nuova(self.nome.text(), rem)
        except Errore as e:
            return messaggio(self, str(e), True)
        self.accept()

    def elimina(self):
        n = self.tab.dato_selezionato()
        if n and chiedi_conferma(self, "Elimina sessione",
                                 f"Elimino la sessione «{n}» da questo PC (inventario, risposte IA, scelte). "
                                 "Il cloud non viene toccato."
                                 + (" È protetta: si cancella anche il suo caveau cifrato."
                                    if core.CUSTODE.protezione(n) else ""), "ELIMINA"):
            win = self.parent()
            if win.sess and win.sess.nome == n:      # altrimenti il primo salvataggio la ricreerebbe
                win.chiudi_sessione()
            try:
                Sessione.elimina(n)
            except Errore as e:
                messaggio(self, str(e), True)
            self.ricarica()


class DialogoCartelle(QDialog):
    """Sceglie una o più cartelle dell'inventario (con filtro)."""

    def __init__(self, parent, tutte, titolo):
        super().__init__(parent)
        self.setWindowTitle(titolo)
        self.resize(760, 560)
        self.scelte = []
        v = QVBoxLayout(self)
        filtro = QLineEdit()
        filtro.setPlaceholderText("filtra…")
        self.lista = QListWidget()
        self.lista.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

        def riempi():
            q = filtro.text().lower()
            self.lista.clear()
            self.lista.addItems([c for c in tutte if q in c.lower()][:3000])
        filtro.textChanged.connect(riempi)
        riempi()
        self.lista.itemDoubleClicked.connect(lambda *_: self.accept())
        v.addWidget(etichetta("Seleziona una o più cartelle (Ctrl/Shift per più di una):", "nota"))
        v.addWidget(filtro)
        v.addWidget(self.lista, 1)
        bb = QDialogButtonBox()
        bb.addButton(bottone("Usa queste", "primario"), QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(bottone("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def accept(self):
        self.scelte = [i.text() for i in self.lista.selectedItems()]
        super().accept()


class DialogoSfoglia(QDialog):
    """Naviga le cartelle di un cloud (rclone lsf) o del PC per scegliere una sottocartella."""

    def __init__(self, parent, sorgente, iniziale=""):
        super().__init__(parent)
        self.setWindowTitle("Scegli la cartella")
        self.resize(620, 520)
        self.sorgente = sorgente
        self.percorso = "/".join(parts(iniziale))
        v = QVBoxLayout(self)
        self.dove = etichetta("", "grande", True)
        v.addWidget(self.dove)
        self.lista = QListWidget()
        self.lista.itemDoubleClicked.connect(lambda it: self._vai(core.rpath(self.percorso, it.text())
                                                                  if self.percorso else it.text()))
        v.addWidget(etichetta("Doppio clic per entrare in una cartella.", "nota"))
        v.addWidget(self.lista, 1)
        bb = QDialogButtonBox()
        bb.addButton(bottone("⬆ Su", None, lambda: self._vai(padre(self.percorso))),
                     QDialogButtonBox.ButtonRole.ActionRole)
        bb.addButton(bottone("Usa questa cartella", "primario"), QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(bottone("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        QTimer.singleShot(0, lambda: self._vai(self.percorso))

    def _vai(self, p):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            el = core.cartelle_remote(core.rpath(self.sorgente, p) if p else self.sorgente)
        except Errore as e:
            QApplication.restoreOverrideCursor()
            return messaggio(self, str(e), True)
        QApplication.restoreOverrideCursor()
        self.percorso = p
        self.dove.setText(f"{self.sorgente}  /  {p or '(radice)'}")
        self.lista.clear()
        self.lista.addItems(el)


class DialogoDestinazione(QDialog):
    """Sceglie dove va una cartella (o più cartelle, mettendole dentro una destinazione)."""

    def __init__(self, parent, sorgenti, attuale, suggerimenti, struttura):
        super().__init__(parent)
        self.setWindowTitle("Destinazione")
        self.resize(760, 560)
        self.sorgenti = sorgenti
        multi = len(sorgenti) > 1
        v = QVBoxLayout(self)
        v.addWidget(sezione("Cartella da spostare" if not multi else f"{len(sorgenti)} cartelle da spostare"))
        v.addWidget(etichetta("\n".join(sorgenti[:6]) + ("\n…" if len(sorgenti) > 6 else ""), "grande" if not multi
                              else None, True))
        v.addWidget(sezione("Destinazione"))
        self.campo = QLineEdit(attuale or "")
        self.campo.setPlaceholderText("es. Vecchi telefoni/Nexus 5")
        comp = QCompleter(sorted(set(struttura) | set(suggerimenti)))
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        self.campo.setCompleter(comp)
        v.addWidget(self.campo)
        self.dentro = QCheckBox("Metti DENTRO la destinazione mantenendo il nome della cartella")
        self.dentro.setChecked(multi)
        self.dentro.setEnabled(not multi)
        v.addWidget(self.dentro)
        if suggerimenti:
            v.addWidget(etichetta("Suggerimenti:", "nota"))
            h = QHBoxLayout()
            for s in suggerimenti[:5]:
                b = bottone(s, "magenta", lambda _=False, s=s: self.campo.setText(s))
                b.setStyleSheet("text-transform:none; letter-spacing:0;")
                h.addWidget(b)
            h.addStretch(1)
            v.addLayout(h)
        v.addWidget(etichetta("Oppure scegli una cartella della nuova struttura (clic = mettila dentro):", "nota"))
        self.albero = QTreeWidget()
        self.albero.setHeaderHidden(True)
        nodi = {}
        for p in sorted(struttura, key=str.lower):
            it = QTreeWidgetItem([nome(p)])
            it.setData(0, Qt.ItemDataRole.UserRole, p)
            (nodi.get(padre(p)) or self.albero.invisibleRootItem()).addChild(it)
            nodi[p] = it
        self.albero.itemClicked.connect(self._clic)
        v.addWidget(self.albero, 1)
        bb = QDialogButtonBox()
        bb.addButton(bottone("Applica", "primario"), QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(bottone("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _clic(self, it):
        self.campo.setText(it.data(0, Qt.ItemDataRole.UserRole))
        if len(self.sorgenti) == 1:
            self.dentro.setChecked(True)

    def destinazioni(self):
        try:
            base = core.norm(self.campo.text())
        except ValueError:
            return None
        if not base:
            return None
        if self.dentro.isChecked():
            return {s: f"{base}/{nome(s)}" for s in self.sorgenti}
        return {self.sorgenti[0]: base}


class DialogoOpzioni(QDialog):
    def __init__(self, parent, tray_disponibile):
        super().__init__(parent)
        self.setWindowTitle("Opzioni")
        self.resize(760, 560)
        imp = core.impostazioni()
        v = QVBoxLayout(self)
        v.addWidget(sezione("Icona"))
        griglia = QGridLayout()
        self.gr = QButtonGroup(self)
        for i, (nome_i, etich) in enumerate(core.icone_disponibili()):
            b = QToolButton()
            b.setCheckable(True)
            b.setIcon(QIcon(str(core.file_icona(nome_i))))
            b.setIconSize(QSize(64, 64))
            b.setText(f"{nome_i.split('-')[0]} · {etich}")
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setMinimumSize(128, 104)
            b.setStyleSheet(f"QToolButton {{ background:{PANEL}; border:1px solid {BORDO}; color:{TXT}; "
                            f"font-weight:600; padding:6px; }} QToolButton:hover {{ border-color:{CYA}; }} "
                            f"QToolButton:checked {{ border:2px solid {YEL}; background:rgba(252,238,9,0.10); "
                            f"color:{YEL}; }}")
            b.setProperty("nome_icona", nome_i)
            b.setChecked(nome_i == imp["icona"])
            self.gr.addButton(b)
            griglia.addWidget(b, i // 5, i % 5)
        v.addLayout(griglia)
        v.addWidget(sezione("Comportamento"))
        self.cb_tray = QCheckBox("Quando premo la X, mandala nella tray invece di chiuderla "
                                 "(le operazioni in corso continuano)")
        self.cb_tray.setChecked(imp["chiudi_in_tray"] and tray_disponibile)
        self.cb_tray.setEnabled(tray_disponibile)
        v.addWidget(self.cb_tray)
        self.cb_avvio = QCheckBox("Avvia all'accesso al sistema (parte nascosta nella tray)")
        self.cb_avvio.setChecked(core.avvio_automatico_attivo())
        v.addWidget(self.cb_avvio)
        if not tray_disponibile:
            v.addWidget(etichetta("La tray di sistema non è disponibile in questa sessione.", "avviso"))
        v.addWidget(etichetta("Per uscire davvero: menu della tray → Esci (oppure Ctrl+Q).", "nota"))
        self.cb_barra = QCheckBox("Usa la barra della finestra del sistema invece dei pulsanti a tema "
                                  "(vale dal prossimo avvio)")
        self.cb_barra.setChecked(bool(imp.get("barra_sistema")))
        v.addWidget(self.cb_barra)
        v.addWidget(sezione("Aggiornamenti"))
        self.agg_stato = etichetta(f"Versione installata: {core.VERSIONE}", wrap=True)
        self.b_verifica = bottone("↻ Verifica aggiornamenti", None, self._verifica,
                                  "Controlla su GitHub se c'è una versione nuova (non modifica nulla)")
        self.b_installa = bottone("Installa e riavvia", "primario", self._installa,
                                  "Scarica i commit nuovi e reinstalla (senza sudo); sessioni e chiave restano")
        self.b_installa.hide()
        self.cb_aggiornamenti = QCheckBox("Cerca aggiornamenti all'avvio (se c'è una versione nuova chiede se installarla)")
        self.cb_aggiornamenti.setChecked(imp["cerca_aggiornamenti"])
        v.addWidget(self.agg_stato)
        v.addLayout(riga(self.b_verifica, self.b_installa))
        v.addWidget(self.cb_aggiornamenti)
        v.addStretch(1)
        bb = QDialogButtonBox()
        bb.addButton(bottone("Salva", "primario"), QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(bottone("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _verifica(self):
        self.b_verifica.setEnabled(False)
        self.b_installa.hide()
        self.agg_stato.setText("Controllo su GitHub…")

        def ok(info):
            self.b_verifica.setEnabled(True)
            if not info["disponibile"]:
                self.agg_stato.setText(f"<span style='color:{GRN}'>✔ Tidy My Cloud è aggiornato</span> "
                                       f"(versione {info['installata']}).")
                return
            novita = "<br>".join("· " + n.split(" ", 1)[-1] for n in info["novita"][:8])
            self.agg_stato.setText(f"<span style='color:{YEL}'>Disponibile la versione {info['ultima']}</span> "
                                   f"(installata: {info['installata']}).<br><span style='color:{DIM}'>{novita}</span>")
            if info["aggiornabile"]:
                self.b_installa.setText(f"Installa {info['ultima']} e riavvia")
                self.b_installa.show()

        def ko(e):
            self.b_verifica.setEnabled(True)
            self.agg_stato.setText(f"<span style='color:{RED}'>Controllo non riuscito:</span> {e}")

        self.parent().lavora(core.controlla_aggiornamenti, ok, ko)

    def _installa(self):
        win = self.parent()
        if win._occupato:
            return messaggio(self, "C'è un'operazione in corso (scansione, esecuzione…): aspetta che finisca, "
                                   "poi aggiorna.", True)
        self.b_installa.setEnabled(False)
        self.b_verifica.setEnabled(False)
        self.agg_stato.setText("Aggiornamento in corso…")

        def ok(_uscita):
            self.agg_stato.setText(f"<span style='color:{GRN}'>✔ Aggiornato: Tidy My Cloud si riavvia…</span>")
            self.reject()                       # chiude le Opzioni prima di riavviare
            QTimer.singleShot(600, win.riavvia)

        def ko(e):
            self.b_installa.setEnabled(True)
            self.b_verifica.setEnabled(True)
            self.agg_stato.setText(f"<span style='color:{RED}'>Aggiornamento non riuscito:</span> {e}")

        if sistema.CONGELATO:
            # Windows: si scarica l'installatore, si chiude e lui installa e riapre il programma
            def ok_setup(setup):
                self.agg_stato.setText(f"<span style='color:{GRN}'>✔ Scaricato: installo e riapro…</span>")
                self.reject()
                QProcess.startDetached(str(setup), ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                                                    "/CLOSEAPPLICATIONS"])
                QTimer.singleShot(300, win.esci)
            win.lavora(core.scarica_installatore, ok_setup, ko)
            return
        win.lavora(core.installa_aggiornamento, ok, ko)

    def valori(self):
        b = self.gr.checkedButton()
        return {"icona": b.property("nome_icona") if b else core.ICONA_PREDEFINITA,
                "chiudi_in_tray": self.cb_tray.isChecked(), "barra_sistema": self.cb_barra.isChecked(),
                "cerca_aggiornamenti": self.cb_aggiornamenti.isChecked()}, self.cb_avvio.isChecked()


class DialogoEsclusioni(QDialog):
    """Cartelle e file che non devono mai essere proposti come doppioni (tutte le sessioni)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Esclusioni")
        self.resize(620, 520)
        e = core.esclusioni()
        v = QVBoxLayout(self)
        v.addWidget(sezione("Non considerare mai"))
        v.addWidget(etichetta(
            "Uno schema per riga. Senza «/» vale per il nome di qualunque cartella o file, ovunque si trovi "
            "(es. <b>node_modules</b>, <b>.git</b>, <b>*.tmp</b>, <b>AppData</b>). Con «/» è un percorso "
            "dalla radice con tutto ciò che contiene (es. <b>Foto/2014</b>, <b>*/Cache</b>). Maiuscole e "
            "minuscole non contano; * e ? come nei nomi di file.", "nota", wrap=True))
        self.schemi = QPlainTextEdit("\n".join(e["schemi"]))
        self.schemi.setPlaceholderText("node_modules\n.git\n*.tmp\nFoto/2014")
        v.addWidget(self.schemi, 1)
        self.nascosti = QCheckBox("Escludi file e cartelle nascosti (il nome inizia con il punto)")
        self.nascosti.setChecked(e["nascosti"])
        v.addWidget(self.nascosti)
        self.max_mb = QSpinBox()
        self.max_mb.setRange(0, 10_000_000)
        self.max_mb.setSuffix(" MB")
        self.max_mb.setSpecialValueText("nessun limite")
        self.max_mb.setValue(int(e["max_mb"] or 0))
        v.addLayout(riga(etichetta("Escludi i file più grandi di"), self.max_mb))
        v.addWidget(etichetta(
            "I file esclusi non vengono mai eliminati come doppioni, omonimi o spazzatura; se in un gruppo "
            "resta una sola copia, il gruppo sparisce. Le cartelle si spostano comunque con la struttura. "
            "La richiesta per l'IA non cambia: la risposta salvata resta valida.", "nota", wrap=True))
        bb = QDialogButtonBox()
        bb.addButton(bottone("Salva", "primario"), QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(bottone("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def valori(self):
        return {"schemi": self.schemi.toPlainText().splitlines(), "nascosti": self.nascosti.isChecked(),
                "max_mb": self.max_mb.value()}


class DialogoNonDoppioni(QDialog):
    """Gruppi segnati «non sono doppioni»: si possono far tornare tra le proposte."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Non sono doppioni")
        self.resize(640, 480)
        self.cambiati = False
        v = QVBoxLayout(self)
        v.addWidget(etichetta("Questi file identici non vengono più proposti come doppioni, in nessuna sessione "
                              "(es. un backup che vuoi tenere apposta). Selezionane qualcuno per farli tornare.",
                              "nota", wrap=True))
        self.lista = QListWidget()
        self.lista.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        v.addWidget(self.lista, 1)
        v.addLayout(riga(bottone("Riproponi i selezionati", "primario", self._togli_sel),
                         bottone("Riproponi tutti", "magenta", self._togli_tutti), None,
                         bottone("Chiudi", None, self.accept), stretch_fine=False))
        self._riempi()

    def _riempi(self):
        self.lista.clear()
        for k, x in sorted(core.non_doppioni().items(), key=lambda kv: kv[1].get("data", ""), reverse=True):
            dim = k.rsplit(":", 1)[-1]
            it = QListWidgetItem(f"{x.get('nome', '?')}   ·   {human(int(dim)) if dim.isdigit() else ''}   ·   "
                                 f"{data_breve(x.get('data'))}")
            it.setData(Qt.ItemDataRole.UserRole, k)
            self.lista.addItem(it)

    def _togli_sel(self):
        chiavi = [it.data(Qt.ItemDataRole.UserRole) for it in self.lista.selectedItems()]
        if chiavi:
            core.togli_non_doppioni(chiavi)
            self.cambiati = True
            self._riempi()

    def _togli_tutti(self):
        if self.lista.count() and chiedi_conferma(self, "Riproporre tutti?",
                                                  f"{self.lista.count()} gruppi torneranno tra i doppioni proposti."):
            core.togli_non_doppioni()
            self.cambiati = True
            self._riempi()


def differenza_data(t, rif):
    """Testo breve della differenza di data rispetto alla copia di riferimento (None = uguale o ignota)."""
    a, b = core.secondi_iso(t), core.secondi_iso(rif)
    if a is None or b is None or abs(a - b) < 60:
        return None
    d = abs(a - b)
    for unita, sec in (("anni", 365.25 * 86400), ("mesi", 30.44 * 86400), ("g", 86400), ("h", 3600), ("min", 60)):
        if d >= sec:
            q = d / sec
            testo = f"{q:.1f}".rstrip("0").rstrip(".") if q < 10 and unita in ("anni", "mesi") else f"{int(q)}"
            if unita == "anni" and testo == "1":
                unita = "anno"
            elif unita == "mesi" and testo == "1":
                unita = "mese"
            return f"{'più recente' if a > b else 'più vecchia'} di {testo} {unita}"
    return None


# ====================================================================== pagine

class Pagina(QWidget):
    titolo = ""
    in_cache = False    # True: si ricostruisce solo se analisi o scelte sono cambiate (pagine pesanti)

    def __init__(self, win):
        super().__init__()
        self._gen = None
        self.win = win
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(22, 16, 22, 16)
        self.v.setSpacing(10)

    @property
    def sess(self):
        return self.win.sess

    def aggiorna(self):
        pass


class PaginaScansione(Pagina):
    titolo = "SCANSIONE"

    def __init__(self, win):
        super().__init__(win)
        self.v.addWidget(sezione("Sessione"))
        self.info_sess = etichetta("", wrap=True)
        self.v.addWidget(pannello(riga(self.info_sess, None, bottone("Sessioni…", None, win.dialogo_sessioni),
                                       bottone("🔒 Protetti", None, win.dialogo_protetti,
                                               "Protegge la sessione con password o chiave di sicurezza (cifrata)"),
                                       stretch_fine=False)))
        self.tit_inv = sezione("Inventario del cloud")
        self.v.addWidget(self.tit_inv)
        self.nota_inv = etichetta("", "nota", True)
        self.v.addWidget(self.nota_inv)
        self.cards = QHBoxLayout()
        self.c_file, self.c_spazio, self.c_quota, self.c_eta = (Card("File"), Card("Spazio", YEL),
                                                                Card("Quota cloud", MAG), Card("Inventario"))
        for c in (self.c_file, self.c_spazio, self.c_quota, self.c_eta):
            self.cards.addWidget(c)
        self.v.addLayout(self.cards)
        self.b_avvia = bottone("▶ Avvia scansione", "primario", self.avvia)
        self.b_ferma = bottone("■ Ferma", "pericolo", self.ferma)
        self.b_ferma.setEnabled(False)
        self.b_recupera = bottone("⇪ Usa la scansione completata", "magenta", self.recupera,
                                  "rclone ha finito ma ha segnalato cartelle illeggibili: usa comunque i risultati")
        self.b_recupera.hide()
        self.b_hash = bottone("▶ Completa il confronto dei file", "magenta", lambda: self.win.occupata() or self._hash_locali(None),
                              "Il confronto dei file era stato fermato: riprendilo da dove era arrivato")
        self.b_hash.hide()
        self.v.addLayout(riga(self.b_avvia, self.b_ferma, self.b_recupera, self.b_hash))
        self.avvisi = etichetta("", "avviso", True)
        self.avvisi.hide()
        self.v.addWidget(self.avvisi)
        self.online = etichetta("", "nota", True)
        self.online.hide()
        self.v.addWidget(self.online)
        self.barra = QProgressBar()
        self.barra.setRange(0, 0)
        self.barra.hide()
        self.stato = etichetta("", "grande")
        self.v.addWidget(self.barra)
        self.v.addWidget(self.stato)
        self.errori = QPlainTextEdit()
        self.errori.setReadOnly(True)
        self.errori.setMaximumHeight(140)
        self.errori.hide()
        self.v.addWidget(self.errori)
        self.v.addWidget(sezione("Aggiorna solo alcune cartelle"))
        self.v.addWidget(etichetta(
            "Hai cambiato qualcosa a mano? Riscansiona solo quelle cartelle: il loro contenuto "
            "nell'inventario viene sostituito, il resto e le tue scelte restano. Anche col tasto destro "
            "sulle cartelle in ANALISI e STRUTTURA.", "nota", True))
        self.campo_c = QLineEdit()
        self.campo_c.setPlaceholderText("cartelle separate da ;   es.  Foto/2014; Backup telefono/Nexus 5")
        self.b_scegli_c = bottone("Scegli…", None, self._scegli_cartelle)
        self.b_rc = bottone("↻ Riscansiona cartelle", "primario",
                            lambda: self.riscansiona(self.campo_c.text().split(";")))
        self.v.addLayout(riga(self.campo_c, self.b_scegli_c, self.b_rc, stretch_fine=False))
        self.ultimi = etichetta("", "nota", True)
        self.v.addWidget(self.ultimi)
        self.v.addStretch(1)
        self.proc_c = None
        self.coda_c = []
        self.proc = None
        self.hash_in_corso = None      # {"fatti", "totale", "byte", "ferma"} mentre calcola gli hash
        self.timer = QTimer(self, timeout=self._progresso, interval=1500)
        self.timer_h = QTimer(self, timeout=self._progresso_hash, interval=500)

    def aggiorna(self):
        s = self.sess
        if not s:
            self.info_sess.setText("Nessuna sessione aperta.")
            self.b_avvia.setEnabled(False)
            return
        libero = self.proc is None and self.proc_c is None and self.hash_in_corso is None
        if s.locale:
            self.tit_inv.setText("Inventario della cartella")
            self.nota_inv.setText(
                "Tidy My Cloud elenca i file della cartella senza modificare nulla. Poi legge "
                "<b>solo i file che hanno la stessa dimensione di un altro</b> per capire se sono identici "
                "(prima pochi KB, il file intero solo se serve). Puoi fermarlo e riprenderlo.")
            self.c_quota.titolo = "DISCO"
        else:
            self.tit_inv.setText("Inventario del cloud")
            self.nota_inv.setText(
                "rclone elenca tutti i file con il loro hash, <b>senza scaricarli</b> e senza modificare nulla. "
                "Su centinaia di GB può volerci parecchio: puoi lasciarlo andare e chiudere la finestra solo "
                "alla fine.")
            self.c_quota.titolo = "QUOTA CLOUD"
        self.b_hash.setVisible(libero and s.locale and s.inv.exists()
                               and not (s.d.get("inventario") or {}).get("hash_completi", True))
        self.b_avvia.setEnabled(libero)
        self.b_rc.setEnabled(libero and s.inv.exists())
        self.b_scegli_c.setEnabled(libero and self.win.analisi is not None)
        agg = (s.d.get("inventario") or {}).get("aggiornamenti") or []
        self.ultimi.setText("Ultime cartelle aggiornate: " + "; ".join(
            f"{x['cartella']} ({x['prima']}→{x['dopo']} file, {data_breve(x['data'])})" for x in agg[-3:][::-1])
            if agg else "")
        self.b_recupera.setVisible(self.proc is None and s.scansione_recuperabile())
        av = (s.d.get("inventario") or {}).get("avvisi") or []
        self.avvisi.setVisible(bool(av))
        if av:
            esempi = "; ".join(sorted({a.split("ERROR :", 1)[-1].split(":", 1)[0].strip() for a in av})[:4])
            n = "1 cartella non leggibile è stata saltata" if len(av) == 1 else \
                f"{len(av)} cartelle non leggibili sono state saltate"
            self.avvisi.setText(f"▲ {n} ({esempi}). Il loro contenuto non viene analizzato né toccato."
                                + (" Il «Vault personale» di OneDrive è sempre chiuso per rclone: è normale."
                                   if s.tipo == "onedrive" else ""))
        n_online = (s.d.get("inventario") or {}).get("solo_online") or 0
        self.online.setVisible(bool(n_online))
        if n_online:
            quanti = f"{n_online:,}".replace(",", ".")
            self.online.setText(
                f"<span style='color:{CYA}'>☁ {quanti} file sono «solo online» (OneDrive, File su richiesta)</span>: "
                "non vengono mai aperti, per non farli scaricare, quindi non entrano nel confronto dei doppioni. "
                "Per controllare tutto OneDrive in una volta usa il pulsante <b>☁ OneDrive</b> nella nuova "
                "sessione: legge dal cloud, senza scaricare niente.")
        self.info_sess.setText(f"<span style='color:{CYA};font-size:18px'><b>{'🔒 ' if s.protetta else ''}{s.nome}</b></span>"
                               f"&nbsp;&nbsp;remote <b>{s.remote}</b><br>"
                               f"<span style='color:{DIM}'>{s.dir}</span>")
        inv = s.d.get("inventario")
        if inv:
            self.c_file.imposta(f"{inv['file']:,}".replace(",", "."), "file nell'inventario")
            self.c_spazio.imposta(human(inv["byte"]), "occupati")
            eta = s.eta_inventario_giorni()
            self.c_eta.imposta("OGGI" if not eta else f"{eta} GG", data_breve(inv["data"]),
                               ORG if eta and eta >= 3 else GRN)
            self.b_avvia.setText("↻ Rifai scansione")
        else:
            for c in (self.c_file, self.c_spazio):
                c.imposta("—", "")
            self.c_eta.imposta("DA FARE", "nessun inventario", MAG)
            self.b_avvia.setText("▶ Avvia scansione")
        q = s.d.get("quota_dopo") or s.d.get("quota_prima")
        if q and q.get("total"):
            self.c_quota.imposta(f"{100 * q.get('used', 0) / q['total']:.0f}%",
                                 f"{human(q.get('used', 0))} di {human(q['total'])}")
        else:
            self.c_quota.imposta("—", "rclone about")

    def avvia(self):
        s = self.sess
        if self.win.occupata():
            return
        if not s.locale and not sistema.trova_rclone():
            return messaggio(self, "rclone non trovato: serve per i cloud (le cartelle del PC no).", True)
        if s.d.get("inventario") and not chiedi_conferma(
                self, "Rifare la scansione?", "L'inventario attuale verrà sostituito. Le tue scelte restano "
                "salvate; quelle su file o cartelle che non esistono più verranno ignorate."):
            return
        self.tmp = s.dir / "inventario.json.parziale"
        if s.locale:
            return self._avvia_locale()
        self.proc = QProcess(self)
        self.proc.setStandardOutputFile(str(self.tmp))
        self.proc.readyReadStandardError.connect(
            lambda: self.errori.appendPlainText(bytes(self.proc.readAllStandardError()).decode(errors="replace")))
        s.segna_scansione_finita(False)
        self.t0 = time.time()
        self.errori.clear()
        self.errori.show()
        avvia_processo(self.proc, core.comando_scansione(s.remote), self._fine)
        self.barra.show()
        self.b_avvia.setEnabled(False)
        self.b_rc.setEnabled(False)
        self.b_ferma.setEnabled(True)
        self.timer.start()
        self._progresso()
        self.win.occupato(True)

    # -- cartella del PC: elenco fatto da Tidy My Cloud (solo metadati, niente file aperti)
    def _avvia_locale(self):
        s = self.sess
        self._ferma_locale = False
        self.proc = "locale"
        self.t0 = time.time()
        self.errori.clear()
        self.barra.show()
        self.b_avvia.setEnabled(False)
        self.b_rc.setEnabled(False)
        self.b_ferma.setEnabled(True)
        self.timer.start()
        self._progresso()

        def fatto(avvisi):
            self.timer.stop()
            self.barra.hide()
            self.b_ferma.setEnabled(False)
            self.proc = None
            for a in avvisi[:200]:
                self.errori.appendPlainText(a)
            self.errori.setVisible(bool(avvisi))
            self._registra(avvisi, 0)

        def fallito(e):
            self.timer.stop()
            self.barra.hide()
            self.b_ferma.setEnabled(False)
            self.proc = None
            self.stato.setText(f"✖ {e}")
            self.aggiorna()

        self.win.lavora(lambda: core.scansiona_locale(s.remote, self.tmp, lambda: self._ferma_locale),
                        fatto, fallito)

    def riscansiona(self, cartelle):
        cart = self.win.cartelle_scritte(cartelle)
        if not cart:
            return self.win.notifica("scrivi o scegli almeno una cartella")
        if self.win.occupata():
            return
        s = self.sess
        if not s.inv.exists():
            return messaggio(self, "Serve prima una scansione completa.", True)
        ex = s.d.get("esecuzione")
        if ex and not ex.get("finita"):
            return messaggio(self, "C'è un'esecuzione interrotta: riprendila o abbandonala prima.", True)
        self.campo_c.setText("; ".join(cart))
        self.coda_c, self.fatte_c = cart, []
        self.errori.clear()
        self.errori.show()
        self.win.occupato(True)
        self.aggiorna()
        self._prossima_c()

    def _prossima_c(self):
        if not self.coda_c:
            return self._fine_cartelle(True)
        c = self.coda_c[0]
        self.stato.setText(f"◢◤ riscansiono «{c}»…")
        self.barra.show()
        self.tmp_c = self.sess.dir / "cartella.json.parziale"
        if self.sess.locale:
            self.proc_c = "locale"
            radice = Path(os.path.expanduser(self.sess.remote)) / c

            def lavoro():
                if not radice.is_dir():
                    return None              # cartella sparita
                return core.scansiona_locale(radice, self.tmp_c)

            def fatto(avvisi):
                for a in (avvisi or [])[:100]:
                    self.errori.appendPlainText(a)
                self._fine_c(c, core.CARTELLA_NON_TROVATA if avvisi is None else 0, QProcess.ExitStatus.NormalExit)

            def fallito(e):
                self.errori.appendPlainText(e)
                self._fine_c(c, 1, QProcess.ExitStatus.CrashExit)
            self.win.lavora(lavoro, fatto, fallito)
            return
        self.proc_c = QProcess(self)
        self.proc_c.setStandardOutputFile(str(self.tmp_c))
        self.proc_c.readyReadStandardError.connect(
            lambda: self.errori.appendPlainText(bytes(self.proc_c.readAllStandardError()).decode(errors="replace")))
        avvia_processo(self.proc_c, core.comando_scansione(core.rpath(self.sess.remote, c)),
                       lambda codice, st, c=c: self._fine_c(c, codice, st))

    def _fine_c(self, c, codice, st):
        self.proc_c = None
        self.barra.hide()
        if st != QProcess.ExitStatus.NormalExit:
            self.errori.appendPlainText(f"scansione di «{c}» interrotta")
            return self._fine_cartelle(False)
        sparita = codice == core.CARTELLA_NON_TROVATA
        try:
            prima, dopo = self.sess.unisci_scansione_cartella(c, self.tmp_c, non_trovata=sparita)
        except Errore as e:
            messaggio(self, str(e), True)
            return self._fine_cartelle(False)
        self.fatte_c.append(f"{c}: {prima} → {dopo} file" + (" (cartella non più presente)" if sparita else ""))
        self.coda_c.pop(0)
        self._prossima_c()

    def _fine_cartelle(self, ok):
        self.coda_c = []
        self.win.occupato(False)
        try:
            self.tmp_c.unlink(missing_ok=True)
        except AttributeError:
            pass
        if not self.errori.toPlainText().strip():
            self.errori.hide()
        testo = ("✔ " if ok else "✖ ") + " · ".join(self.fatte_c or ["nessuna cartella aggiornata"])
        self.stato.setText(testo)
        if self.fatte_c:
            if self.sess.locale:
                return self._hash_locali(testo)
            self.win.nuova_analisi(vai=None)
        self.aggiorna()

    # -- cartelle del PC: hash solo dei possibili doppioni
    def _hash_locali(self, testo_prima):
        s = self.sess
        st = self.hash_in_corso = {"fatti": 0, "totale": 0, "byte": 0, "ferma": False, "t0": time.time()}

        def avanz(f, tot, b):
            st.update(fatti=f, totale=tot, byte=b)

        def fatto(n):
            self.timer_h.stop()
            self.hash_in_corso = None
            self.b_ferma.setEnabled(False)
            self.barra.hide()
            fermato = st["ferma"]
            self.stato.setText((testo_prima + " · " if testo_prima else "") +
                               (f"■ confronto fermato ({n} file confrontati): riprendilo col pulsante"
                                if fermato else f"✔ confronto completato: {n} file letti per trovare i doppioni"))
            self.win.nuova_analisi(vai=None)
            self.aggiorna()

        def fallito(e):
            self.timer_h.stop()
            self.hash_in_corso = None
            self.b_ferma.setEnabled(False)
            self.barra.hide()
            self.aggiorna()
            messaggio(self, e, True)

        self.barra.setRange(0, 0)
        self.barra.show()
        self.b_ferma.setEnabled(True)
        self.b_avvia.setEnabled(False)
        self.b_hash.hide()
        self.timer_h.start()
        self.win.lavora(lambda: s.completa_hash_locali(avanz, lambda: st["ferma"]), fatto, fallito)

    def _progresso_hash(self):
        st = self.hash_in_corso
        if not st:
            return
        if st["totale"]:
            self.barra.setRange(0, st["totale"])
            self.barra.setValue(st["fatti"])
        t = int(time.time() - st["t0"])
        self.stato.setText(f"◢◤ confronto dei file con la stessa dimensione: {st['fatti']:,}/{st['totale']:,} · "
                           f"{human(st['byte'])} letti · {t // 60:02d}:{t % 60:02d}".replace(",", "."))

    def _scegli_cartelle(self):
        a = self.win.analisi
        if not a:
            return
        d = DialogoCartelle(self, sorted(a.cartelle, key=str.lower), "Scegli le cartelle")
        if d.exec() == QDialog.DialogCode.Accepted and d.scelte:
            self.campo_c.setText("; ".join(d.scelte))

    def _progresso(self):
        n = core.conta_righe_parziali(self.tmp)
        t = int(time.time() - self.t0)
        self.stato.setText(f"◢◤ {n:,} file trovati · {t // 60:02d}:{t % 60:02d}".replace(",", "."))

    def ferma(self):
        if self.hash_in_corso:
            self.hash_in_corso["ferma"] = True
        if self.proc == "locale":
            self._ferma_locale = True
            return
        if self.proc_c == "locale":
            self.coda_c = self.coda_c[:1]
            return
        if self.proc:
            self.proc.kill()
        if self.proc_c:
            self.coda_c = []
            self.proc_c.kill()

    def _fine(self, codice, stato_uscita):
        self.timer.stop()
        self.barra.hide()
        self.b_ferma.setEnabled(False)
        self.proc = None
        self.win.occupato(False)
        if stato_uscita != QProcess.ExitStatus.NormalExit:
            self.stato.setText("✖ scansione interrotta")
            self.aggiorna()
            return
        self.sess.segna_scansione_finita()
        avvisi = [r for r in self.errori.toPlainText().splitlines() if "ERROR" in r]
        self._registra(avvisi, codice)

    def recupera(self):
        self._registra([r for r in self.errori.toPlainText().splitlines() if "ERROR" in r], 0)

    def _registra(self, avvisi, codice):
        try:
            self.sess.registra_inventario(self.sess.scansione_parziale, avvisi)
        except Errore as e:
            self.stato.setText(f"✖ scansione fallita (codice {codice})")
            self.aggiorna()
            return messaggio(self, str(e), True)
        if not self.errori.toPlainText().strip():
            self.errori.hide()
        elif avvisi:
            # Le righe di rclone («Failed to lsjson with N errors…») sembrano un fallimento: non lo sono
            nomi = sorted({a.split("ERROR :", 1)[-1].split(":", 1)[0].strip() for a in avvisi})
            una = len(avvisi) == 1
            self.errori.appendPlainText(
                f"\n✔ Scansione completa e registrata. Le righe qui sopra riguardano solo "
                f"{len(avvisi)} cartell{'a' if una else 'e'} che il cloud non lascia leggere "
                f"({'; '.join(nomi[:6])}): saltat{'a' if una else 'e'}, non analizzat{'a' if una else 'e'} "
                f"e mai toccat{'a' if una else 'e'}."
                + (" Il «Vault personale» di OneDrive è sempre chiuso per rclone." if self.sess.tipo == "onedrive"
                   else ""))
        testo = "✔ scansione completata" + (f" ({len(avvisi)} cartell{'a' if len(avvisi) == 1 else 'e'}"
                                            " non leggibil" + ("e" if len(avvisi) == 1 else "i") +
                                            ")" if avvisi else "")
        self.stato.setText(testo)
        self.win.leggi_quota("quota_prima", lambda _q: self.aggiorna())
        if self.sess.locale:
            return self._hash_locali(testo)
        self.win.nuova_analisi(vai=None)
        self.aggiorna()


class PaginaAnalisi(Pagina):
    titolo = "ANALISI"

    def __init__(self, win):
        super().__init__(win)
        h = QHBoxLayout()
        self.c = {k: Card(t, col) for k, t, col in [
            ("file", "File", CYA), ("spazio", "Spazio", CYA), ("gruppi", "Gruppi doppioni", MAG),
            ("recup", "Recuperabile", YEL), ("omon", "Omonimi", ORG), ("spazz", "Spazzatura", DIM)]}
        for c in self.c.values():
            h.addWidget(c)
        self.v.addLayout(h)
        self.v.addWidget(sezione("Cartelle (come le vedrà l'IA)"))
        self.prof = QSpinBox(minimum=1, maximum=8)
        self.figli = QSpinBox(minimum=5, maximum=500)
        self.mindim = QSpinBox(minimum=0, maximum=10_000_000)
        self.mindim.setSuffix(" B")
        self.v.addLayout(riga(etichetta("Profondità"), self.prof, 12, etichetta("Sottocartelle per cartella"),
                              self.figli, 12, etichetta("Doppioni da"), self.mindim,
                              bottone("Ricalcola", None, self.ricalcola,
                                      "Più profondità = IA più precisa ma richiesta più lunga")))
        self.albero = QTreeWidget()
        self.albero.setColumnCount(6)
        self.albero.setHeaderLabels(["Cartella", "File", "Spazio", "Anni", "Con copie", "Indizio"])
        self.albero.setAlternatingRowColors(True)
        regolabili(self.albero, "analisi", [420, 80, 95, 95, 100, 170])
        self.albero.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        menu_contestuale(self.albero, lambda: self.win.voci_cartelle(
            [i.data(0, Qt.ItemDataRole.UserRole) for i in self.albero.selectedItems()]))
        self.v.addWidget(self.albero, 1)
        self.token = etichetta("", "nota")
        self.v.addLayout(riga(self.token, None, bottone_apri(
            self.win, self.albero, lambda: [i.data(0, Qt.ItemDataRole.UserRole) for i in self.albero.selectedItems()]),
            stretch_fine=False))

    def ricalcola(self):
        o = self.sess.d["opzioni"]
        o.update(profondita=self.prof.value(), max_figli=self.figli.value(), min_dim=self.mindim.value())
        self.sess.salva()
        self.win.nuova_analisi()

    def aggiorna(self):
        s = self.sess
        if not s:
            return
        o = s.d["opzioni"]
        self.prof.setValue(o["profondita"])
        self.figli.setValue(o["max_figli"])
        self.mindim.setValue(o["min_dim"])
        a = self.win.analisi
        self.albero.clear()
        if not a:
            for c in self.c.values():
                c.imposta("—")
            self.token.setText("Fai prima la scansione.")
            return
        self.c["file"].imposta(f"{a.totale_file:,}".replace(",", "."))
        self.c["spazio"].imposta(human(a.totale_byte))
        self.c["gruppi"].imposta(len(a.gruppi), "stesso contenuto")
        self.c["recup"].imposta(human(a.recuperabile), "eliminando i doppioni")
        self.c["omon"].imposta(len(a.omonimi), "stesso nome, diversi")
        self.c["spazz"].imposta(len(a.spazzatura), "Thumbs.db, ~$…")
        nodi = {}
        for p in sorted(a.stat_cartelle, key=str.lower):
            st = a.stat_cartelle[p]
            ind = f"{st['indizio'][0]}: {st['indizio'][1]}" if st["indizio"][0] else ""
            it = QTreeWidgetItem([nome(p), str(st["n"]), human(st["s"]), st["anni"],
                                  human(st["dup"]) if st["dup"] else "", ind])
            it.setData(0, Qt.ItemDataRole.UserRole, p)
            for col in (1, 2, 4):
                it.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if st["dup"]:
                it.setForeground(4, QBrush(QColor(MAG)))
            if ind:
                it.setForeground(5, QBrush(QColor(YEL if "?" not in ind else DIM)))
            (nodi.get(padre(p)) or self.albero.invisibleRootItem()).addChild(it)
            nodi[p] = it
        n = len(s.prompt())
        self.token.setText(f"Riepilogo per l'IA: {len(a.righe)} righe, profondità {a.profondita}, "
                           f"~{n // 4:,} token ({n:,} caratteri)".replace(",", "."))


class PaginaIA(Pagina):
    titolo = "IA"

    def __init__(self, win):
        super().__init__(win)
        sp = QSplitter()
        # --- sinistra: istruzioni e risposta incollata
        sx = QWidget()
        vs = QVBoxLayout(sx)
        vs.setContentsMargins(0, 0, 8, 0)
        vs.addWidget(sezione("Istruzioni per l'IA"))
        self.istr = QPlainTextEdit()
        self.istr.textChanged.connect(lambda: self.t_istr.start())
        self.t_istr = QTimer(self, singleShot=True, interval=700, timeout=self._salva_istr)
        vs.addWidget(self.istr, 2)
        vs.addLayout(riga(bottone("Ripristina predefinite", None,
                                  lambda: self.istr.setPlainText(core.ISTRUZIONI_DEFAULT)),
                          bottone("Vedi richiesta completa", None, self.vedi_prompt)))
        vs.addWidget(sezione("Risposta (copia manuale)"))
        self.incolla = QPlainTextEdit()
        self.incolla.setPlaceholderText("Incolla qui la risposta dell'IA (il JSON) e premi IMPORTA")
        vs.addWidget(self.incolla, 2)
        vs.addLayout(riga(bottone("⇣ Importa risposta", "primario", self.importa)))
        sp.addWidget(sx)
        # --- destra: motore
        dx = QWidget()
        vd = QVBoxLayout(dx)
        vd.setContentsMargins(8, 0, 0, 0)
        vd.addWidget(sezione("Motore"))
        self.gr = QButtonGroup(self)
        self.r_man = QRadioButton("Copia manuale  ·  gratis (claude.ai / gemini.google.com)")
        self.r_gem = QRadioButton("Gemini API  ·  chiave gratuita, 1 richiesta")
        self.r_cla = QRadioButton("Claude Code (Haiku)  ·  usa il limite del piano Pro")
        for i, r in enumerate((self.r_man, self.r_gem, self.r_cla)):
            self.gr.addButton(r, i)
            vd.addWidget(r)
        self.gr.idClicked.connect(self._provider)
        self.box_gem = QWidget()
        g = QGridLayout(self.box_gem)
        g.setContentsMargins(24, 4, 0, 4)
        self.chiave = QLineEdit()
        self.chiave.setEchoMode(QLineEdit.EchoMode.Password)
        self.chiave.setPlaceholderText("chiave API di Google AI Studio")
        occhio = bottone("👁", None, lambda: self.chiave.setEchoMode(
            QLineEdit.EchoMode.Normal if self.chiave.echoMode() == QLineEdit.EchoMode.Password
            else QLineEdit.EchoMode.Password))
        occhio.setFixedWidth(46)
        self.chiave.textEdited.connect(lambda _: self._stato_test())
        self.modello = QComboBox()
        self.modello.setToolTip("Modelli che la tua chiave può usare (elenco letto da Google)")
        self.modello.activated.connect(self._salva_modello)
        self._modelli = []            # [(id, nome)] letti da Google; vuoto = elenco non ancora letto
        self._modelli_per = ""        # chiave con cui è stato letto l'elenco
        self._errore_elenco = ""
        self._test_ko = ("", "")      # (impronta chiave+modello, errore) dell'ultimo test fallito
        self.b_elenco = bottone("↻", None, self.carica_modelli, "Rileggi l'elenco dei modelli da Google")
        self.b_elenco.setFixedWidth(46)
        self.b_test = bottone("✔ Test", None, self.test_gemini,
                              "Prova chiave e modello con una richiesta minima (pochi token)")
        g.addWidget(etichetta("Chiave"), 0, 0)
        g.addWidget(self.chiave, 0, 1)
        g.addWidget(occhio, 0, 2)
        g.addWidget(bottone("Salva", None, self.salva_chiave), 0, 3)
        g.addWidget(etichetta("Modello"), 1, 0)
        g.addWidget(self.modello, 1, 1)
        g.addWidget(self.b_elenco, 1, 2)
        g.addWidget(self.b_test, 1, 3)
        self.stato_test = etichetta("", wrap=True)
        g.addWidget(self.stato_test, 2, 1, 1, 3)
        self.stato_chiave = etichetta("", "nota", True)
        g.addWidget(self.stato_chiave, 3, 1, 1, 3)
        g.setColumnStretch(1, 1)
        vd.addWidget(self.box_gem)
        vd.addWidget(sezione("Richiesta"))
        self.info = etichetta("", wrap=True)
        vd.addWidget(pannello(QVBoxLayout()))
        vd.itemAt(vd.count() - 1).widget().layout().addWidget(self.info)
        self.b_copia = bottone("⧉ Copia richiesta per l'IA", "primario", self.copia,
                               "Copia negli appunti il testo da incollare in una chat IA")
        self.b_invia = bottone("⚡ Invia (1 richiesta)", "primario", self.invia)
        self.b_riapplica = bottone("↺ Riapplica risposta salvata", None, self.riapplica,
                                   "Riapplica l'ultima risposta senza nuove richieste")
        vd.addLayout(riga(self.b_copia, self.b_invia))
        vd.addLayout(riga(self.b_riapplica))
        vd.addWidget(sezione("Esito"))
        self.esito = QPlainTextEdit()
        self.esito.setReadOnly(True)
        vd.addWidget(self.esito, 1)
        sp.addWidget(dx)
        sp.setSizes([600, 520])
        self.v.addWidget(sp, 1)

    def aggiorna(self):
        s = self.sess
        if not s:
            return
        self.istr.blockSignals(True)
        if self.istr.toPlainText() != s.d["istruzioni"]:
            self.istr.setPlainText(s.d["istruzioni"])
        self.istr.blockSignals(False)
        prov = s.d["ia"].get("provider", "manuale")
        {"manuale": self.r_man, "gemini": self.r_gem, "claude": self.r_cla}[prov].setChecked(True)
        if s.d["ia"].get("modello_gemini") in core.MODELLI_RITIRATI or not s.d["ia"].get("modello_gemini"):
            s.d["ia"]["modello_gemini"] = core.MODELLO_GEMINI    # ritirato da Google per le chiavi nuove
            s.salva()
        self._riempi_modelli()
        k = core.leggi_chiave_gemini()
        if k and not self.chiave.text():
            self.chiave.setText(k)
        if prov == "gemini" and k and self._modelli_per != k and self.b_elenco.isEnabled():
            self.carica_modelli()
        self.stato_chiave.setText(
            "da variabile GEMINI_API_KEY" if os.environ.get("GEMINI_API_KEY") else
            f"salvata in {core.CHIAVE_GEMINI} (leggibile solo da te)" if core.CHIAVE_GEMINI.exists() else
            "nessuna chiave salvata")
        self._provider(self.gr.checkedId())
        a = self.win.analisi
        if not a:
            self.info.setText("Fai prima la scansione.")
            for b in (self.b_copia, self.b_invia, self.b_riapplica):
                b.setEnabled(False)
            return
        n = len(s.prompt())
        salv = s.risposta_salvata()
        testo = f"<b>{len(a.righe)}</b> cartelle · <b>~{n // 4:,}</b> token<br>".replace(",", ".")
        if salv:
            testo += (f"<span style='color:{GRN}'>✔ Risposta già salvata per questo riepilogo</span> "
                      f"({salv['provider']}, {data_breve(salv['quando'])}): <b>non serve un'altra richiesta</b>.")
        else:
            testo += f"<span style='color:{DIM}'>Nessuna risposta salvata per questo riepilogo.</span>"
        _, vecchie = core.separa_da_decidere([r for r in s.d["regole"] if r.get("origine") == "ia"])
        if vecchie and salv:
            testo += (f"<br><span style='color:{ORG}'>▲ {len(vecchie)} regole dell'IA spostano cartelle in "
                      "«da_decidere/…» (creerebbero una cartella con quel nome). Premi <b>Riapplica</b>: "
                      "restano dove sono e passano tra quelle da decidere.</span>")
        if n > 120_000:
            testo += (f"<br><span style='color:{ORG}'>Richiesta lunga: con un account gratuito conviene "
                      f"ridurre la profondità in ANALISI.</span>")
        self.info.setText(testo)
        self.b_copia.setEnabled(True)
        self.b_riapplica.setEnabled(bool(salv))
        self._stato_test()
        if s.d["note_ia"] and not self.esito.toPlainText():
            self.esito.setPlainText("Note dell'IA:\n" + s.d["note_ia"])

    def _provider(self, i):
        prov = ["manuale", "gemini", "claude"][max(i, 0)]
        self.box_gem.setVisible(prov == "gemini")
        self.b_invia.setVisible(prov != "manuale")
        self.b_invia.setText("⚡ Invia a Gemini (1 richiesta)" if prov == "gemini" else "⚡ Invia a Claude Code")
        if self.sess and self.sess.d["ia"].get("provider") != prov:
            self.sess.d["ia"]["provider"] = prov
            self.sess.salva()
        if prov == "gemini" and self.chiave.text().strip() and self._modelli_per != self.chiave.text().strip() \
                and self.b_elenco.isEnabled():
            self.carica_modelli()
        self._stato_test()

    def _salva_istr(self):
        if self.sess and self.istr.toPlainText() != self.sess.d["istruzioni"]:
            self.sess.d["istruzioni"] = self.istr.toPlainText()
            self.sess.salva()
            self.aggiorna()

    # ---- Gemini: elenco modelli, test, invio abilitato solo dopo un test riuscito
    def _modello_scelto(self):
        return self.modello.currentData() or (self.sess.d["ia"].get("modello_gemini") if self.sess else "") \
            or core.MODELLO_GEMINI

    def _riempi_modelli(self):
        scelto = (self.sess.d["ia"].get("modello_gemini") if self.sess else "") or core.MODELLO_GEMINI
        voci = list(self._modelli)
        if scelto not in [m for m, _ in voci]:
            voci.insert(0, (scelto, scelto + ("" if not self._modelli else "  (non nell'elenco della chiave)")))
        self.modello.blockSignals(True)
        self.modello.clear()
        for mid, nome_m in voci:
            self.modello.addItem(nome_m, mid)
            self.modello.setItemData(self.modello.count() - 1, mid, Qt.ItemDataRole.ToolTipRole)
        self.modello.setCurrentIndex(max(0, self.modello.findData(scelto)))
        self.modello.blockSignals(False)

    def carica_modelli(self):
        k = self.chiave.text().strip()
        if not k:
            self.stato_test.setText(f"<span style='color:{ORG}'>Inserisci la chiave per vedere i modelli.</span>")
            return
        self.b_elenco.setEnabled(False)
        self.stato_test.setText(f"<span style='color:{DIM}'>⟳ leggo l'elenco dei modelli…</span>")

        def ok(lista):
            self.b_elenco.setEnabled(True)
            self._modelli, self._modelli_per, self._errore_elenco = lista, k, ""
            self._riempi_modelli()
            self._stato_test()

        def ko(e):
            self.b_elenco.setEnabled(True)
            self._modelli_per, self._errore_elenco = k, e   # non riprovare da solo a ogni aggiornamento
            self._stato_test()
        self.win.lavora(lambda: core.modelli_gemini(k), ok, ko)

    def _gemini_ok(self):
        return bool(self.sess) and self.sess.d["ia"].get("gemini_ok") == core.impronta_gemini(
            self._modello_scelto(), self.chiave.text().strip())

    def _stato_test(self):
        """Il pulsante Invia (Gemini) si accende solo se chiave e modello scelti hanno passato il test."""
        if not self.sess:
            return
        prov = self.sess.d["ia"].get("provider", "manuale")
        provato = self._gemini_ok()
        if prov == "gemini" and self.b_elenco.isEnabled() and self.b_test.isEnabled():   # niente in corso
            mod = self._modello_scelto()
            imp = core.impronta_gemini(mod, self.chiave.text().strip())
            if not self.chiave.text().strip():
                t = f"<span style='color:{ORG}'>Inserisci la chiave</span>, poi scegli il modello e premi ✔ Test."
            elif provato:
                t = f"<span style='color:{GRN}'>✔ Test superato con {mod}</span>: puoi inviare la richiesta."
            elif self._test_ko[0] == imp:
                t = (f"<span style='color:{RED}'>✖ Test fallito con {mod}</span>: prova un altro modello "
                     "(dettagli in ESITO)")
            else:
                t = (f"<span style='color:{ORG}'>Scegli il modello e premi ✔ Test</span>: "
                     "l'invio si abilita quando il test riesce.")
            if self._errore_elenco:
                t += f"<br><span style='color:{RED}'>✖ elenco dei modelli non letto: {self._errore_elenco}</span>"
            self.stato_test.setText(t)
        self.b_invia.setEnabled(bool(self.win.analisi) and (prov != "gemini" or provato))

    def test_gemini(self):
        k, mod = self.chiave.text().strip(), self._modello_scelto()
        if not k:
            return messaggio(self, "Inserisci prima la chiave API di Gemini (Google AI Studio).", True)
        self.b_test.setEnabled(False)
        self.stato_test.setText(f"<span style='color:{DIM}'>⟳ provo {mod}…</span>")

        def ok(t):
            self.b_test.setEnabled(True)
            self._test_ko = ("", "")
            if k != core.leggi_chiave_gemini():
                core.salva_chiave_gemini(k)     # la chiave provata è quella che userà l'invio
            self.sess.d["ia"]["gemini_ok"] = core.impronta_gemini(mod, k)
            self.sess.salva()
            self.aggiorna()
            self.win.notifica(f"test Gemini riuscito ({mod}: «{t}»)")
            self.esito.setPlainText(f"✔ Test di {mod} riuscito (risposta: «{t}»).\n"
                                    "Ora puoi premere «Invia a Gemini».")

        def ko(e):
            self.b_test.setEnabled(True)
            if self.sess.d["ia"].get("gemini_ok"):
                self.sess.d["ia"]["gemini_ok"] = ""
                self.sess.salva()
            self._test_ko = (core.impronta_gemini(mod, k), e)
            self.esito.setPlainText(f"✖ Test di {mod} fallito:\n{e}")
            self._stato_test()
        self.win.lavora(lambda: core.prova_gemini(mod, k), ok, ko)

    def _salva_modello(self, *_):
        if self.sess:
            self.sess.d["ia"]["modello_gemini"] = self._modello_scelto()
            self.sess.salva()
        self._stato_test()

    def salva_chiave(self):
        core.salva_chiave_gemini(self.chiave.text())
        self._modelli_per = ""
        self.aggiorna()
        self.win.notifica("chiave Gemini salvata" if self.chiave.text() else "chiave Gemini rimossa")

    def vedi_prompt(self):
        if not self.win.analisi:
            return
        d = QDialog(self)
        d.setWindowTitle("Richiesta completa")
        d.resize(900, 700)
        v = QVBoxLayout(d)
        t = QPlainTextEdit(self.sess.prompt())
        t.setReadOnly(True)
        v.addWidget(t)
        v.addWidget(bottone("Chiudi", None, d.accept))
        d.exec()

    def copia(self):
        self._salva_istr()
        QGuiApplication.clipboard().setText(self.sess.prompt())
        core.scrivi_atomico(self.sess.dir / "richiesta_ia.txt", self.sess.prompt())
        self.esito.setPlainText(
            "Richiesta copiata negli appunti.\n\n"
            "1. Apri claude.ai o gemini.google.com (va bene anche un account gratuito)\n"
            "2. Incolla (Ctrl+V) e invia\n"
            "3. Copia tutta la risposta e incollala nel riquadro RISPOSTA qui a sinistra\n"
            "4. Premi IMPORTA RISPOSTA\n\n"
            f"(La richiesta è anche in {self.sess.dir / 'richiesta_ia.txt'})")
        self.win.notifica("richiesta copiata negli appunti")

    def _applica(self, testo, provider):
        try:
            err = self.sess.applica_risposta(testo, provider)
        except Errore as e:
            core.scrivi_atomico(self.sess.dir / "risposta_non_valida.txt", testo)
            messaggio(self, f"{e}\n\nLa risposta è stata salvata in risposta_non_valida.txt", True)
            return False
        s = self.sess
        righe = [f"✔ {len(s.d['regole'])} regole di spostamento, {len(s.d['da_decidere'])} cartelle da decidere."]
        if s.d["note_ia"]:
            righe += ["", "Note dell'IA:", s.d["note_ia"]]
        if err:
            righe += ["", "Scartate:"] + [f"  · {e}" for e in err]
        righe += ["", "Prosegui con DOPPIONI e STRUTTURA per controllare e correggere."]
        self.esito.setPlainText("\n".join(righe))
        self.win.cambiato()
        self.aggiorna()
        return True

    def importa(self):
        t = self.incolla.toPlainText().strip()
        if not t:
            return messaggio(self, "Incolla prima la risposta dell'IA.", True)
        if self._applica(t, "manuale"):
            self.incolla.clear()

    def riapplica(self):
        salv = self.sess.risposta_salvata()
        if salv:
            self._applica(salv["testo"], salv["provider"])

    def invia(self):
        s = self.sess
        self._salva_istr()
        prov = s.d["ia"]["provider"]
        if s.risposta_salvata() and not chiedi_conferma(
                self, "Nuova richiesta?", "Esiste già una risposta per questo riepilogo. "
                "Una nuova richiesta consuma quota: vuoi davvero rifarla?"):
            return
        if prov == "gemini":
            if not self._gemini_ok():
                return messaggio(self, "Prima premi ✔ Test: l'invio parte solo con chiave e modello provati.", True)
            prompt, mod = s.prompt(), self._modello_scelto()
            fn = lambda: core.chiama_gemini(prompt, mod)  # noqa: E731
        else:
            prompt, cwd = s.prompt(), s.dir
            fn = lambda: core.chiama_claude(prompt, cwd)  # noqa: E731
        self.b_invia.setEnabled(False)
        self.esito.setPlainText(f"⟳ richiesta in corso a {prov}…")
        self.win.lavora(fn, lambda t: (self.b_invia.setEnabled(True), self._applica(t, prov)),
                        lambda e: (self._stato_test(), self.esito.setPlainText("✖ " + e)))


class PaginaDoppioni(Pagina):
    titolo = "DOPPIONI"
    in_cache = True

    def __init__(self, win):
        super().__init__(win)
        self.cartelle = []          # filtro: mostra solo ciò che sta in queste cartelle
        self._crea_filtro()
        self.tabs = QTabWidget()
        self.v.addWidget(self.tabs, 1)
        self._crea_gruppi()
        self._crea_gemelle()
        self._crea_omonimi()
        self._crea_spazzatura()
        self._crea_cerca()
        self.gruppi_di_coppia = {}

    # ---- filtro per cartella
    def _crea_filtro(self):
        self.f_cart = QLineEdit()
        self.f_cart.setPlaceholderText("tutte le cartelle — scrivi o scegli una cartella per vedere solo i suoi "
                                       "doppioni (più cartelle separate da ;)")
        self.f_cart.returnPressed.connect(lambda: self.imposta_cartelle(self.f_cart.text().split(";")))
        self.modo = QComboBox()
        self.modo.addItems(["almeno una copia qui", "tutte le copie qui dentro", "copie qui E fuori"])
        self.modo.setToolTip("Quali gruppi mostrare per la cartella scelta:\n"
                             "· almeno una copia qui: tutti i file della cartella che hanno doppioni\n"
                             "· tutte le copie qui dentro: doppioni interni alla cartella\n"
                             "· copie qui E fuori: file della cartella che esistono anche altrove")
        self.modo.currentIndexChanged.connect(lambda *_: self.aggiorna())
        self.b_tutto = bottone("✖", None, lambda: self.imposta_cartelle([]), "Togli il filtro: tutte le cartelle")
        self.v.addLayout(riga(etichetta("Percorso"), self.f_cart, bottone("Scegli…", None, self._scegli_cartella),
                              self.modo, self.b_tutto, stretch_fine=False))
        self.b_qui = bottone("Tieni le copie QUI", "primario", lambda: self._tieni_dove(True),
                             "Per ogni gruppo mostrato tiene una copia dentro la cartella e "
                             "manda nel cestino le altre")
        self.b_fuori = bottone("Tieni le copie FUORI", "magenta", lambda: self._tieni_dove(False),
                               "Per ogni gruppo mostrato che ha una copia anche fuori, tiene quella fuori e "
                               "manda nel cestino le copie in questa cartella")
        self.info_filtro = etichetta("", "nota")
        self.riga_az = QWidget()
        h = QHBoxLayout(self.riga_az)
        h.setContentsMargins(0, 0, 0, 0)
        for w in (self.b_qui, self.b_fuori, self.info_filtro):
            h.addWidget(w)
        h.addStretch(1)
        self.v.addWidget(self.riga_az)
        self.riga_az.hide()

    def imposta_cartelle(self, cartelle):
        """Mostra solo i doppioni di queste cartelle (lista vuota = tutto)."""
        self.cartelle = self.win.cartelle_scritte(cartelle)
        self.f_cart.setText("; ".join(self.cartelle))
        self.riga_az.setVisible(bool(self.cartelle))
        self.aggiorna()

    def _scegli_cartella(self):
        a = self.win.analisi
        if not a:
            return
        d = DialogoCartelle(self, sorted(a.cartelle, key=str.lower), "Doppioni di quali cartelle?")
        if d.exec() == QDialog.DialogCode.Accepted and d.scelte:
            self.imposta_cartelle(d.scelte)

    def _qui(self, p):
        return any(p == c or p.startswith(c + "/") for c in self.cartelle)

    def _gruppo_visibile(self, g):
        if not self.cartelle:
            return True
        n_qui = sum(1 for f in g.files if self._qui(f.p))
        m = self.modo.currentIndex()
        if m == 0:
            return n_qui > 0
        if m == 1:
            return n_qui == len(g.files)
        return 0 < n_qui < len(g.files)

    def _tieni_dove(self, qui):
        s = self.sess
        rango = core.criterio_copia(s)
        cambiati, liberati = [], 0
        for g in self.m_gr.dati:
            dentro_ = [f for f in g.files if self._qui(f.p)]
            fuori = [f for f in g.files if not self._qui(f.p)]
            scelta = dentro_ if qui else fuori
            if not scelta:
                continue
            tieni = min(scelta, key=rango).p
            cambiati.append((g, tieni))
            liberati += g.s * (len(g.files) - 1)
        if not cambiati:
            return self.win.notifica("nessun gruppo a cui applicarlo")
        dove_ = "dentro" if qui else "fuori da"
        if not chiedi_conferma(self, "Scelta per tutti i gruppi mostrati",
                               f"{len(cambiati)} gruppi: tengo una copia {dove_} «{'; '.join(self.cartelle)}» e "
                               f"le altre andranno nel cestino quando esegui il piano ({human(liberati)}).\n\n"
                               "Le scelte fatte a mano su questi gruppi vengono sostituite."):
            return
        for g, p in cambiati:
            s.d["doppioni"][g.chiave] = {"tieni": [p]}
        s.salva()
        self._riempi_gruppi()
        self._cambiato()
        self.win.notifica(f"{len(cambiati)} gruppi aggiornati")

    def _cambiato(self):
        """Scelta fatta da questa pagina: la pagina è già aggiornata, non serve ricostruirla."""
        self.win.cambiato(ricarica_pagina=False)
        self._gen = self.win.gen

    # ---- gruppi
    def _crea_gruppi(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.regola = QComboBox()
        for k, testo in core.REGOLE_COPIA.items():
            self.regola.addItem(testo, k)
        self.regola.setToolTip("Quale copia tenere quando non scegli tu (le cartelle preferite dell'IA vengono "
                               "sempre prima)")
        self.regola.currentIndexChanged.connect(self._cambia_regola)
        self.pulito = QCheckBox("prima il nome pulito")
        self.pulito.setToolTip("Tra copie identiche scarta quelle con «(1)», «Copia di», «- Copy», «_copia» "
                               "nel nome del file o delle cartelle")
        self.pulito.toggled.connect(self._cambia_pulito)
        self.b_ignorati = bottone("Non doppioni…", None, self._vedi_non_doppioni,
                                  "Gruppi che hai segnato come «non sono doppioni»: puoi farli tornare")
        v.addLayout(riga(etichetta("Tieni in automatico"), self.regola, self.pulito, None,
                         bottone("Esclusioni…", None, self._esclusioni,
                                 "Cartelle e file da non considerare mai (node_modules, .git, *.tmp, …)"),
                         self.b_ignorati, stretch_fine=False))
        self.f_gr = QLineEdit()
        self.f_gr.setPlaceholderText("filtra per nome o cartella…")
        self.info_gr = etichetta("", "nota")
        v.addLayout(riga(self.f_gr, self.info_gr, None, stretch_fine=False))
        sp = QSplitter(Qt.Orientation.Vertical)
        self.m_gr = Modello(["File", "Copie", "Dimensione", "Spreco", "Scelta"])
        self.t_gr = Tabella(self.m_gr, ordina=(3, True), nome_v="gruppi", multipla=True)
        menu_contestuale(self.t_gr, lambda: [("Non sono doppioni: non proporli più (tutte le sessioni)",
                                              self._segna_non_doppioni)] if self.t_gr.dati_selezionati() else [])
        self.t_gr.selectionModel().selectionChanged.connect(self._mostra_gruppo)
        self.f_gr.textChanged.connect(self.t_gr.filtra)
        sp.addWidget(self.t_gr)
        basso = QWidget()
        vb = QVBoxLayout(basso)
        vb.setContentsMargins(0, 6, 0, 0)
        vb.addWidget(etichetta("Spunta le copie da TENERE; le altre vanno nel cestino quando esegui il piano. Togliendo tutte le spunte "
                               "(o NESSUNA COPIA) si eliminano tutte, dopo conferma. Selezione multipla e tasto destro "
                               "per eliminarle subito.",
                               "nota"))
        self.m_cp = Modello(["Tieni", "Percorso attuale", "Modificato", "Differenza", "Finirà in"], spuntabili=[0])
        self.m_cp.spunta.connect(self._spunta_copia)
        self.t_cp = Tabella(self.m_cp, nome_v="copie2", multipla=True)
        self.t_cp.setSortingEnabled(False)
        vb.addWidget(self.t_cp, 1)
        vb.addLayout(riga(bottone("Tieni solo la selezionata", None, self._solo_sel),
                          bottone("Tieni tutte", None, self._tutte),
                          bottone("Automatico", None, self._auto, "Torna alla scelta automatica"),
                          bottone("Nessuna copia", "magenta", self._nessuna,
                                  "Elimina tutte le copie quando esegui il piano (chiede conferma)"),
                          bottone("Non sono doppioni", None, self._segna_non_doppioni,
                                  "Non proporre più i gruppi selezionati, in nessuna sessione (es. un backup voluto)"),
                          None,
                          bottone_apri(self.win, self.t_cp, self.t_cp.dati_selezionati),
                          bottone("🗑 Elimina ora", "pericolo",
                                  lambda: self.win.elimina_subito(self.t_cp.dati_selezionati()),
                                  "Elimina subito le copie selezionate (vanno nel cestino del cloud o del PC)"),
                          stretch_fine=False))
        menu_contestuale(self.t_cp, lambda: self.win.voci_file(self.t_cp.dati_selezionati()))
        sp.addWidget(basso)
        sp.setSizes([400, 260])
        v.addWidget(sp, 1)
        self.tabs.addTab(w, "GRUPPI")

    def _riempi_gruppi(self):
        a, s = self.win.analisi, self.sess
        righe, dati, colori = [], [], []
        rango = core.criterio_copia(s)
        spreco = 0
        for g in a.gruppi:
            if not self._gruppo_visibile(g):
                continue
            tieni, manuale = core.tenuti_gruppo(g, s, rango)
            spreco += g.s * (len(g.files) - 1)
            testo, col = stato_gruppo(tieni, manuale)
            righe.append([nome(g.files[0].p), len(g.files), Dimensione(g.s),
                          Dimensione(g.s * (len(g.files) - len(tieni))), testo])
            dati.append(g)
            colori.append({4: col, 3: MAG})
        self.m_gr.imposta(righe, dati, colori)
        fuori = [x for x in (f"{a.esclusi} file esclusi" if a.esclusi else "",
                             f"{a.ignorati} non doppioni" if a.ignorati else "",
                             f"{a.collegati} collegamenti fisici" if a.collegati else "") if x]
        self.info_gr.setText(f"{len(dati)} gruppi · {human(spreco)} recuperabili" +
                             (f" (su {len(a.gruppi)} in tutto)" if self.cartelle else "") +
                             (f" · fuori: {', '.join(fuori)}" if fuori else ""))
        self.b_ignorati.setText(f"Non doppioni ({len(core.non_doppioni())})…")
        if self.cartelle:
            self.info_filtro.setText(f"{len(dati)} gruppi in questo percorso · {human(spreco)} recuperabili")
        self.m_cp.imposta([])

    def _mostra_gruppo(self, *_):
        g = self.t_gr.dato_selezionato()
        if not g:
            return self.m_cp.imposta([])
        tieni, _ = core.tenuti_gruppo(g, self.sess)
        idx = core._indice_regole(self.sess.d["regole"])
        # Differenze rispetto alla copia tenuta (la prima): data e nome, in arancione
        rif = next((f for f in g.files if f.p in tieni), g.files[0])
        righe, check, colori, tips = [], [], [], []
        for f in g.files:
            k = f.p in tieni
            if f is rif:
                diff, col_d = "riferimento", CYA
            else:
                parti = [x for x in (differenza_data(f.t, rif.t),
                                     "nome diverso" if nome(f.p) != nome(rif.p) else "") if x]
                diff, col_d = (", ".join(parti), ORG) if parti else ("uguale", DIM)
            righe.append([None, f.p, data_breve(f.t), diff, core.destinazione(f.p, idx) if k else "✖ cestino"])
            check.append({0: k})
            col = {-1: TXT if k else DIM, 3: col_d, 4: GRN if k else RED}
            if f is not rif and differenza_data(f.t, rif.t):
                col[2] = ORG
            colori.append(col)
            tips.append(f"Confronto con «{rif.p}»" if f is not rif else "La copia con cui si confrontano le altre")
        self.m_cp.imposta(righe, [f.p for f in g.files], colori, check, tips)

    def _scegli(self, g, tieni):
        s = self.sess
        if tieni is None:
            s.d["doppioni"].pop(g.chiave, None)
        elif tieni == []:
            s.d["doppioni"][g.chiave] = {"tieni": [], "nessuna": True}
        else:
            s.d["doppioni"][g.chiave] = {"tieni": tieni}
        s.salva()
        r = self.t_gr.riga_sorgente()
        if r is not None:
            t, man = core.tenuti_gruppo(g, s)
            self.m_gr.righe[r][3] = Dimensione(g.s * (len(g.files) - len(t)))
            self.m_gr.righe[r][4], col = stato_gruppo(t, man)
            self.m_gr.colori[r] = {4: col, 3: MAG}
            self.m_gr.dataChanged.emit(self.m_gr.index(r, 0), self.m_gr.index(r, 4))
        self._mostra_gruppo()
        self._cambiato()

    def _spunta_copia(self, riga_, col, stato):
        g = self.t_gr.dato_selezionato()
        if not g:
            return
        tieni = [p for p, c in zip(self.m_cp.dati, self.m_cp.check) if c.get(0)]
        if not tieni:
            return self._nessuna()
        self._scegli(g, tieni)

    def _nessuna(self):
        """Nessuna copia da tenere: tutte nel cestino, dopo una conferma esplicita."""
        g = self.t_gr.dato_selezionato()
        if not g:
            return
        if chiedi_conferma(self, "Eliminare TUTTE le copie?",
                           f"Non resterà NESSUNA copia di «{nome(g.files[0].p)}» ({len(g.files)} copie, "
                           f"{human(g.s * len(g.files))}).\n\nAvverrà solo quando esegui il piano; "
                           f"finiscono nel {core.cestino_di(self.sess)}, recuperabili finché non lo svuoti."):
            self._scegli(g, [])
        else:
            self._mostra_gruppo()

    def _solo_sel(self):
        g, p = self.t_gr.dato_selezionato(), self.t_cp.dato_selezionato()
        if g and p:
            self._scegli(g, [p])

    def _tutte(self):
        g = self.t_gr.dato_selezionato()
        if g:
            self._scegli(g, [f.p for f in g.files])

    def _auto(self):
        g = self.t_gr.dato_selezionato()
        if g:
            self._scegli(g, None)

    def _cambia_regola(self, *_):
        if not self.sess or getattr(self, "_carico", False):
            return
        self.sess.d["opzioni"]["regola_copia"] = self.regola.currentData()
        self._regole_cambiate()

    def _cambia_pulito(self, on):
        if not self.sess or getattr(self, "_carico", False):
            return
        self.sess.d["opzioni"]["nome_pulito"] = bool(on)
        self._regole_cambiate()

    def _regole_cambiate(self):
        """Le scelte automatiche cambiano; quelle fatte a mano restano."""
        self.sess.salva()
        self._riempi_gruppi()
        self._cambiato()
        self.win.notifica("copia da tenere in automatico: " + self.regola.currentText() +
                          (", prima il nome pulito" if self.pulito.isChecked() else ""))

    def _segna_non_doppioni(self):
        gruppi = self.t_gr.dati_selezionati()
        if not gruppi:
            return self.win.notifica("seleziona uno o più gruppi")
        n = len(gruppi)
        if not chiedi_conferma(self, "Non sono doppioni",
                               (f"«{nome(gruppi[0].files[0].p)}»" if n == 1 else f"{n} gruppi") +
                               " non verranno più proposti come doppioni, in nessuna sessione: tutte le copie "
                               "restano. Puoi farli tornare da «Non doppioni…»."):
            return
        core.segna_non_doppioni(gruppi)
        self.win.nuova_analisi(vai=None)

    def _esclusioni(self):
        d = DialogoEsclusioni(self)
        if d.exec() == QDialog.DialogCode.Accepted:
            core.salva_esclusioni(d.valori())
            self.win.nuova_analisi(vai=None)

    def _vedi_non_doppioni(self):
        d = DialogoNonDoppioni(self)
        d.exec()
        if d.cambiati:
            self.win.nuova_analisi(vai=None)

    # ---- cartelle gemelle
    def _crea_gemelle(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(etichetta("Coppie di cartelle con molti file identici (es. un backup copiato due volte). "
                              "Una scelta qui vale per tutti i file in comune tra le due.", "nota", True))
        self.f_gm = QLineEdit()
        self.f_gm.setPlaceholderText("filtra…")
        v.addWidget(self.f_gm)
        self.m_gm = Modello(["Cartella A", "Cartella B", "File in comune", "Spazio in comune", "Scelta"])
        self.t_gm = Tabella(self.m_gm, ordina=(3, True), nome_v="gemelle")
        self.f_gm.textChanged.connect(self.t_gm.filtra)
        v.addWidget(self.t_gm, 1)
        v.addLayout(riga(bottone("◀ Tieni in A", "primario", lambda: self._gemella("A")),
                         bottone("Tieni in B ▶", "primario", lambda: self._gemella("B")),
                         bottone("Tieni entrambe", None, lambda: self._gemella("AB")),
                         bottone("Automatico", None, lambda: self._gemella(None)),
                         None,
                         bottone_apri(self.win, self.t_gm, lambda: list(self.t_gm.dato_selezionato() or ()),
                                      "📂 Apri le due cartelle")))
        menu_contestuale(self.t_gm, lambda: self.win.voci_cartelle(list(self.t_gm.dato_selezionato() or ())))
        self.tabs.addTab(w, "CARTELLE GEMELLE")

    def _cartella_tr(self, p):
        return "/".join(parts(p)[:-1][:self.win.analisi.profondita]) or "(radice)"

    def _riempi_gemelle(self):
        a = self.win.analisi
        self.gruppi_di_coppia = {}
        for g in a.gruppi:
            dirs = sorted({self._cartella_tr(f.p) for f in g.files})
            for i in range(len(dirs)):
                for j in range(i + 1, len(dirs)):
                    self.gruppi_di_coppia.setdefault((dirs[i], dirs[j]), []).append(g)
        righe, dati, colori = [], [], []
        for x, y, b, n in a.coppie:
            if self.cartelle and not (self._qui(x) or self._qui(y)):
                continue
            righe.append([x, y, n, Dimensione(b), self._stato_coppia(x, y)])
            dati.append((x, y))
            colori.append({0: CYA, 1: CYA, 4: YEL})
        self.m_gm.imposta(righe, dati, colori)

    def _stato_coppia(self, x, y):
        gs = self.gruppi_di_coppia.get((x, y), [])
        scelte = {"manuale" if g.chiave in self.sess.d["doppioni"] else "auto" for g in gs}
        return "/".join(sorted(scelte))

    def _gemella(self, quale):
        sel = self.t_gm.dato_selezionato()
        if not sel:
            return
        x, y = sel
        s = self.sess
        rango = core.criterio_copia(s)
        for g in self.gruppi_di_coppia.get(sel, []):
            in_a = [f for f in g.files if self._cartella_tr(f.p) == x]
            in_b = [f for f in g.files if self._cartella_tr(f.p) == y]
            best = lambda lst: min(lst, key=rango).p  # noqa: E731
            if quale is None:
                s.d["doppioni"].pop(g.chiave, None)
            elif quale == "A":
                s.d["doppioni"][g.chiave] = {"tieni": [best(in_a)]}
            elif quale == "B":
                s.d["doppioni"][g.chiave] = {"tieni": [best(in_b)]}
            else:
                s.d["doppioni"][g.chiave] = {"tieni": [best(in_a), best(in_b)]}
        s.salva()
        r = self.t_gm.riga_sorgente()
        self.m_gm.righe[r][4] = self._stato_coppia(x, y)
        self.m_gm.dataChanged.emit(self.m_gm.index(r, 4), self.m_gm.index(r, 4))
        self._riempi_gruppi()
        self._cambiato()
        self.win.notifica(f"{len(self.gruppi_di_coppia.get(sel, []))} gruppi aggiornati")

    # ---- omonimi
    def _crea_omonimi(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(etichetta("Stesso nome ma contenuto DIVERSO (es. IMG_0001.jpg di due telefoni). Di solito "
                              "vanno tenuti tutti: spunta ELIMINA solo se una versione è davvero inutile "
                              "(es. una copia vecchia di un documento).", "nota", True))
        self.f_om = QLineEdit()
        self.f_om.setPlaceholderText("filtra…")
        v.addWidget(self.f_om)
        sp = QSplitter(Qt.Orientation.Vertical)
        self.m_om = Modello(["Nome", "Versioni", "Spazio totale"])
        self.t_om = Tabella(self.m_om, ordina=(2, True), nome_v="omonimi")
        self.f_om.textChanged.connect(self.t_om.filtra)
        self.t_om.selectionModel().selectionChanged.connect(self._mostra_omonimo)
        sp.addWidget(self.t_om)
        self.m_ov = Modello(["Elimina", "Percorso", "Dimensione", "Modificato"], spuntabili=[0])
        self.m_ov.spunta.connect(self._spunta_omonimo)
        self.t_ov = Tabella(self.m_ov, nome_v="versioni", multipla=True)
        menu_contestuale(self.t_ov, lambda: self.win.voci_file(self.t_ov.dati_selezionati()))
        sp.addWidget(self.t_ov)
        v.addWidget(sp, 1)
        v.addLayout(riga(bottone_apri(self.win, self.t_ov, self.t_ov.dati_selezionati)))
        self.tabs.addTab(w, "OMONIMI")

    def _riempi_omonimi(self):
        a = self.win.analisi
        om = [(n, lst) for n, lst in a.omonimi if not self.cartelle or any(self._qui(f.p) for f in lst)]
        self.m_om.imposta([[n, len(lst), Dimensione(sum(f.s for f in lst))] for n, lst in om],
                          [lst for _, lst in om])
        self.n_om = len(om)
        self.m_ov.imposta([])

    def _mostra_omonimo(self, *_):
        lst = self.t_om.dato_selezionato() or []
        el = set(self.sess.d["omonimi_elimina"])
        self.m_ov.imposta([[None, f.p, Dimensione(f.s), data_breve(f.t)] for f in lst], [f.p for f in lst],
                          [{-1: RED if f.p in el else TXT} for f in lst], [{0: f.p in el} for f in lst])

    def _spunta_omonimo(self, r, c, stato):
        p = self.m_ov.dati[r]
        el = self.sess.d["omonimi_elimina"]
        if stato and p not in el:
            el.append(p)
        elif not stato and p in el:
            el.remove(p)
        self.sess.salva()
        self._mostra_omonimo()
        self._cambiato()

    # ---- spazzatura
    def _crea_spazzatura(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.cb_spazz = QCheckBox("Elimina i file di sistema inutili (Thumbs.db, desktop.ini, .DS_Store, ~$…, "
                                  ".tmp, download incompleti)")
        self.cb_spazz.toggled.connect(self._attiva_spazz)
        v.addWidget(self.cb_spazz)
        v.addWidget(etichetta("Togli la spunta ai file da conservare.", "nota"))
        self.m_sz = Modello(["Elimina", "Percorso", "Dimensione"], spuntabili=[0])
        self.m_sz.spunta.connect(self._spunta_spazz)
        self.t_sz = Tabella(self.m_sz, ordina=(1, False), nome_v="spazzatura", multipla=True)
        menu_contestuale(self.t_sz, lambda: self.win.voci_file(self.t_sz.dati_selezionati()))
        v.addWidget(self.t_sz, 1)
        v.addLayout(riga(bottone_apri(self.win, self.t_sz, self.t_sz.dati_selezionati)))
        self.tabs.addTab(w, "SPAZZATURA")

    def _riempi_spazzatura(self):
        a, sz = self.win.analisi, self.sess.d["spazzatura"]
        self.cb_spazz.blockSignals(True)
        self.cb_spazz.setChecked(sz["attiva"])
        self.cb_spazz.blockSignals(False)
        esc = set(sz["esclusi"])
        lst = [f for f in a.spazzatura if not self.cartelle or self._qui(f.p)]
        self.m_sz.imposta([[None, f.p, Dimensione(f.s)] for f in lst], [f.p for f in lst],
                          check=[{0: f.p not in esc} for f in lst])
        self.t_sz.setEnabled(sz["attiva"])

    def _attiva_spazz(self, on):
        self.sess.d["spazzatura"]["attiva"] = on
        self.sess.salva()
        self.t_sz.setEnabled(on)
        self._cambiato()

    def _spunta_spazz(self, r, c, stato):
        p = self.m_sz.dati[r]
        esc = self.sess.d["spazzatura"]["esclusi"]
        if not stato and p not in esc:
            esc.append(p)
        elif stato and p in esc:
            esc.remove(p)
        self.sess.salva()
        self._cambiato()

    # ---- cerca file
    def _crea_cerca(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(etichetta("Cerca qualunque file dell'inventario (nome o percorso). Puoi eliminarlo subito "
                              "(nel cestino) o riscansionare la sua cartella. Tasto destro per le azioni.", "nota", True))
        self.f_ce = QLineEdit()
        self.f_ce.setPlaceholderText("parole da cercare (tutte), es.  nexus dcim 2014  — Invio per cercare")
        self.f_ce.returnPressed.connect(self._cerca)
        self.info_ce = etichetta("", "nota")
        v.addLayout(riga(self.f_ce, bottone("Cerca", "primario", self._cerca), self.info_ce, stretch_fine=False))
        self.m_ce = Modello(["Percorso", "Dimensione", "Modificato", "Copie"])
        self.t_ce = Tabella(self.m_ce, ordina=(0, False), nome_v="cerca", multipla=True)
        menu_contestuale(self.t_ce, lambda: self.win.voci_file(self.t_ce.dati_selezionati()))
        v.addWidget(self.t_ce, 1)
        v.addLayout(riga(bottone_apri(self.win, self.t_ce, self.t_ce.dati_selezionati),
                         bottone("🗑 Elimina ora", "pericolo",
                                 lambda: self.win.elimina_subito(self.t_ce.dati_selezionati())),
                         bottone("↻ Riscansiona la cartella", None,
                                 lambda: self.win.riscansiona(sorted({padre(p) for p in self.t_ce.dati_selezionati()
                                                                      if padre(p)})))))
        self.tabs.addTab(w, "CERCA FILE")

    def _cerca(self):
        a = self.win.analisi
        if not a:
            return
        parole = self.f_ce.text().lower().split()
        if not parole:
            return self.m_ce.imposta([])
        gruppi = {g.chiave: len(g.files) for g in a.gruppi}
        trovati = [f for f in self.sess.files() if all(x in f.p.lower() for x in parole)
                   and (not self.cartelle or self._qui(f.p))]
        mostrati = trovati[:5000]
        self.m_ce.imposta([[f.p, Dimensione(f.s), data_breve(f.t),
                            gruppi.get(a.gruppo_di.get(f.p), "") or ""] for f in mostrati],
                          [f.p for f in mostrati],
                          [{3: MAG} for _ in mostrati])
        self.info_ce.setText(f"{len(trovati)} trovati" + (" (mostrati i primi 5000)" if len(trovati) > 5000 else ""))

    def aggiorna(self):
        if not self.sess or not self.win.analisi:
            for m in (self.m_gr, self.m_cp, self.m_gm, self.m_om, self.m_ov, self.m_sz, self.m_ce):
                m.imposta([])
            return
        self._carico = True
        o = self.sess.d.get("opzioni") or {}
        self.regola.setCurrentIndex(max(0, self.regola.findData(o.get("regola_copia", "predefinita"))))
        self.pulito.setChecked(bool(o.get("nome_pulito", False)))
        self._carico = False
        self._riempi_gruppi()
        self._riempi_gemelle()
        self._riempi_omonimi()
        self._riempi_spazzatura()
        if self.f_ce.text().strip():
            self._cerca()
        self.tabs.setTabText(0, f"GRUPPI  {self.m_gr.rowCount()}")
        self.tabs.setTabText(1, f"CARTELLE GEMELLE  {self.m_gm.rowCount()}")
        self.tabs.setTabText(2, f"OMONIMI  {self.n_om}")
        self.tabs.setTabText(3, f"SPAZZATURA  {self.m_sz.rowCount()}")
        self._gen = self.win.gen


class PaginaStruttura(Pagina):
    titolo = "STRUTTURA"

    def __init__(self, win):
        super().__init__(win)
        sp = QSplitter()
        sx = QWidget()
        vs = QVBoxLayout(sx)
        vs.setContentsMargins(0, 0, 8, 0)
        vs.addWidget(sezione("Cartelle attuali → destinazione"))
        self.filtro = QComboBox()
        self.filtro.addItems(["Tutte", "Con regola", "Da decidere", "Senza regola"])
        self.filtro.currentIndexChanged.connect(self._riempi)
        self.cerca = QLineEdit()
        self.cerca.setPlaceholderText("cerca…")
        self.cerca.textChanged.connect(self._riempi)
        vs.addLayout(riga(self.filtro, self.cerca, stretch_fine=False))
        self.albero = QTreeWidget()
        self.albero.setHeaderLabels(["Cartella", "Spazio", "Doppioni", "Indizio", "→ Destinazione"])
        self.albero.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.albero.setAlternatingRowColors(True)
        regolabili(self.albero, "struttura-2", [320, 90, 90, 150, 300])
        self.albero.headerItem().setToolTip(2, "Spazio occupato da file che hanno una copia identica altrove")
        menu_contestuale(self.albero, lambda: [("Scegli destinazione…", self.scegli),
                                               ("Resta dov'è", self.rimuovi), None]
                         + self.win.voci_cartelle(self._selezionate()))
        self.albero.itemDoubleClicked.connect(lambda *_: self.scegli())
        vs.addWidget(self.albero, 1)
        vs.addWidget(etichetta(f"<span style='color:{CYA}'>■</span> proposta IA &nbsp; "
                               f"<span style='color:{YEL}'>■</span> scelta tua &nbsp; "
                               f"<span style='color:{MAG}'>■</span> da decidere (resta dov'è) · "
                               "doppio clic per scegliere · selezione multipla con Ctrl/Shift", "nota", True))
        vs.addLayout(riga(bottone("Scegli destinazione…", "primario", self.scegli),
                          bottone("Resta dov'è", None, self.rimuovi),
                          bottone("Usa suggerimento", None, self.suggerimento,
                                  "Applica la sezione indicata dall'indizio (es. Vecchi PC/<nome>)"),
                          bottone_apri(self.win, self.albero, self._selezionate),
                          bottone("⧉ Doppioni qui", "magenta",
                                  lambda: self._selezionate() and self.win.mostra_doppioni(self._selezionate()),
                                  "Apre DOPPIONI mostrando solo i file delle cartelle selezionate")))
        sp.addWidget(sx)
        dx = QWidget()
        vd = QVBoxLayout(dx)
        vd.setContentsMargins(8, 0, 0, 0)
        vd.addWidget(sezione("Nuova struttura (anteprima)"))
        self.anteprima = QTreeWidget()
        self.anteprima.setHeaderLabels(["Cartella", "File", "Spazio"])
        regolabili(self.anteprima, "anteprima", [260, 70, 90])
        vd.addWidget(self.anteprima, 1)
        self.err = etichetta("", "errore", True)
        vd.addWidget(self.err)
        sp.addWidget(dx)
        sp.setSizes([760, 420])
        self.v.addWidget(sp, 1)

    def aggiorna(self):
        self._riempi()
        self._anteprima()

    def _riempi(self):
        self.albero.clear()
        a = self.win.analisi
        if not a:
            return
        s = self.sess
        regole = {r["da"]: r for r in s.d["regole"]}
        incerte = {x["cartella"]: x.get("domanda", "") for x in s.d["da_decidere"]}
        f = self.filtro.currentIndex()
        q = self.cerca.text().lower()
        nodi = {}
        for p in sorted(a.stat_cartelle, key=str.lower):
            st = a.stat_cartelle[p]
            r = regole.get(p)
            stato = "regola" if r else "incerta" if p in incerte else "nessuna"
            mostra = (f == 0 or (f == 1 and r) or (f == 2 and p in incerte) or (f == 3 and not r and p not in incerte))
            if q and q not in p.lower() and q not in (r or {}).get("a", "").lower():
                mostra = False
            if not mostra and f != 0 and not q:
                continue
            if not mostra:
                continue
            ind = f"{st['indizio'][0]}: {st['indizio'][1]}" if st["indizio"][0] else ""
            it = QTreeWidgetItem([nome(p) if f == 0 and not q else p, human(st["s"]),
                                  human(st["dup"]) if st.get("dup") else "", ind, r["a"] if r else ""])
            it.setData(0, Qt.ItemDataRole.UserRole, p)
            for col_ in (1, 2):
                it.setTextAlignment(col_, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if st.get("dup"):
                it.setForeground(2, QBrush(QColor(MAG)))
            if r:
                col = YEL if r.get("origine") == "manuale" else CYA
                it.setForeground(4, QBrush(QColor(col)))
                it.setForeground(0, QBrush(QColor(col)))
                it.setToolTip(4, r.get("motivo", ""))
            elif stato == "incerta":
                it.setForeground(0, QBrush(QColor(MAG)))
                it.setText(4, "? " + incerte[p])
                it.setForeground(4, QBrush(QColor(MAG)))
                it.setToolTip(0, incerte[p])
            if ind:
                it.setForeground(3, QBrush(QColor(DIM if "?" in ind else ORG)))
            genitore = nodi.get(padre(p)) if f == 0 and not q else None
            (genitore or self.albero.invisibleRootItem()).addChild(it)
            nodi[p] = it
        if f == 0 and not q:
            self.albero.expandToDepth(0)

    def _anteprima(self):
        self.anteprima.clear()
        pl = self.win.piano()
        if pl is None:
            self.err.setText("")
            return
        alb = core.albero_finale(pl, self.sess.files())
        nodi = {}
        for p in sorted(alb, key=str.lower):
            n, b = alb[p]
            it = QTreeWidgetItem([nome(p), str(n), human(b)])
            for c in (1, 2):
                it.setTextAlignment(c, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if len(parts(p)) == 1:
                it.setForeground(0, QBrush(QColor(YEL)))
            (nodi.get(padre(p)) or self.anteprima.invisibleRootItem()).addChild(it)
            nodi[p] = it
        msg = list(pl.errori)
        if pl.conflitti:
            msg.append(f"{len(pl.conflitti)} conflitti di nome: risolvili in CONFLITTI")
        self.err.setText("\n".join("✖ " + m for m in msg[:8]))

    def _selezionate(self):
        return [it.data(0, Qt.ItemDataRole.UserRole) for it in self.albero.selectedItems()]

    def _struttura_nota(self):
        pl = self.win.piano()
        st = set(core.albero_finale(pl, self.sess.files(), livelli=4)) if pl else set()
        st |= {"Vecchi telefoni", "Vecchi PC", "Tablet"}
        for r in self.sess.d["regole"]:
            ps = parts(r["a"])
            for i in range(1, len(ps) + 1):
                st.add("/".join(ps[:i]))
        return st

    def _suggerimenti(self, p):
        tipo, trovato = indizio_di(self.win.analisi, p)
        sugg = []
        sez = core.SEZIONE_INDIZIO.get(tipo)
        if sez:
            sugg.append(f"{sez}/{nome(p)}")
            if trovato and trovato.lower() not in nome(p).lower()[:len(trovato)]:
                sugg.append(f"{sez}/{trovato.title()}")
        for r in self.sess.d["regole"]:
            if r["da"] == p:
                sugg.insert(0, r["a"])
        return list(dict.fromkeys(sugg))

    def scegli(self):
        sel = self._selezionate()
        if not sel:
            return
        r = self.sess.regola_di(sel[0])
        d = DialogoDestinazione(self, sel, r["a"] if r and len(sel) == 1 else "",
                                self._suggerimenti(sel[0]) if len(sel) == 1 else [], self._struttura_nota())
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        dest = d.destinazioni()
        if not dest:
            return
        for da, a in dest.items():
            self.sess.imposta_regola(da, a)
        self.win.cambiato()

    def rimuovi(self):
        for p in self._selezionate():
            self.sess.imposta_regola(p, "")
        self.win.cambiato()

    def suggerimento(self):
        n = 0
        for p in self._selezionate():
            s = self._suggerimenti(p)
            if s:
                self.sess.imposta_regola(p, s[0], "suggerimento dall'indizio")
                n += 1
        self.win.notifica(f"{n} destinazioni applicate")
        self.win.cambiato()


def stato_gruppo(tieni, manuale):
    if manuale and not tieni:
        return "TUTTE ELIMINATE", RED
    t = ("manuale" if manuale else "auto") + (f" · tiene {len(tieni)}" if len(tieni) > 1 else "")
    return t, YEL if manuale else DIM


def indizio_di(analisi, p):
    st = analisi.stat_cartelle.get(p) if analisi else None
    return st["indizio"] if st else core.indizio(nome(p))


class PaginaConflitti(Pagina):
    titolo = "CONFLITTI"

    def __init__(self, win):
        super().__init__(win)
        self.v.addWidget(etichetta(
            "File DIVERSI che dopo gli spostamenti finirebbero nello stesso posto con lo stesso nome. "
            "Senza una scelta, l'esecuzione è bloccata (rclone sovrascriverebbe un file).", "nota", True))
        sp = QSplitter(Qt.Orientation.Vertical)
        self.m = Modello(["Percorso finale", "Versioni", "Scelta"])
        self.t = Tabella(self.m, ordina=(0, False), nome_v="conflitti")
        self.v.addLayout(riga(bottone("Rinomina tutti", "primario", self.rinomina_tutti,
                                      "Aggiunge (2), (3)… e tiene tutte le versioni"), None,
                              bottone_apri(self.win, self.t, lambda: list((self.t.dato_selezionato() or (None, []))[1]),
                                           "📂 Apri le versioni"), stretch_fine=False))
        menu_contestuale(self.t, lambda: self.win.voci_file(list((self.t.dato_selezionato() or (None, []))[1])))
        self.t.selectionModel().selectionChanged.connect(self._mostra)
        sp.addWidget(self.t)
        basso = QWidget()
        self.vb = QVBoxLayout(basso)
        self.vb.setContentsMargins(0, 8, 0, 0)
        self.opzioni = QWidget()
        self.vb.addWidget(self.opzioni)
        self.vb.addStretch(1)
        sp.addWidget(basso)
        sp.setSizes([360, 260])
        self.v.addWidget(sp, 1)

    def aggiorna(self):
        pl = self.win.piano()
        if not pl:
            return self.m.imposta([])
        sc = self.sess.d["conflitti"]
        righe, dati, colori = [], [], []
        for fin, orig in sorted(pl.conflitti_tutti.items()):
            v = sc.get(fin, "")
            testo = "rinomina" if v == "rinomina" else f"tieni {v[6:]}" if v.startswith("tieni:") else "DA SCEGLIERE"
            righe.append([fin, len(orig), testo])
            dati.append((fin, orig))
            colori.append({2: RED if testo == "DA SCEGLIERE" else GRN})
        self.m.imposta(righe, dati, colori)
        self._mostra()

    def _mostra(self, *_):
        self.vb.removeWidget(self.opzioni)
        self.opzioni.deleteLater()
        self.opzioni = QWidget()
        self.vb.insertWidget(0, self.opzioni)
        sel = self.t.dato_selezionato()
        if not sel:
            return
        fin, orig = sel
        v = QVBoxLayout(self.opzioni)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(sezione(fin))
        dim = {f.p: f for f in self.sess.files()}
        attuale = self.sess.d["conflitti"].get(fin, "")
        gr = QButtonGroup(self.opzioni)
        r = QRadioButton("Tieni tutte le versioni, rinominando le altre con (2), (3)…")
        r.setChecked(attuale == "rinomina")
        r.toggled.connect(lambda on: on and self._scegli(fin, "rinomina"))
        gr.addButton(r)
        v.addWidget(r)
        for p in orig:
            f = dim.get(p)
            r = QRadioButton(f"Tieni solo  {p}   ({human(f.s) if f else '?'}, {data_breve(f.t) if f else ''})")
            r.setChecked(attuale == f"tieni:{p}")
            r.toggled.connect(lambda on, p=p: on and self._scegli(fin, f"tieni:{p}"))
            gr.addButton(r)
            v.addWidget(r)

    def _scegli(self, fin, val):
        self.sess.d["conflitti"][fin] = val
        self.sess.salva()
        r = self.t.riga_sorgente()
        if r is not None:
            self.m.righe[r][2] = "rinomina" if val == "rinomina" else f"tieni {val[6:]}"
            self.m.colori[r] = {2: GRN}
            self.m.dataChanged.emit(self.m.index(r, 2), self.m.index(r, 2))
        self.win.cambiato(ricarica_pagina=False)

    def rinomina_tutti(self):
        pl = self.win.piano()
        if not pl:
            return
        for fin in pl.conflitti:
            self.sess.d["conflitti"][fin] = "rinomina"
        self.sess.salva()
        self.win.cambiato()


class PaginaEsegui(Pagina):
    titolo = "ESEGUI"

    def __init__(self, win):
        super().__init__(win)
        self.banner = pannello(QHBoxLayout(), "banner")
        self.banner_txt = etichetta("", wrap=True)
        self.banner.layout().addWidget(self.banner_txt, 1)
        self.banner.layout().addWidget(bottone("▶ Riprendi", "primario", lambda: self.avvia(False)))
        self.banner.layout().addWidget(bottone("Abbandona", "pericolo", self.abbandona))
        self.v.addWidget(self.banner)
        h = QHBoxLayout()
        self.c_del, self.c_mv, self.c_rn, self.c_cf = (Card("Da eliminare", MAG), Card("Spostamenti", CYA),
                                                       Card("Rinomine", YEL), Card("Conflitti", GRN))
        for c in (self.c_del, self.c_mv, self.c_rn, self.c_cf):
            h.addWidget(c)
        self.v.addLayout(h)
        self.cb_del = QCheckBox("Elimina (doppioni, spazzatura, versioni scelte)")
        self.cb_mv = QCheckBox("Sposta e rinomina le cartelle")
        self.cb_vuote = QCheckBox("Alla fine rimuovi le cartelle rimaste vuote")
        self.cb_del.setChecked(True)
        self.cb_mv.setChecked(True)
        for cb in (self.cb_del, self.cb_mv, self.cb_vuote):
            cb.toggled.connect(self._opzioni_cambiate)
        self.esito_visibile = False
        self.v.addLayout(riga(self.cb_del, 16, self.cb_mv, 16, self.cb_vuote))
        self.b_prova = bottone("▶ Prova (dry-run)", "primario", lambda: self.avvia(True),
                               "rclone simula tutto: nulla viene modificato")
        self.b_vero = bottone("⚠ Esegui davvero", "pericolo", lambda: self.avvia(False))
        self.b_stop = bottone("■ Ferma", None, self.ferma)
        self.b_stop.setEnabled(False)
        self.b_annulla = bottone("↶ Annulla spostamenti", "magenta", self.annulla_spostamenti,
                                 "Rimette ogni file spostato o rinominato dov'era (le eliminazioni restano nel cestino)")
        self.b_annulla.hide()
        self.v.addLayout(riga(self.b_prova, self.b_vero, self.b_stop, self.b_annulla, None,
                              bottone("Report…", None, self.report, "Scrive i CSV del piano e apre la cartella"),
                              bottone("Cartella sessione", None,
                                      lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.sess.dir)))),
                              stretch_fine=False))
        self.barra = QProgressBar()
        self.v.addWidget(self.barra)
        sp = QSplitter()
        self.lista = QListWidget()
        sp.addWidget(self.lista)
        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(5000)
        self.console.setStyleSheet(f"color:{GRN}; background:#05070a;")
        sp.addWidget(self.console)
        sp.setSizes([420, 700])
        self.v.addWidget(sp, 1)
        self.proc = None
        self.coda = []
        self._ferma_dopo = False

    def aggiorna(self):
        s = self.sess
        pl = self.win.piano()
        ex = s.d.get("esecuzione") if s else None
        interrotta = bool(ex and not ex.get("finita"))
        self.banner.setVisible(interrotta and self.proc is None)
        for cb, k in ((self.cb_del, "doppioni"), (self.cb_mv, "spostamenti"), (self.cb_vuote, "vuote")):
            cb.blockSignals(True)
            if interrotta:
                cb.setChecked(bool(ex.get("opzioni", {}).get(k)))
            cb.setEnabled(not interrotta and self.proc is None)
            cb.blockSignals(False)
        if interrotta:
            self.banner_txt.setText(f"<b style='color:{MAG}'>ESECUZIONE INTERROTTA</b> il "
                                    f"{data_breve(ex['iniziata'])}: {len(ex['fatti'])}/{len(ex['ops'])} operazioni "
                                    "fatte. Riprendi da dove eri rimasto (quelle fatte vengono saltate).")
        if not pl:
            for c in (self.c_del, self.c_mv, self.c_rn, self.c_cf):
                c.imposta("—")
            self.b_prova.setEnabled(False)
            self.b_vero.setEnabled(False)
            return
        self.c_del.imposta(len(pl.elimina), human(pl.byte_liberati))
        self.c_mv.imposta(len(pl.spostamenti), f"{pl.file_spostati} file")
        self.c_rn.imposta(len(pl.rinomina), "per conflitti")
        self.c_cf.imposta(len(pl.conflitti) + len(pl.errori), "da risolvere" if not pl.eseguibile else "nessuno",
                          RED if not pl.eseguibile else GRN)
        finita = bool(ex and ex.get("finita"))
        libero = self.proc is None
        self.b_annulla.setVisible(bool(s.locale and (s.dir / "annulla.json").exists() and ex
                                       and (ex.get("fatti") or ex.get("avviata"))))
        self.b_annulla.setEnabled(libero)
        self.b_prova.setEnabled(libero and pl.eseguibile)
        self.b_vero.setEnabled(libero and pl.eseguibile and not finita and not interrotta)
        self.b_vero.setToolTip("Sessione già eseguita: rifai la scansione" if finita else "")
        if libero and not self.esito_visibile:
            try:
                ops = ex["ops"] if interrotta else core.operazioni(s, self._piano_scelto(), self._opz())
            except Errore:
                ops = []            # il motivo si legge premendo Prova o Esegui
            fatti = set(ex["fatti"]) if interrotta else set()
            self._lista(ops, fatti)

    def _opzioni_cambiate(self, *_):
        self.esito_visibile = False
        self.aggiorna()

    def _piano_scelto(self):
        """Il piano per le caselle spuntate (senza eliminazioni restano più file: possono nascere conflitti)."""
        opz = self._opz()
        return self.win.piano() if opz["doppioni"] and self.win.piano().eseguibile \
            else core.piano_eseguibile(self.sess, opz)

    def _opz(self):
        return {"doppioni": self.cb_del.isChecked(), "spostamenti": self.cb_mv.isChecked(),
                "vuote": self.cb_vuote.isChecked()}

    def _lista(self, ops, fatti, corrente=None, fallita=None):
        self.lista.clear()
        for op in ops:
            if op["id"] == fallita:
                seg, col = "✖", RED
            elif op["id"] in fatti:
                seg, col = "✔", GRN
            elif op["id"] == corrente:
                seg, col = "◉", YEL
            else:
                seg, col = "○", DIM
            it = QListWidgetItem(f"{seg}  {op['desc']}")
            it.setForeground(QBrush(QColor(col)))
            it.setToolTip(("Tidy My Cloud: " + op["azione"] if op.get("programma") == "locale" else "rclone")
                          + " " + " ".join(op["args"]))
            self.lista.addItem(it)
        self.barra.setMaximum(max(1, len(ops)))
        self.barra.setValue(len([o for o in ops if o["id"] in fatti]))

    def avvia(self, prova):
        s = self.sess
        if self.win.occupata():
            return
        if not s.locale and not sistema.trova_rclone():
            return messaggio(self, "rclone non trovato: serve per i cloud.", True)
        try:
            if prova:
                self.ops = core.operazioni(s, self._piano_scelto(), self._opz())
                self.fatti = set()
            else:
                ex = s.d.get("esecuzione")
                ripresa = bool(ex and not ex.get("finita"))
                if not ripresa:
                    eta = s.eta_inventario_giorni() or 0
                    extra = (f"\n\n⚠ L'inventario ha {eta} giorni: se nel frattempo hai cambiato file, "
                             "rifai prima la scansione.") if eta >= 3 else ""
                    pl, opz = self._piano_scelto(), self._opz()
                    if not any(opz.values()):
                        return messaggio(self, "Spunta almeno una delle operazioni da eseguire.", True)
                    fai = [t for t, si in (
                        (f"eliminati {len(pl.elimina)} file ({human(pl.byte_liberati)})", opz["doppioni"]),
                        (f"spostate {len(pl.spostamenti)} cartelle", opz["spostamenti"]),
                        ("tolte le cartelle vuote", opz["vuote"])) if si]
                    tutte = [x for x in pl.elimina if "TUTTE" in x[1]]
                    if tutte:
                        extra += (f"\n\n⚠ {len(tutte)} file sono doppioni di cui hai scelto di NON tenere nessuna "
                                  "copia: non ne resterà nessuna.")
                    if not chiedi_conferma(
                            self, "Esecuzione reale",
                            f"Verranno {', '.join(fai)} su {s.remote}.\n\nI file eliminati vanno "
                            f"nel {core.cestino_di(s)}: si recuperano da lì finché non lo svuoti. Gli spostamenti si annullano "
                            f"con {core.nome_script_annulla(s)}.{extra}", "SI"):
                        return
                ex = core.inizia_esecuzione(s, self._opz())
                self.ops, self.fatti = ex["ops"], set(ex["fatti"])
        except Errore as e:
            return messaggio(self, str(e), True)
        self.prova = prova
        self._ferma_dopo = False        # un «Ferma» di una volta precedente non vale per questa
        self.esito_visibile = False
        self.coda = [o for o in self.ops if o["id"] not in self.fatti]
        self.console.clear()
        self._log(("PROVA (dry-run): nulla verrà modificato" if prova else "ESECUZIONE REALE") +
                  f" · {len(self.coda)} operazioni", YEL)
        self.b_stop.setEnabled(True)
        self.b_prova.setEnabled(False)
        self.b_vero.setEnabled(False)
        self.banner.hide()
        self.win.occupato(True)
        self._prossima()

    def annulla_spostamenti(self):
        s = self.sess
        if not chiedi_conferma(self, "Annullare gli spostamenti?",
                               "Ogni file spostato o rinominato torna dov'era. I file eliminati restano nel "
                               f"{core.cestino_di(s)} (si recuperano da lì). Poi conviene rifare la scansione."):
            return
        righe = []

        def fatto(esito):
            rimessi, problemi = esito
            self.console.clear()
            self._log("\n".join(righe[-300:]))
            self._log(f"↶ {rimessi} file rimessi a posto" + (f", {problemi} problemi" if problemi else "")
                      + ". Rifai la scansione prima di un nuovo piano.", ORG if problemi else GRN)
            self.esito_visibile = True
            self.aggiorna()
        self.win.lavora(lambda: core.annulla_spostamenti(s, righe.append), fatto)

    def _log(self, t, col=None):
        if col:
            testo = html.escape(str(t)).replace("\n", "<br>")
            self.console.appendHtml(f"<span style='color:{col}'>{testo}</span>")
        else:
            self.console.appendPlainText(t)

    def _prossima(self):
        if not self.coda:
            return self._fine(True)
        op = self.coda[0]
        self._lista(self.ops, self.fatti, corrente=op["id"])
        self._log(f"\n▶ {op['desc']}", CYA)
        if op.get("programma") == "locale":
            # cartella del PC: lo fa Tidy My Cloud stesso (rinomine sullo stesso disco, cestino del sistema)
            self.proc = "locale"
            righe = []
            s, prova = self.sess, self.prova

            def lavoro():
                problemi = core.esegui_locale(s, op, prova, righe.append)
                if not prova:
                    with open(s.dir / "esecuzione.log", "a", encoding="utf-8") as f:
                        f.write(f"# {core.adesso()} {op['desc']}\n" + "".join(r + "\n" for r in righe))
                return problemi

            def fatto(problemi):
                self._log("\n".join(righe[-300:]))
                self._finita_op(op, 1 if problemi else 0, QProcess.ExitStatus.NormalExit)

            def fallito(e):
                self._log(f"✖ {e}", RED)
                self._finita_op(op, 1, QProcess.ExitStatus.NormalExit)
            self.win.lavora(lavoro, fatto, fallito)
            return
        if op["id"] == "elimina" and not self.prova:
            self.proc = "locale"                 # come sopra: «Ferma» vale dopo questo passo
            self._log("controllo che le copie da tenere ci siano ancora…", DIM)
            s = self.sess

            def controllo():
                core.verifica_copie(s, core.leggi_elenco(op["args"][-1]))

            def controllate(_):
                self.proc = None
                if self._ferma_dopo:
                    self._ferma_dopo = False
                    self._log("■ fermato prima di eliminare: puoi riprendere", ORG)
                    return self._fine(False)
                self._avvia_rclone(op)

            def mancanti(e):
                self._log(f"✖ {e}", RED)
                self._finita_op(op, 1, QProcess.ExitStatus.NormalExit)
            self.win.lavora(controllo, controllate, mancanti)
            return
        self._avvia_rclone(op)

    def _avvia_rclone(self, op):
        cmd = core.comando_rclone(op, self.prova, None if self.prova else self.sess.dir / "esecuzione.log")
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._leggi_rclone)
        if not self.prova:
            core.segna_avviata(self.sess)
        avvia_processo(self.proc, cmd, lambda c, st, op=op: self._finita_op(op, core.esito_rclone(op, c), st))

    def _leggi_rclone(self):
        if not self.proc:
            return
        testo = bytes(self.proc.readAllStandardOutput()).decode(errors="replace")
        righe = [r for r in testo.splitlines() if r.strip() and not re.search(r"NOTICE:\s+[\d.]+ ?\w*B / ", r)]
        if righe:
            self._log("\n".join(r.replace(self.sess.remote, "…") if len(self.sess.remote) > 30 else r
                                for r in righe))

    def _finita_op(self, op, codice, st):
        self.proc = None
        if codice != 0 or st != QProcess.ExitStatus.NormalExit:
            self._lista(self.ops, self.fatti, fallita=op["id"])
            self._log(f"✖ l'operazione ha avuto problemi (codice {codice}). Puoi riprendere: le operazioni fatte "
                      "restano segnate.",
                      RED)
            return self._fine(False)
        self.fatti.add(op["id"])
        if not self.prova:
            core.segna_fatta(self.sess, op["id"])
            self.win.intestazione_salvata()
        self.coda.pop(0)
        if self._ferma_dopo:
            self._ferma_dopo = False
            self._log("■ fermato: le operazioni fatte restano segnate, puoi riprendere", ORG)
            return self._fine(False)
        self._prossima()

    def _fine(self, ok):
        self.b_stop.setEnabled(False)
        self.win.occupato(False)
        if ok and self.prova:
            self._log("\n✔ PROVA COMPLETATA: nulla è stato modificato. Controlla qui sopra cosa succederebbe.", GRN)
        elif ok:
            self._log(f"\n✔ FATTO. Log: {self.sess.dir / 'esecuzione.log'}\n"
                      f"Per annullare gli spostamenti: {core.nome_script_annulla(self.sess)}\n"
                      f"Controlla il risultato, poi svuota il {core.cestino_di(self.sess)} per liberare davvero "
                      "lo spazio.", GRN)
            self.win.leggi_quota("quota_dopo", self._quota_dopo)
        self._lista(self.ops, self.fatti)
        self.esito_visibile = True
        QTimer.singleShot(0, self.aggiorna)

    def _quota_dopo(self, q):
        if q:
            self._log(f"Quota ora: {human(q.get('used', 0))} usati di {human(q.get('total', 0))} "
                      "(il cestino conta finché non lo svuoti)", CYA)

    def ferma(self):
        if self.proc == "locale":
            # un'operazione sul PC non si interrompe a metà: ci si ferma appena finisce
            self._ferma_dopo = True
            self._log("■ mi fermo dopo l'operazione in corso…", ORG)
            return
        self.coda = []
        if self.proc:
            self.proc.kill()
            self._log("■ fermato. Le operazioni completate restano segnate: puoi riprendere.", ORG)

    def abbandona(self):
        if chiedi_conferma(self, "Abbandona esecuzione",
                           "Dimentico l'esecuzione interrotta. Se qualcosa era già stato fatto dovrai rifare "
                           "la scansione prima di un nuovo piano.", "SI"):
            core.abbandona_esecuzione(self.sess)
            self.win.cambiato()

    def report(self):
        pl = self.win.piano()
        if pl:
            d = core.scrivi_report(self.sess, pl)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))


# ====================================================================== finestra

class Finestra(QMainWindow):
    def __init__(self, nome_sessione=None, nascosta=False):
        super().__init__()
        self.setWindowTitle("Tidy My Cloud")
        self.resize(1360, 860)
        self.sess = None
        self.analisi = None
        self._piano = None
        self.gen = 0            # cresce a ogni cambiamento: le pagine in cache si ricostruiscono solo allora
        self._lavori = []
        self._occupato = 0

        STATI_COLONNE.update(self._conf().get("colonne", {}))
        sfondo = Sfondo()
        self.setCentralWidget(sfondo)
        v = QVBoxLayout(sfondo)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.testata = Intestazione()
        v.addWidget(self.testata)
        corpo = QHBoxLayout()
        corpo.setContentsMargins(0, 0, 0, 0)
        corpo.setSpacing(0)
        v.addLayout(corpo, 1)

        self.nav = QListWidget()
        self.nav.setFixedWidth(236)
        self.nav.setItemDelegate(DelegatoNav())
        self.nav.setMouseTracking(True)
        self.nav.setStyleSheet(f"QListWidget {{ background: rgba(13,16,25,0.92); border: none; "
                               f"border-right: 1px solid {BORDO}; padding-top: 10px; }}")
        lato = QWidget()
        lato.setFixedWidth(236)
        lato.setObjectName("lato")
        lato.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # solo #lato: senza selettore lo sfondo e il bordo destro passavano anche al pulsante Opzioni
        lato.setStyleSheet(f"#lato {{ background: rgba(13,16,25,0.92); border-right: 1px solid {BORDO}; }}")
        vl = QVBoxLayout(lato)
        vl.setContentsMargins(0, 0, 1, 10)      # 1 px a destra: il pulsante non copre la linea divisoria
        vl.addWidget(self.nav, 1)
        self.b_opzioni = bottone("⚙ Opzioni", None, self.opzioni, "Icona, tray, avvio con il sistema")
        bo = QHBoxLayout()
        bo.setContentsMargins(12, 0, 12, 0)
        bo.addWidget(self.b_opzioni)
        vl.addLayout(bo)
        corpo.addWidget(lato)
        self.stack = QStackedWidget()
        corpo.addWidget(self.stack, 1)
        self.pagine = [PaginaScansione(self), PaginaAnalisi(self), PaginaIA(self), PaginaDoppioni(self),
                       PaginaStruttura(self), PaginaConflitti(self), PaginaEsegui(self)]
        for i, p in enumerate(self.pagine):
            it = QListWidgetItem(p.titolo)
            it.setData(Qt.ItemDataRole.UserRole, f"{i + 1:02d}")
            self.nav.addItem(it)
            self.stack.addWidget(p)
        self.nav.currentRowChanged.connect(self._vai)

        self.barra_stato = etichetta("", "nota")
        self.barra_stato.setStyleSheet(f"padding: 4px 14px; background:{PANEL}; border-top:1px solid {BORDO};")
        v.addWidget(self.barra_stato)

        self.t_piano = QTimer(self, singleShot=True, interval=250, timeout=self._ricalcola)
        self.t_salva = QTimer(self, timeout=self.intestazione_salvata, interval=3000)
        self.t_salva.start()

        for seq, i in (("Ctrl+1", 0), ("Ctrl+2", 1), ("Ctrl+3", 2), ("Ctrl+4", 3), ("Ctrl+5", 4),
                       ("Ctrl+6", 5), ("Ctrl+7", 6)):
            a = QAction(self)
            a.setShortcut(QKeySequence(seq))
            a.triggered.connect(lambda _=False, i=i: self.nav.setCurrentRow(i))
            self.addAction(a)

        self._esci = False
        self._avvisato_tray = False
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(icona(), self)
            self.tray.setToolTip("Tidy My Cloud")
            m = QMenu(self)
            m.addAction("Mostra / nascondi", self.mostra_nascondi)
            m.addAction("Opzioni…", self.opzioni)
            m.addSeparator()
            m.addAction("Esci", self.esci)
            self.tray.setContextMenu(m)
            self.tray.activated.connect(
                lambda r: self.mostra_nascondi() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
            self.tray.show()
        esci_a = QAction(self)
        esci_a.setShortcut(QKeySequence("Ctrl+Q"))
        esci_a.triggered.connect(self.esci)
        self.addAction(esci_a)
        cornice_qt.applica(self, trascina=[self.testata], attiva=not core.impostazioni().get("barra_sistema"))
        self._carica_geometria()
        self.pannello_chiesto = False        # --impostazioni: le Opzioni, dopo l'eventuale password della sessione
        # partito con il sistema, nascosto: la sessione si apre alla prima apertura della finestra (può servire la password)
        self._da_aprire = [nome_sessione] if nascosta and self.tray else []
        if not self._da_aprire:
            QTimer.singleShot(50, lambda: (self._avvio(nome_sessione), self.pannello_chiesto and self.apri_pannello()))
        if core.impostazioni()["cerca_aggiornamenti"]:
            QTimer.singleShot(ATTESA_AGGIORNAMENTI_MS, self._cerca_aggiornamenti_avvio)

    # --- sessione
    def _avvio(self, nome_sessione):
        try:
            s = Sessione.apri(nome_sessione) if nome_sessione else Sessione.ultima()
        except core.Bloccato as e:
            s = Sessione.apri(e.nome) if caveau_qt.sblocca(self, core.CUSTODE, e.nome) else None
        except Errore as e:
            messaggio(self, str(e), True)
            s = None
        if s is None:
            self.dialogo_sessioni()
        else:
            self.apri_sessione(s)

    def dialogo_sessioni(self):
        if self._occupato:
            return messaggio(self, "Attendi la fine dell'operazione in corso.", True)
        d = DialogoSessioni(self)
        if d.exec() == QDialog.DialogCode.Accepted and d.scelta:
            self.apri_sessione(d.scelta)
        elif not self.sess:
            self.aggiorna_tutto()

    def apri_sessione(self, s):
        prima = self.sess
        if prima and prima.protetta and prima.nome != s.nome:
            core.CUSTODE.blocca(prima.nome)     # aprendo un'altra sessione la protetta si richiude
        self.sess = s
        self.analisi = None
        self._piano = None
        self.testata.sessione, self.testata.remote = s.nome, s.remote
        self.testata.tipo = "PC" if s.locale else core.NOMI_TIPO.get(s.tipo, s.tipo or "cloud").upper()
        self.intestazione_salvata()
        if s.inv.exists():
            self.nuova_analisi(vai=None)
        else:
            self.aggiorna_tutto()
            self.nav.setCurrentRow(0)
        ex = s.d.get("esecuzione")
        if ex and not ex.get("finita"):
            self.nav.setCurrentRow(6)
            self.notifica("c'è un'esecuzione interrotta: puoi riprenderla")

    def chiudi_sessione(self):
        """Lascia la sessione aperta (e la richiude se è protetta)."""
        s = self.sess
        self.sess, self.analisi, self._piano = None, None, None
        self.testata.sessione, self.testata.remote, self.testata.tipo = "—", "", "CLOUD"
        self.aggiorna_tutto()
        if s and s.protetta:
            core.CUSTODE.blocca(s.nome)

    def dialogo_protetti(self):
        if not self.sess:
            return messaggio(self, "Apri prima una sessione.", True)
        if self._occupato:
            return messaggio(self, "Attendi la fine dell'operazione in corso.", True)
        nome_s = self.sess.nome

        def riapri(n):
            try:
                self.apri_sessione(Sessione.apri(n))
            except Errore as e:
                self.chiudi_sessione()
                messaggio(self, str(e), True)

        def chiudi():
            self.chiudi_sessione()
            QTimer.singleShot(150, self.dialogo_sessioni)

        caveau_qt.DialogoProtetti(
            self, core.CUSTODE, nome_s, "sessione", occupato=lambda: bool(self._occupato), riapri=riapri,
            chiudi=chiudi, nota_proteggi="Il cloud e le cartelle del PC non cambiano: si cifrano inventario, "
            "risposte dell'IA, scelte e registri della sessione.").exec()

    def nuova_analisi(self, vai=1):
        s = self.sess
        self.notifica("analisi in corso…")

        def fatto(a):
            if s is not self.sess:
                return              # nel frattempo si è aperta un'altra sessione
            self.analisi = a
            self._piano = None
            self.aggiorna_tutto()
            self.notifica(f"analisi pronta · {len(a.gruppi)} gruppi di doppioni, {human(a.recuperabile)} recuperabili")
            if vai is not None:
                self.nav.setCurrentRow(vai)
            elif self.nav.currentRow() < 0:
                ultima = self._conf().get("pagina", 1)
                self.nav.setCurrentRow(ultima if isinstance(ultima, int) else 1)

        self.lavora(lambda: s.analisi(ricalcola=True), fatto)

    def piano(self):
        if not self.sess or not self.analisi:
            return None
        if self._piano is None:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                self._piano = self.sess.piano()
            finally:
                QApplication.restoreOverrideCursor()
        return self._piano

    def cambiato(self, ricarica_pagina=True):
        """Una scelta è cambiata (già salvata): ricalcola il piano dopo un attimo."""
        self._piano = None
        self.gen += 1
        self._ricarica_pagina = ricarica_pagina
        self.t_piano.start()
        self.intestazione_salvata()

    def _ricalcola(self):
        self._aggiorna_nav()
        pag = self.stack.currentWidget()
        if getattr(self, "_ricarica_pagina", True) or isinstance(pag, (PaginaStruttura, PaginaEsegui)):
            pag.aggiorna()
            pag._gen = self.gen

    def aggiorna_tutto(self):
        self.gen += 1
        for p in self.pagine:
            p.aggiorna()
            p._gen = self.gen
        self._aggiorna_nav()

    def _aggiorna_nav(self):
        s, a = self.sess, self.analisi
        badge = [("", None)] * 7
        if s:
            inv = s.d.get("inventario")
            badge[0] = (human(inv["byte"]), GRN) if inv else ("DA FARE", MAG)
        if a:
            badge[1] = (f"{len(a.righe)} cart.", DIM)
            badge[2] = ("✔" if s.risposta_salvata() else "—", GRN if s.risposta_salvata() else DIM)
            badge[3] = (human(a.recuperabile), MAG)
            badge[4] = (f"{len(s.d['regole'])} regole", CYA)
            pl = self.piano()
            if pl:
                badge[5] = (str(len(pl.conflitti)) if pl.conflitti else "✔", RED if pl.conflitti else GRN)
                ex = s.d.get("esecuzione")
                badge[6] = ("RIPRENDI", MAG) if ex and not ex.get("finita") else \
                    ("FATTO", GRN) if ex else ("PRONTO", YEL) if pl.eseguibile else ("BLOCCATO", RED)
        for i, (t, c) in enumerate(badge):
            it = self.nav.item(i)
            it.setData(Qt.ItemDataRole.UserRole + 1, t)
            it.setData(Qt.ItemDataRole.UserRole + 2, c)

    # --- tray e opzioni
    def mostra(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self._da_aprire:
            self._avvio(self._da_aprire.pop())

    def mostra_nascondi(self):
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.mostra()

    # --- aggiornamenti all'avvio
    def _cerca_aggiornamenti_avvio(self):
        """Controllo in sottofondo: non segna la finestra come occupata e, senza rete o senza novità,
        non mostra niente."""
        w = Lavoratore(core.controlla_aggiornamenti)
        self._lavori.append(w)

        def fine():
            if w in self._lavori:
                self._lavori.remove(w)

        w.finito.connect(lambda info: (fine(), self._proponi_aggiornamento(info)))
        w.fallito.connect(lambda _e: fine())
        w.start()

    def _proponi_aggiornamento(self, info):
        if not info.get("disponibile") or not info.get("aggiornabile"):
            return
        novita = "\n".join("· " + n.split(" ", 1)[-1] if not n.startswith("·") else n
                           for n in info.get("novita", [])[:8])
        testo = (f"È disponibile Tidy My Cloud {info['ultima']} (installata: {info['installata']})."
                 + (f"\n\nNovità:\n{novita}" if novita else "")
                 + "\n\nAggiornare ora? Tidy My Cloud si riavvia sulla stessa sessione.")
        if chiedi_scelta(self, "Aggiornamento disponibile", testo, "Aggiorna"):
            self.opzioni(installa=True)

    def riavvia(self):
        """Riparte con il codice nuovo sulla stessa sessione. La nuova istanza (--dopo-riavvio) aspetta che
        questa chiuda, perché la finestra è a istanza unica. Uguale su Linux e Windows."""
        if sistema.CONGELATO:
            programma, args = sys.executable, []
        else:
            programma, args = sys.executable, [str(core.SORGENTE / "tidy-my-cloud-gui")]
        args += ["--dopo-riavvio"] + (["--sessione", self.sess.nome] if self.sess else [])
        QProcess.startDetached(programma, args)
        self.esci()

    def esci(self):
        self._esci = True
        if self.close():
            QApplication.quit()
        else:
            self._esci = False

    def apri_pannello(self):
        """Le Opzioni chieste da fuori (--impostazioni): non sopra un'altra finestra di dialogo."""
        if QApplication.activeModalWidget() is None:
            self.opzioni()

    def opzioni(self, installa=False):
        """Finestra ⚙ Opzioni; installa=True parte subito con l'aggiornamento (domanda all'avvio)."""
        d = DialogoOpzioni(self, self.tray is not None)
        if installa:
            QTimer.singleShot(0, d._installa)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        imp, avvio = d.valori()
        # si uniscono alle impostazioni salvate: le esclusioni globali stanno nello stesso file
        tutte = core.impostazioni()
        tutte.update(imp)
        imp = tutte
        core.salva_impostazioni(imp)
        core.imposta_avvio_automatico(avvio)
        core.installa_icona_menu(imp["icona"])
        ic = icona()
        QApplication.instance().setWindowIcon(ic)
        self.setWindowIcon(ic)
        if self.tray:
            self.tray.setIcon(ic)
        self.notifica(f"opzioni salvate · icona {imp['icona']} · avvio automatico {'sì' if avvio else 'no'}")

    def apri_percorsi(self, percorsi):
        """Mostra nel file manager i file (selezionati) o le cartelle, sul PC o nel cloud montato."""
        percorsi = list(dict.fromkeys(p for p in percorsi if p is not None))
        if not percorsi or not self.sess:
            return
        if len(percorsi) > 20:
            self.notifica(f"apro solo i primi 20 di {len(percorsi)}")
            percorsi = percorsi[:20]
        trovati, motivi = [], []
        for p in percorsi:
            loc, motivo = core.percorso_sul_pc(self.sess, p)
            (trovati.append(loc) if loc else motivi.append(motivo))
        if not trovati:
            return messaggio(self, motivi[0] if motivi else "percorso non trovato", True)
        mostra_nel_file_manager(trovati)
        self.notifica(f"aperto nel file manager: {trovati[0]}" + (f" (+{len(trovati) - 1})" if len(trovati) > 1 else "")
                      + (f" · {len(motivi)} non raggiungibili" if motivi else ""))

    def voci_cartelle(self, cartelle):
        cartelle = [c for c in cartelle if c]
        if not cartelle:
            return []
        return [("📂 Apri percorso", lambda: self.apri_percorsi(cartelle)),(f"⧉ Vedi i doppioni di {'questa cartella' if len(cartelle) == 1 else f'{len(cartelle)} cartelle'}",
                 lambda: self.mostra_doppioni(cartelle)),
                (f"↻ Riscansiona {'questa cartella' if len(cartelle) == 1 else f'{len(cartelle)} cartelle'}",
                 lambda: self.riscansiona(cartelle)),
                ("⧉ Copia percorso", lambda: QGuiApplication.clipboard().setText("\n".join(cartelle)))]

    def voci_file(self, percorsi):
        percorsi = [p for p in percorsi if p]
        if not percorsi:
            return []
        cartelle = sorted({padre(p) for p in percorsi if padre(p)})
        voci = [("📂 Apri percorso", lambda: self.apri_percorsi(percorsi)),
                (f"🗑 Elimina ora {core.dove(self.sess)} ({len(percorsi)} file)", lambda: self.elimina_subito(percorsi))]
        if cartelle:
            voci.append(("↻ Riscansiona la cartella", lambda: self.riscansiona(cartelle)))
        voci.append(("⧉ Copia percorso", lambda: QGuiApplication.clipboard().setText("\n".join(percorsi))))
        return voci

    def riscansiona(self, cartelle):
        self.nav.setCurrentRow(0)
        self.pagine[0].riscansiona(cartelle)

    def elimina_subito(self, percorsi):
        percorsi = sorted({p for p in percorsi if p})
        if not percorsi:
            return self.notifica("seleziona prima uno o più file (Ctrl/Shift per più di uno)")
        if self._occupato:
            return messaggio(self, "Attendi la fine dell'operazione in corso.", True)
        s = self.sess
        unici, gruppi = core.senza_altre_copie(s, percorsi)
        dim = {f.p: f.s for f in s.files()}
        elenco = "\n".join("  " + p for p in percorsi[:12]) + (f"\n  … e altri {len(percorsi) - 12}"
                                                               if len(percorsi) > 12 else "")
        extra = ""
        if unici or gruppi:
            extra = (f"\n\n⚠ ATTENZIONE: {unici + gruppi} file non avranno più NESSUNA copia "
                     f"(restano solo nel {core.cestino_di(s)} finché non lo svuoti).")
        if not chiedi_conferma(
                self, f"Eliminare ora {core.dove(s)}?",
                f"{len(percorsi)} file ({human(sum(dim.get(p, 0) for p in percorsi))}) verranno eliminati SUBITO "
                f"da {s.remote} e tolti dall'inventario:\n\n{elenco}{extra}", "ELIMINA"):
            return
        self.notifica(f"eliminazione di {len(percorsi)} file in corso…")

        def fatto(_):
            self.notifica(f"✔ {len(percorsi)} file eliminati (nel {core.cestino_di(s)}) · ricalcolo l'analisi…")
            self.nuova_analisi(vai=None)

        self.lavora(lambda: core.elimina_subito(s, percorsi), fatto)

    def _vai(self, i):
        self.stack.setCurrentIndex(i)
        p = self.pagine[i]
        if not p.in_cache or p._gen != self.gen:
            p.aggiorna()
            p._gen = self.gen

    def mostra_doppioni(self, cartelle):
        """Apre DOPPIONI mostrando solo ciò che sta in queste cartelle."""
        pag = self.pagine[3]
        self.nav.setCurrentRow(3)
        pag.imposta_cartelle(cartelle)

    # --- servizi
    def occupata(self):
        """True (con un avviso) se c'è già un'operazione in corso: due insieme si rovinerebbero l'inventario."""
        if self._occupato:
            messaggio(self, "Attendi la fine dell'operazione in corso.", True)
        return bool(self._occupato)

    def cartelle_scritte(self, cartelle):
        """Percorsi scelti o scritti a mano, senza ripetizioni; quelli non validi (es. «..») si saltano."""
        note, out = self.analisi.cartelle if self.analisi else set(), []
        for c in cartelle:
            try:
                out.append(c if c in note else core.norm(c))
            except ValueError:
                self.notifica(f"percorso non valido: {c.strip()}")
        return list(dict.fromkeys(c for c in out if c))

    def leggi_quota(self, chiave, poi):
        """Legge lo spazio del cloud in sottofondo (può volerci un minuto) e lo salva nella sessione."""
        s = self.sess

        def ok(q):
            if s is not self.sess:
                return
            if q:
                s.d[chiave] = q
                s.salva()
            poi(q)
        self.lavora(lambda: core.spazio_remote(s.remote), ok, sfondo=True)

    def lavora(self, fn, ok=None, ko=None, sfondo=False):
        """sfondo=True: una lettura che non impedisce di fare altro."""
        w = Lavoratore(fn)
        self._lavori.append(w)
        if not sfondo:
            self.occupato(True)

        def fine():
            if not sfondo:
                self.occupato(False)
            self._lavori.remove(w)

        w.finito.connect(lambda r: (fine(), ok and ok(r)))
        w.fallito.connect(lambda e: (fine(), ko(e) if ko else messaggio(self, e, True)))
        w.start()

    def occupato(self, on):
        self._occupato += 1 if on else -1
        self._occupato = max(0, self._occupato)

    def notifica(self, t):
        self.barra_stato.setText(f"<span style='color:{CYA}'>▸</span> {t}")

    def intestazione_salvata(self):
        if self.sess and self.sess.file.exists():
            self.testata.salvato = time.strftime("%H:%M:%S", time.localtime(self.sess.file.stat().st_mtime))
        self.testata.update()

    def _conf(self):
        try:
            return json.loads(GUI_CONF.read_text())
        except (OSError, json.JSONDecodeError):
            return {}

    def _carica_geometria(self):
        g = self._conf().get("geometria")
        if g:
            self.restoreGeometry(bytes.fromhex(g))

    def _ferma_tutto(self, attesa=30):
        """Prima di chiudere: ferma rclone e aspetta i lavori in corso (un file sul PC non resta a metà)."""
        scansione, esegui = self.pagine[0], self.pagine[6]
        scansione._ferma_locale, scansione.coda_c, esegui.coda = True, [], []
        if scansione.hash_in_corso:
            scansione.hash_in_corso["ferma"] = True
        for proc in (scansione.proc, scansione.proc_c, esegui.proc):
            if isinstance(proc, QProcess):      # «locale» = lo fa un thread, qui sotto
                proc.blockSignals(True)
                proc.kill()
                proc.waitForFinished(3000)
        fine = time.time() + attesa
        for w in self._lavori:
            w.blockSignals(True)
            if w.isRunning():
                w.wait(int(max(0.0, fine - time.time()) * 1000))

    def closeEvent(self, e):
        if not self._esci and self.tray and core.impostazioni()["chiudi_in_tray"]:
            e.ignore()
            self.hide()
            if not self._avvisato_tray:
                self.tray.showMessage("Tidy My Cloud", "Continua nella tray: clic sull'icona per riaprire, "
                                      "tasto destro → Esci per chiudere.", icona(), 4000)
                self._avvisato_tray = True
            return
        if self._occupato and not chiedi_conferma(
                self, "Operazione in corso", "C'è un'operazione in corso. Chiudendo si interrompe; le scelte sono "
                "già salvate e un'esecuzione si potrà riprendere. Chiudere?"):
            e.ignore()
            return
        self.hide()
        self._ferma_tutto()
        if isinstance(self.pagine[2], PaginaIA):
            self.pagine[2]._salva_istr()
        try:
            colonne = dict(STATI_COLONNE)
            for k, hh in COLONNE.items():
                if not k.startswith("tabella-"):
                    try:
                        colonne[k] = bytes(hh.saveState()).hex()
                    except RuntimeError:     # tabella di un dialogo già chiuso
                        pass
            core.scrivi_atomico(GUI_CONF, json.dumps({"geometria": bytes(self.saveGeometry()).hex(),
                                                      "pagina": self.nav.currentRow(), "colonne": colonne}))
        except OSError:
            pass
        if self.tray:
            self.tray.hide()
        core.CUSTODE.blocca_tutti()          # le sessioni protette si richiudono
        e.accept()
        QApplication.quit()


def mostra_nel_file_manager(percorsi):
    """File: cartella aperta con il file selezionato (org.freedesktop.FileManager1.ShowItems, come fanno
    Dolphin, Nautilus, Nemo, Thunar…; su Windows «explorer /select,»). Cartelle: aperte direttamente.
    Non apre i file: su OneDrive per Windows un file solo online resta tale."""
    if sistema.WINDOWS:
        import subprocess
        for p in percorsi[:10]:
            p = str(Path(p))
            if Path(p).is_dir():
                os.startfile(p)       # noqa: S606 - apre la cartella in Esplora file
            else:
                subprocess.Popen(["explorer", f"/select,{p}"])
        return
    from PyQt6.QtDBus import QDBusConnection, QDBusMessage
    file_ = [p for p in percorsi if not Path(p).is_dir()]
    cartelle = [p for p in percorsi if Path(p).is_dir()]
    for metodo, lista in (("ShowItems", file_), ("ShowFolders", cartelle)):
        if not lista:
            continue
        msg = QDBusMessage.createMethodCall("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                                            "org.freedesktop.FileManager1", metodo)
        msg.setArguments([[QUrl.fromLocalFile(str(p)).toString() for p in lista], ""])
        risposta = QDBusConnection.sessionBus().call(msg)
        if risposta.type() == QDBusMessage.MessageType.ErrorMessage:
            for p in lista:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(p if p in cartelle else Path(p).parent)))


def icona():
    f = core.file_icona()
    ic = QIcon(str(f))
    if not ic.isNull():
        return ic
    pm = QPixmap(64, 64)
    pm.fill(QColor(YEL))
    return QIcon(pm)


def main(nome_sessione=None, tray=False, pannello=False):
    core.migra_dal_vecchio_nome()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("tidy-my-cloud")
    app.setDesktopFileName("tidy-my-cloud")
    # una sola finestra: se è già aperta (anche nascosta nella tray) la si mostra e basta
    utente = os.getuid() if hasattr(os, "getuid") else re.sub(r"\W", "_", os.environ.get("USERNAME", "utente"))
    nome_server = f"tidy-my-cloud-{utente}"
    if "--dopo-riavvio" in sys.argv:
        # dopo un aggiornamento: si aspetta (al massimo 20 s) che la vecchia istanza abbia chiuso
        fine = time.time() + 20
        while time.time() < fine:
            prova_ = QLocalSocket()
            prova_.connectToServer(nome_server)
            if not prova_.waitForConnected(200):
                break
            prova_.disconnectFromServer()
            time.sleep(0.5)
    sock = QLocalSocket()
    sock.connectToServer(nome_server)
    if sock.waitForConnected(300):
        sock.write(b"impostazioni" if pannello else b"mostra")
        sock.flush()
        sock.waitForBytesWritten(300)
        return 0
    QLocalServer.removeServer(nome_server)
    server = QLocalServer()
    server.listen(nome_server)
    app.setStyle("Fusion")
    stile.carica_caratteri()
    app.setStyleSheet(stile.foglio())
    misure_qt.applica(app)
    errori_qt.installa("Tidy My Cloud", core.DATI / "errori.log")
    app.setWindowIcon(icona())
    w = Finestra(nome_sessione, nascosta=tray)

    def messaggio():
        c = server.nextPendingConnection()
        if c is None:
            return
        c.waitForReadyRead(300)
        testo = bytes(c.readAll())
        c.close()
        w.mostra()
        if testo == b"impostazioni":
            w.apri_pannello()
    server.newConnection.connect(messaggio)
    if w.tray:
        app.setQuitOnLastWindowClosed(False)
    if not (tray and w.tray):
        w.show()
    w.pannello_chiesto = pannello
    codice = app.exec()
    if any(x.isRunning() for x in w._lavori):
        # una richiesta di rete ancora in attesa: tutto è già salvato, e distruggere il suo thread farebbe crash
        os._exit(codice)
    return codice
