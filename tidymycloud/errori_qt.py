"""Un errore imprevisto non chiude il programma: si avvisa e si scrive nel registro.

Stesso file in Transcriber, Tidy My Cloud, Audio-Guida-Generator e Soul Spark (se si cambia, ricopiarlo).

Perché serve: con PyQt6 un'eccezione non prevista in un pulsante chiude di colpo tutto il programma (abort), senza
messaggi e perdendo il lavoro aperto.
"""

import sys
import time
import traceback
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox

MASSIMO = 200_000           # byte del registro: oltre si tiene solo la parte nuova


def _registra(registro, testo):
    try:
        registro.parent.mkdir(parents=True, exist_ok=True)
        modo = "a" if registro.exists() and registro.stat().st_size < MASSIMO else "w"
        with open(registro, modo, encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S\n") + testo + "\n")
    except OSError:
        pass


def installa(nome, registro):
    """Da chiamare all'avvio, dopo QApplication. nome: del programma; registro: file dove scrivere gli errori."""
    registro = Path(registro)
    visti, aperti = set(), set()          # aperti: senza un riferimento Python butterebbe via l'avviso

    def avvisa(breve, testo):
        d = QMessageBox(QMessageBox.Icon.Warning, f"{nome}: errore imprevisto",
                        f"Qualcosa non è andato, ma {nome} resta aperto.\n\n{breve}\n\nDettagli in {registro}",
                        QMessageBox.StandardButton.Ok, QApplication.activeWindow())
        d.setDetailedText(testo)
        d.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        aperti.add(d)
        d.finished.connect(lambda _: aperti.discard(d))
        d.open()                                    # senza bloccare chi stava lavorando

    def gancio(tipo, valore, traccia):
        testo = "".join(traceback.format_exception(tipo, valore, traccia))
        if sys.stderr is not None:                  # su Windows senza console non c'è
            sys.stderr.write(testo)
        if issubclass(tipo, KeyboardInterrupt):
            QApplication.quit()
            return
        _registra(registro, testo)
        if testo not in visti and QApplication.instance() is not None:      # lo stesso errore si dice una volta
            visti.add(testo)
            QTimer.singleShot(0, lambda: avvisa(f"{tipo.__name__}: {valore}", testo))
    sys.excepthook = gancio
