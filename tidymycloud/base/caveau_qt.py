"""Finestre per i caveau (caveau.py) in PyQt6: proteggere, aprire, chiave di recupero, «Protetti».

Stesso file in Tidy My Cloud e Audio-Guida-Generator (Transcriber ha le sue). Usa i pulsanti e le
etichette del programma: prima di tutto si chiama `usa(bottone=…, sezione=…, etichetta=…, riga=…,
messaggio=…)` con le funzioni del programma.
"""

import threading

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout,
                             QInputDialog, QLineEdit, QMessageBox, QProgressBar, QRadioButton, QVBoxLayout, QWidget)

try:
    from . import caveau
except ImportError:          # programma senza pacchetto (Audio-Guida-Generator)
    import caveau
try:
    from .lingua import _
except ImportError:          # programma senza pacchetto (Audio-Guida Generator)
    from lingua import _  # type: ignore[no-redef]

_ui: dict = {}


def usa(**funzioni):
    """bottone(testo, tipo, cb, tip), sezione(testo), etichetta(testo, obj, wrap), riga(*w, stretch_fine),
    messaggio(parent, testo, errore)."""
    _ui.update(funzioni)


def _b(*a, **k):
    return _ui["bottone"](*a, **k)


def _s(t):
    return _ui["sezione"](t)


def _e(*a, **k):
    return _ui["etichetta"](*a, **k)


def _r(*a, **k):
    return _ui["riga"](*a, **k)


def _m(parent, testo, errore=False):
    return _ui["messaggio"](parent, testo, errore)


def _si(parent, titolo, testo):
    return QMessageBox.question(parent, titolo, testo) == QMessageBox.StandardButton.Yes


def campo_segreto(segnaposto=""):
    c = QLineEdit()
    c.setEchoMode(QLineEdit.EchoMode.Password)
    c.setPlaceholderText(segnaposto)
    return c


def campo_percorso(p):
    c = QLineEdit(str(p or ""))
    c.setReadOnly(True)
    c.setCursorPosition(0)
    return c


