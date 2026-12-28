"""La lingua nella finestra: `avvia(app)` all'inizio, `DialogoLingua` la sceglie. Stesso file in Audio-Guida-Generator,
Transcriber e Tidy My Cloud: cambia solo lingua.py, che dice dove sta la scelta."""
from PyQt6.QtCore import QLibraryInfo, QLocale, Qt, QTranslator
from PyQt6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

try:
    from . import cornice_qt, errori_qt, languages_qt, lingua
    from .lingua import _
except ImportError:          # programma senza pacchetto (Audio-Guida Generator)
    import cornice_qt  # type: ignore[no-redef]
    import errori_qt  # type: ignore[no-redef]
    import lingua  # type: ignore[no-redef]
    from lingua import _  # type: ignore[no-redef]
    from lingue import languages_qt  # type: ignore[no-redef]

DA_DESTRA = ("ar", "fa", "he", "ur")


def avvia(app):
    """Da chiamare dopo QApplication e prima di creare la finestra."""
    cornice_qt.traduci = errori_qt.traduci = _
    codice = lingua.testi().code
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if codice in DA_DESTRA else Qt.LayoutDirection.LeftToRight)
    traduttore = QTranslator(app)            # le finestre di Qt (Apri, Salva, Sì/No…)
    if codice != "en" and traduttore.load(QLocale(codice), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(traduttore)
    if lingua.aggiornamenti():
        languages_qt.look_for_news(lingua.testi(), lambda: None)       # si vedono alla prossima apertura


class DialogoLingua(QDialog):
    """La scelta della lingua, le traduzioni nuove da GitHub, e una lingua in più con la propria chiave."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_("Language"))
        self.setMinimumWidth(620)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(10)
        r = QHBoxLayout()
        r.addWidget(QLabel(_("Language")))
        self.quale = QComboBox()
        r.addWidget(self.quale, 1)
        v.addLayout(r)
        self.nota = QLabel(_("Valid from the next time you open the program."))
        self.nota.setObjectName("nota")
        self.nota.setWordWrap(True)
        v.addWidget(self.nota)
        self.pannello = languages_qt.LanguagePanel(lingua.testi(), lingua.aggiornamenti())
        self.pannello.changed.connect(self._riempi)
        self.pannello.updates_changed.connect(lambda si: self._salva(aggiorna=si))
        v.addWidget(self.pannello)
        v.addStretch(1)
        r = QHBoxLayout()
        r.addStretch(1)
        chiudi = QPushButton(_("Close"))
        chiudi.clicked.connect(self.accept)
        r.addWidget(chiudi)
        v.addLayout(r)
        self._riempi()
        self.quale.currentIndexChanged.connect(lambda _i: self._salva(lingua=self.quale.currentData()))

    def _riempi(self):
        self.quale.blockSignals(True)
        self.quale.clear()
        for codice, nome in lingua.possibili():
            self.quale.addItem(nome, codice)
        self.quale.setCurrentIndex(max(0, self.quale.findData(lingua.scelta())))
        self.quale.blockSignals(False)

    def _salva(self, **cosa):
        try:
            lingua.salva(**cosa)
        except OSError as e:
            self.nota.setText(_("The language was not saved:\n{e}").format(e=e))
