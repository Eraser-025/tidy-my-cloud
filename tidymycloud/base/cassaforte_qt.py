"""Le finestre della cassaforte coi pezzi della base, e la scheda per le impostazioni.

  cassaforte_qt.protetti(finestra, CUSTODE, nome, riapri=…, chiudi=…)    proteggere, bloccare, cambiare password, nascondere
  cassaforte_qt.sblocca(finestra, CUSTODE, nome) → bool                  chiede password, chiave o recupero
  cassaforte_qt.apri_nascosta(finestra, CUSTODE) → nome o None
  schede(): [(_("Vault"), cassaforte_qt.SchedaCassaforte(CUSTODE))]
"""
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QMessageBox, QVBoxLayout, QWidget

from . import NOME, caveau, caveau_qt, impostazioni
from .cassaforte import dove, predefinita
from .caveau_qt import apri_nascosta, sblocca
from .lingua import _
from .pezzi_qt import bottone, etichetta


def _riga(*cose, stretch_fine=True):
    r = QHBoxLayout()
    for c in cose:
        if c is None:
            r.addStretch(1)
        else:
            r.addWidget(c)
    if stretch_fine and cose and cose[-1] is not None:
        r.addStretch(1)
    return r


def _messaggio(padre, testo, errore=False):
    (QMessageBox.warning if errore else QMessageBox.information)(padre, NOME, testo)


caveau_qt.usa(bottone=lambda testo, tipo=None, cb=None, tip=None: bottone(testo, cb or (lambda: None), tipo, tip or ""),
              sezione=lambda testo: etichetta(testo, "sezione"),
              etichetta=lambda testo, obj=None, wrap=False: etichetta(testo, obj, wrap), riga=_riga, messaggio=_messaggio)


def protetti(finestra, custode, nome, **azioni):
    """azioni: occupato, rilascia, riapri, chiudi, nota_proteggi (vedi caveau_qt.DialogoProtetti)."""
    return caveau_qt.DialogoProtetti(finestra, custode, nome, **azioni).exec()


class SchedaCassaforte(QWidget):
    """Dove stanno le cartelle cifrate, se si può usare, e «chiudi tutto»."""

    def __init__(self, custode):
        super().__init__()
        self.custode = custode
        q = QVBoxLayout(self)
        q.setContentsMargins(16, 10, 16, 14)
        q.setSpacing(10)
        q.addWidget(etichetta(_("Encrypted vault"), "sezione"))
        manca = caveau.disponibile()
        q.addWidget(etichetta(manca or _("Ready: what you protect becomes unreadable without its password or security key."), "errore" if manca else None))
        q.addWidget(etichetta(_("Vault folder"), "sezione"))
        self.campo = caveau_qt.campo_percorso(dove())
        q.addWidget(self.campo)
        self.b_solita = bottone(_("Usual folder"), lambda: self._metti(""))
        q.addLayout(_riga(bottone(_("Choose…"), self._scegli), self.b_solita))
        q.addWidget(etichetta(_("It is used for what you protect from now on: what is already protected stays where it is."), "nota"))
        q.addLayout(_riga(bottone(_("🔒 Lock everything now"), self._chiudi)))
        q.addStretch(1)
        self._mostra()

    def _mostra(self):
        self.campo.setText(str(dove()))
        self.campo.setCursorPosition(0)
        self.b_solita.setEnabled(dove() != predefinita())

    def _metti(self, cartella):
        impostazioni.imposta(cartella_caveau=cartella)
        self._mostra()

    def _scegli(self):
        if d := QFileDialog.getExistingDirectory(self, _("Vault folder"), str(dove())):
            self._metti(d)

    def _chiudi(self):
        self.custode.blocca_tutti()
        ancora = [n for n in self.custode.visibili() if self.custode.aperto(n)]
        _messaggio(self, _("Still open, some program is using them: {nomi}").format(nomi=", ".join(ancora)) if ancora else _("Everything is locked."),
                   bool(ancora))


__all__ = ["SchedaCassaforte", "apri_nascosta", "protetti", "sblocca"]