class _Lavoro(QObject):
    finito = pyqtSignal(object)
    fallito = pyqtSignal(object)
    evento = pyqtSignal(str, object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.stop = threading.Event()

    def avvia(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            self.finito.emit(self.fn(self))
        except caveau.Errore as e:
            self.fallito.emit(e)
        except Exception as e:  # noqa: BLE001 - la finestra non deve chiudersi per un errore
            self.fallito.emit(caveau.Errore(f"{type(e).__name__}: {e}"))


class DialogoAttesa(QDialog):
    """Esegue fn(lavoro) in un thread con l'avanzamento; esegui() ritorna il risultato o solleva l'errore.
    Nel lavoro: lavoro.evento.emit("testo", str) o ("avanza", (fatti, totale, nome)); lavoro.stop."""

    def __init__(self, parent, titolo, fn, fermabile=True):
        super().__init__(parent)
        self.setWindowTitle(titolo)
        self.setMinimumWidth(640)
        self.ris = self.err = None
        self.finito = False
        v = QVBoxLayout(self)
        v.addWidget(_s(titolo))
        self.testo = _e("…", None, True)
        v.addWidget(self.testo)
        self.barra = QProgressBar()
        self.barra.setRange(0, 0)
        v.addWidget(self.barra)
        self.b_ferma = _b(_("Stop"), "pericolo", self._ferma, _("Stops without changing anything"))
        self.b_ferma.setVisible(fermabile)
        v.addLayout(_r(None, self.b_ferma))
        self.w = _Lavoro(fn)
        self.w.finito.connect(self._ok)
        self.w.fallito.connect(self._ko)
        self.w.evento.connect(self._evento)

    def _evento(self, tipo, d):
        if tipo == "testo":
            self.testo.setText(str(d))
        elif tipo == "avanza":
            fatti, totale, nome = d
            self.barra.setRange(0, 1000)
            self.barra.setValue(int(1000 * fatti / totale) if totale else 1000)
            self.testo.setText(_("copying and checking {nome}  ·  {fatti} of {totale}").format(nome=nome, fatti=caveau.human(fatti), totale=caveau.human(totale)))

    def _ferma(self):
        self.w.stop.set()
        self.b_ferma.setEnabled(False)
        self.testo.setText(_("stopping…"))

    def _ok(self, r):
        self.ris, self.finito = r, True
        self.accept()

    def _ko(self, e):
        self.err, self.finito = e, True
        self.accept()

    def reject(self):          # Esc e la X non chiudono mentre lavora
        if self.finito:
            super().reject()

    def esegui(self):
        self.w.avvia()
        self.exec()
        if self.err:
            raise self.err
        return self.ris


def _con_avanzamento(w):
    return {"avviso": lambda t: w.evento.emit("testo", t),
            "avanzamento": lambda f, n, nome: w.evento.emit("avanza", (f, n, nome)), "fermati": w.stop.is_set}


def elenca_chiavi(elenco):
    """Le chiavi di sicurezza collegate. Nessuna è già scelta, nemmeno se è una sola, e niente dice qual è
    quella giusta: la sceglie chi apre."""
    elenco.clear()
    chiavi = caveau.chiavi_fido2()
    elenco.addItem(_("choose the key…") if chiavi else _("no key connected: connect it and press ↻"), "")
    for dev, descr in chiavi:
        elenco.addItem(f"{descr}  ({dev})", dev)


class DialogoSegreto(QDialog):
    """Password (due volte) oppure chiave di sicurezza FIDO2 + PIN; con nascondi=True anche la casella
    «nascondi dall'elenco»."""

    def __init__(self, parent, titolo, testo, metodo="password", nascondi=False, solo_password=False):
        super().__init__(parent)
        solo_password = solo_password or not caveau.fido2_possibile()
        self.setWindowTitle(titolo)
        self.setMinimumWidth(760)
        v = QVBoxLayout(self)
        v.addWidget(_s(titolo))
        if testo:
            v.addWidget(_e(testo, "nota", True))
        self.gr = QButtonGroup(self)
        self.r_pw = QRadioButton(_("Password"))
        self.r_fido = QRadioButton(_("Security key (YubiKey, Token2…: touch + PIN)"))
        for i, r in enumerate((self.r_pw, self.r_fido)):
            self.gr.addButton(r, i)
            v.addWidget(r)
            r.setVisible(not solo_password)
        self.box_pw = QWidget()
        g = QGridLayout(self.box_pw)
        g.setContentsMargins(24, 2, 0, 6)
        self.pw1, self.pw2 = campo_segreto(_("at least 8 characters")), campo_segreto(_("repeat password"))
        g.addWidget(_e(_("Password")), 0, 0)
        g.addWidget(self.pw1, 0, 1)
        g.addWidget(_e(_("Repeat")), 1, 0)
        g.addWidget(self.pw2, 1, 1)
        v.addWidget(self.box_pw)
        self.box_fido = QWidget()
        g = QGridLayout(self.box_fido)
        g.setContentsMargins(24, 2, 0, 6)
        self.chiavi = QComboBox()
        g.addWidget(_e(_("Key")), 0, 0)
        g.addWidget(self.chiavi, 0, 1)
        g.addWidget(_b("↻", None, self.cerca_chiavi, _("Search for connected keys again")), 0, 2)
        self.pin = campo_segreto(_("Key FIDO2 PIN"))
        g.addWidget(_e("PIN"), 1, 0)
        g.addWidget(self.pin, 1, 1)
        g.addWidget(_e(_("The key FIDO2 PIN is required (set it up with Yubico Authenticator or the Token2 app). After «OK» "
                         "touch the key when it flashes, even multiple times. Opening it will require the key and its PIN."), "nota", True), 2, 0, 1, 3)
        g.setColumnStretch(1, 1)
        v.addWidget(self.box_fido)
        self.ck_nascosto = QCheckBox(_("Hide from the list (reopen with «Open hidden…» by typing the exact name)"))
        self.ck_nascosto.setVisible(nascondi)
        v.addWidget(self.ck_nascosto)
        self.errore = _e("", "errore", True)
        v.addWidget(self.errore)
        bb = QDialogButtonBox()
        bb.addButton(_b("OK", "primario"), QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(_b(_("Cancel")), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self._controlla)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.gr.idClicked.connect(lambda _i: self._mostra())
        (self.r_fido if metodo == "fido2" and not solo_password else self.r_pw).setChecked(True)
        self.cerca_chiavi()
        self._mostra()

    def cerca_chiavi(self):
        elenca_chiavi(self.chiavi)

    def _mostra(self):
        self.box_pw.setVisible(self.r_pw.isChecked())
        self.box_fido.setVisible(self.r_fido.isChecked())
        self.adjustSize()

    def _controlla(self):
        if self.r_pw.isChecked():
            if len(self.pw1.text()) < 8:
                return self.errore.setText(_("The password must have at least 8 characters."))
            if self.pw1.text() != self.pw2.text():
                return self.errore.setText(_("The two passwords do not match."))
        else:
            if not self.chiavi.currentData():
                return self.errore.setText(_("Choose the key from the list (if it is not there, connect it and press ↻)."))
            if len(self.pin.text()) < 4:
                return self.errore.setText(_("Type the key FIDO2 PIN (at least 4 characters)."))
        self.accept()

    def valori(self):
        fido = self.r_fido.isChecked()
        return {"metodo": "fido2" if fido else "password", "password": None if fido else self.pw1.text(),
                "pin": self.pin.text() if fido else None, "dispositivo": self.chiavi.currentData() if fido else None,
                "nascosto": self.ck_nascosto.isVisible() and self.ck_nascosto.isChecked()}


class DialogoChiaveRecupero(QDialog):
    """La chiave di recupero, mostrata una volta sola: si chiude solo dopo aver confermato di averla scritta."""

    def __init__(self, parent, chiave, nome):
        super().__init__(parent)
        self.setWindowTitle(_("Recovery key"))
        self.setMinimumWidth(800)
        v = QVBoxLayout(self)
        v.addWidget(_s(_("Recovery key · {nome}").format(nome=nome)))
        if not chiave:
            v.addWidget(_e(_("gocryptfs did not show the recovery key: without a password or security key it cannot be reopened."), "errore", True))
        else:
            v.addWidget(_e(_("Write it on paper and keep it in a safe place. It opens even if you forget the password or lose the "
                             "security key. <b>It will not be shown again.</b> Anyone who has it can read everything: do not save "
                             "it in a plain text file."), None, True))
            gruppi = chiave.split("-")
            t = _e("-".join(gruppi[:4]) + "-<br>" + "-".join(gruppi[4:]), "grande")
            t.setStyleSheet("font-family: monospace; padding: 14px;")
            v.addWidget(t)
            v.addLayout(_r(_b(_("⧉ Copy"), None, lambda: QGuiApplication.clipboard().setText(chiave),
                              _("Copy to clipboard (to print it or save it in a password manager)"))))
        self.ck = QCheckBox(_("I wrote down the recovery key in a safe place"))
        v.addWidget(self.ck)
        self.b_ok = _b(_("Close"), "primario", self.accept)
        self.b_ok.setEnabled(not chiave)
        self.ck.toggled.connect(self.b_ok.setEnabled)
        v.addLayout(_r(None, self.b_ok))

    def reject(self):
        if self.b_ok.isEnabled():
            super().reject()


class DialogoSblocca(QDialog):
    """Password, oppure PIN della chiave di sicurezza, oppure chiave di recupero."""

    def __init__(self, parent, nome, prot):
        super().__init__(parent)
        self.metodo = prot.get("metodo", "password")
        self.setWindowTitle(_("Protected"))
        self.setMinimumWidth(700)
        v = QVBoxLayout(self)
        v.addWidget(_s(f"🔒 {nome}"))
        fido = self.metodo == "fido2"
        senza_chiave = fido and not caveau.fido2_possibile()
        v.addWidget(_e((_("It is encrypted.") + " ") + (
            _("It is protected with a security key, which cannot be used on Windows: it opens with the recovery "
              "key.") if senza_chiave else
            _("Choose the security key you used to protect it, enter its PIN, and press «Open»: then touch it when "
              "it flashes.")
            if fido else _("Enter the password to open it.")), None, True))
        self.chiavi = QComboBox()
        self.b_cerca = _b("↻", None, lambda: elenca_chiavi(self.chiavi), _("Search for connected keys again"))
        self.box_chiavi = QWidget()
        g = QGridLayout(self.box_chiavi)
        g.setContentsMargins(0, 0, 0, 0)
        g.addWidget(_e(_("Key")), 0, 0)
        g.addWidget(self.chiavi, 0, 1)
        g.addWidget(self.b_cerca, 0, 2)
        g.setColumnStretch(1, 1)
        v.addWidget(self.box_chiavi)
        self.box_chiavi.setVisible(fido and not senza_chiave)
        if fido and not senza_chiave:
            elenca_chiavi(self.chiavi)
        self.segreto = campo_segreto(_("Key PIN") if fido else _("password"))
        v.addLayout(_r(_e("PIN" if fido else _("Password")), self.segreto, stretch_fine=False))
        self.ck_rec = QCheckBox(_("I lost the key or the PIN: use the recovery key") if fido else
                                _("I lost the password: use the recovery key"))
        v.addWidget(self.ck_rec)
        self.recupero = QLineEdit()
        self.recupero.setPlaceholderText(_("xxxxxxxx-xxxxxxxx-… (64 digits)"))
        self.recupero.setVisible(False)
        v.addWidget(self.recupero)
        self.ck_rec.toggled.connect(lambda on: (self.recupero.setVisible(on), self.segreto.setEnabled(not on),
                                           self.box_chiavi.setEnabled(not on)))
        self.errore = _e("", "errore", True)
        v.addWidget(self.errore)
        if senza_chiave:
            self.ck_rec.setChecked(True)
            self.ck_rec.setEnabled(False)
        bb = QDialogButtonBox()
        bb.addButton(_b(_("🔓 Open"), "primario"), QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(_b(_("Cancel")), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self._controlla)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        (self.recupero if senza_chiave else self.segreto).setFocus()

    def _controlla(self):
        if self.metodo == "fido2" and not self.ck_rec.isChecked():
            if not self.chiavi.currentData():
                return self.errore.setText(_("Choose the key from the list (if it is not there, connect it and press ↻)."))
            if len(self.segreto.text()) < 4:
                return self.errore.setText(_("Enter the PIN of the chosen key (at least 4 characters)."))
        self.accept()

    def valori(self):
        if self.ck_rec.isChecked():
            return {"recupero": self.recupero.text().strip()}
        if self.metodo == "fido2":
            return {"pin": self.segreto.text(), "dispositivo": self.chiavi.currentData()}
        return {"password": self.segreto.text()}


def sblocca(parent, custode, nome):
    """Chiede password / PIN / chiave di recupero finché non apre (o l'utente annulla). True se aperta."""
    prot = custode.protezione(nome) or {}
    while True:
        d = DialogoSblocca(parent, nome, prot)
        if d.exec() != QDialog.DialogCode.Accepted:
            return False
        val = d.valori()
        try:
            DialogoAttesa(parent, _("Opening"), lambda w: custode.sblocca(
                nome, avviso=lambda t: w.evento.emit("testo", t), **val), fermabile=False).esegui()
        except caveau.Errore as e:
            _m(parent, str(e), True)
            continue
        if val.get("recupero"):
            _m(parent, (_("Opened with the recovery key. Set a new password or key immediately from «🔒 Protected»") + " ")
                       + (_("(«Change method or key»).") if caveau.fido2_possibile() else _("(«New recovery key…»).")))
        return True


def apri_nascosta(parent, custode):
    """Chiede il nome esatto di un elemento nascosto e lo apre. Ritorna il nome o None."""
    nome, ok = QInputDialog.getText(parent, _("Open hidden"), _("Exact name:"), QLineEdit.EchoMode.Password)
    if not ok or not nome:
        return None
    if not custode.protezione(nome):
        _m(parent, _("Nothing hidden with this name."), True)
        return None
    if custode.aperto(nome) or sblocca(parent, custode, nome):
        return nome
    return None


class DialogoProtetti(QDialog):
    """Stato della protezione di un elemento e le azioni: proteggi, blocca, cambia password o metodo,
    nascondi/mostra, togli la protezione.

    occupato(): True se non si può (lavoro in corso); rilascia(): l'app smette di usare la cartella;
    riapri(nome): l'app riapre l'elemento (aperto); chiudi(): l'app lo chiude (e lo blocca)."""

    def __init__(self, parent, custode, nome, occupato=None, rilascia=None, riapri=None,
                 chiudi=None, nota_proteggi=""):
        super().__init__(parent)
        self.c, self.nome = custode, nome
        self.occupato = occupato or (lambda: False)
        self.rilascia, self.riapri, self.chiudi = rilascia or (lambda: None), riapri, chiudi
        self.setWindowTitle(_("Protected"))
        self.setMinimumWidth(820)
        v = QVBoxLayout(self)
        v.addWidget(_s(_("Protected · {nome}").format(nome=nome)))
        manca = caveau.disponibile()
        prot = custode.protezione(nome)
        if prot:
            metodo = _("security key (FIDO2) + PIN") if prot.get("metodo") == "fido2" else _("password")
            v.addWidget(_e(_("● protected with {metodo}. It is open now (readable only in memory, by you): it closes again when "
                             "you close the program, open another one or press «Lock now».").format(metodo=metodo), None, True))
            v.addLayout(_r(_e(_("Encrypted vault")), campo_percorso(prot.get("cifrato")), stretch_fine=False))
            v.addLayout(_r(_b(_("🔒 Lock now"), "primario", self.blocca, _("Closes it and makes it unreadable")),
                           _b(_("Change password"), None, self.cambia_password) if prot.get("metodo") == "password" else None,
                           _b(_("Change method or key…"), None, self.cambia_metodo,
                              _("From password to security key (or vice versa), or another key"))
                           if caveau.fido2_possibile() else
                           _b(_("New recovery key…"), None, self.cambia_metodo,
                              _("Recreates the vault with a new password and a new recovery key"))))
            if prot.get("nascosto"):
                v.addWidget(_e(_("● hidden: does not appear in the list; reopen it with «Open hidden…» by typing the exact name."), None, True))
                v.addLayout(_r(_b(_("Show in list"), None, self.mostra)))
            else:
                v.addLayout(_r(_b(_("🙈 Hide from list and close"), None, self.nascondi,
                                  _("No longer appears in the list: the exact name is required to reopen it"))))
        else:
            v.addWidget(_e((_("By protecting it, everything in its folder goes into an encrypted folder (the vault, AES-256): "
                             "without a password or security key, it is unreadable.") + " ")
                           + nota_proteggi, None, True))
            v.addLayout(_r(_e(_("Vault folder")), campo_percorso(custode.cifrati() / nome), stretch_fine=False))
            if manca:
                v.addWidget(_e(manca, "errore", True))
            b = _b(_("🔒 Protect…"), "primario", self.proteggi)
            b.setEnabled(not manca)
            dokan = None
            if caveau.WINDOWS and not caveau.dokan_installato() and caveau.installatore_dokan():
                dokan = _b(_("Install Dokany…"), None, self.installa_dokan,
                           _("The driver required to open protected folders (requests administrator permission)"))
            v.addLayout(_r(b, dokan))
        v.addLayout(_r(_b(_("Unprotect…"), "pericolo", self.togli) if prot else None, None,
                       _b(_("Close"), None, self.reject)))

    def installa_dokan(self):
        try:
            DialogoAttesa(self, _("Installing Dokany"), lambda w: caveau.installa_dokan(), fermabile=False).esegui()
        except caveau.Errore as e:
            return _m(self, str(e), True)
        _m(self, _("Dokany installed: you can now protect."))
        self.accept()

    def _no(self):
        if self.occupato():
            _m(self, _("Please wait for the current operation to finish."), True)
            return True
        return False

    def proteggi(self):
        if self._no():
            return
        d = DialogoSegreto(self, _("Protect"), _("Choose how to open it from now on."), nascondi=True)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        val = d.valori()
        self.rilascia()
        try:
            _mp, chiave = DialogoAttesa(self, _("Protecting"), lambda w: self.c.proteggi(
                self.nome, val["metodo"], val["password"], val["pin"], val["dispositivo"], val["nascosto"],
                **_con_avanzamento(w))).esegui()
        except caveau.Errore as e:
            self.riapri and self.riapri(self.nome)
            return _m(self, _("Not protected, nothing has changed:\n{e}").format(e=e), True)
        DialogoChiaveRecupero(self, chiave, self.nome).exec()
        self.riapri and self.riapri(self.nome)
        self.accept()

    def blocca(self):
        if self._no():
            return
        self.chiudi and self.chiudi()
        self.accept()

    def cambia_password(self):
        vecchia, ok = QInputDialog.getText(self, _("Change password"), _("Current password:"), QLineEdit.EchoMode.Password)
        if not ok:
            return
        d = DialogoSegreto(self, _("New password"), "", solo_password=True)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.c.cambia_password(self.nome, vecchia, d.valori()["password"])
        except caveau.Errore as e:
            return _m(self, str(e), True)
        _m(self, _("Password changed. The recovery key remains the same."))

    def cambia_metodo(self):
        if self._no():
            return
        prot = self.c.protezione(self.nome) or {}
        d = DialogoSegreto(self, _("Change method or key") if caveau.fido2_possibile() else _("Recreate vault"),
                           _("The vault will be recreated with the new method (everything is copied, then swapped): you will "
                             "receive a NEW recovery key, and the old one will no longer work."),
                           metodo="password" if prot.get("metodo") == "fido2" else "fido2")
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        val = d.valori()
        self.rilascia()
        try:
            chiave = DialogoAttesa(self, _("Recreating vault"), lambda w: self.c.cambia_metodo(
                self.nome, val["metodo"], val["password"], val["pin"], val["dispositivo"],
                **_con_avanzamento(w))).esegui()
        except caveau.Errore as e:
            if self.c.aperto(self.nome):
                self.riapri and self.riapri(self.nome)
            else:
                self.chiudi and self.chiudi()
            return _m(self, _("Method not changed:\n{e}").format(e=e), True)
        DialogoChiaveRecupero(self, chiave, self.nome).exec()
        self.riapri and self.riapri(self.nome)
        self.accept()

    def nascondi(self):
        if self._no():
            return
        if not _si(self, _("Hide"), _("«{nome}» will disappear from the list and close. To reopen it: «Open hidden…» and the EXACT name "
                                       "(including uppercase letters), then password or key.\n\nIf you forget the name, the program will no "
                                       "longer find it. Continue?").format(nome=self.nome)):
            return
        self.rilascia()
        self.chiudi and self.chiudi()
        try:
            self.c.nascondi(self.nome)
        except caveau.Errore as e:
            return _m(self, str(e), True)
        self.accept()

    def mostra(self):
        self.c.mostra(self.nome)
        _m(self, _("Back in the list."))
        self.accept()

    def togli(self):
        if self._no():
            return
        if not _si(self, _("Unprotect"), _("It will return unencrypted to its folder, and the encrypted vault will be deleted. Continue?")):
            return
        self.rilascia()
        try:
            DialogoAttesa(self, _("Unprotecting"), lambda w: self.c.togli(
                self.nome, avanzamento=lambda f, n, nome: w.evento.emit("avanza", (f, n, nome)),
                fermati=w.stop.is_set)).esegui()
        except caveau.Errore as e:
            self.riapri and self.riapri(self.nome)
            return _m(self, _("Protection not removed, nothing has changed:\n{e}").format(e=e), True)
        self.riapri and self.riapri(self.nome)
        _m(self, _("Back in the clear."))
        self.accept()


def mostra_errore_qt(parent, e):
    """Per i programmi che vogliono un messaggio semplice."""
    _m(parent, str(e), True)


__all__ = ["usa", "DialogoAttesa", "DialogoSegreto", "DialogoChiaveRecupero", "DialogoSblocca", "DialogoProtetti",
           "sblocca", "apri_nascosta", "campo_segreto", "campo_percorso", "Qt"]
