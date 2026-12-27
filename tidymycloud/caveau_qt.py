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
        self.b_ferma = _b("Ferma", "pericolo", self._ferma, "Si ferma senza cambiare niente")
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
            self.testo.setText(f"copio e controllo {nome}  ·  {caveau.human(fatti)} di {caveau.human(totale)}")

    def _ferma(self):
        self.w.stop.set()
        self.b_ferma.setEnabled(False)
        self.testo.setText("mi fermo…")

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
    elenco.addItem("scegli la chiave…" if chiavi else "nessuna chiave collegata: collegala e premi ↻", "")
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
        self.r_pw = QRadioButton("Password")
        self.r_fido = QRadioButton("Chiave di sicurezza (YubiKey, Token2…: tocco + PIN)")
        for i, r in enumerate((self.r_pw, self.r_fido)):
            self.gr.addButton(r, i)
            v.addWidget(r)
            r.setVisible(not solo_password)
        self.box_pw = QWidget()
        g = QGridLayout(self.box_pw)
        g.setContentsMargins(24, 2, 0, 6)
        self.pw1, self.pw2 = campo_segreto("almeno 8 caratteri"), campo_segreto("ripeti la password")
        g.addWidget(_e("Password"), 0, 0)
        g.addWidget(self.pw1, 0, 1)
        g.addWidget(_e("Ripeti"), 1, 0)
        g.addWidget(self.pw2, 1, 1)
        v.addWidget(self.box_pw)
        self.box_fido = QWidget()
        g = QGridLayout(self.box_fido)
        g.setContentsMargins(24, 2, 0, 6)
        self.chiavi = QComboBox()
        g.addWidget(_e("Chiave"), 0, 0)
        g.addWidget(self.chiavi, 0, 1)
        g.addWidget(_b("↻", None, self.cerca_chiavi, "Cerca di nuovo le chiavi collegate"), 0, 2)
        self.pin = campo_segreto("PIN FIDO2 della chiave")
        g.addWidget(_e("PIN"), 1, 0)
        g.addWidget(self.pin, 1, 1)
        g.addWidget(_e("Serve il PIN FIDO2 della chiave (si imposta con Yubico Authenticator o l'app di Token2). "
                       "Dopo «OK» tocca la chiave quando lampeggia, anche più volte. Per aprire serviranno la "
                       "chiave e il suo PIN.", "nota", True), 2, 0, 1, 3)
        g.setColumnStretch(1, 1)
        v.addWidget(self.box_fido)
        self.ck_nascosto = QCheckBox("Nascondi dall'elenco (si riapre con «Apri nascosta…» scrivendo il nome esatto)")
        self.ck_nascosto.setVisible(nascondi)
        v.addWidget(self.ck_nascosto)
        self.errore = _e("", "errore", True)
        v.addWidget(self.errore)
        bb = QDialogButtonBox()
        bb.addButton(_b("OK", "primario"), QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(_b("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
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
                return self.errore.setText("La password deve avere almeno 8 caratteri.")
            if self.pw1.text() != self.pw2.text():
                return self.errore.setText("Le due password non sono uguali.")
        else:
            if not self.chiavi.currentData():
                return self.errore.setText("Scegli la chiave dall'elenco (se non c'è, collegala e premi ↻).")
            if len(self.pin.text()) < 4:
                return self.errore.setText("Scrivi il PIN FIDO2 della chiave (almeno 4 caratteri).")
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
        self.setWindowTitle("Chiave di recupero")
        self.setMinimumWidth(800)
        v = QVBoxLayout(self)
        v.addWidget(_s(f"Chiave di recupero · {nome}"))
        if not chiave:
            v.addWidget(_e("gocryptfs non ha mostrato la chiave di recupero: senza password o chiave di sicurezza "
                           "non si potrà riaprire.", "errore", True))
        else:
            v.addWidget(_e("Scrivila su carta e tienila in un posto sicuro. Apre anche se dimentichi la password o "
                           "perdi la chiave di sicurezza. <b>Non verrà mostrata di nuovo.</b> Chi la possiede può "
                           "leggere tutto: non salvarla in un file in chiaro.", None, True))
            gruppi = chiave.split("-")
            t = _e("-".join(gruppi[:4]) + "-<br>" + "-".join(gruppi[4:]), "grande")
            t.setStyleSheet("font-family: monospace; padding: 14px;")
            v.addWidget(t)
            v.addLayout(_r(_b("⧉ Copia", None, lambda: QGuiApplication.clipboard().setText(chiave),
                              "Copia negli appunti (per stamparla o metterla in un gestore di password)")))
        self.ck = QCheckBox("Ho scritto la chiave di recupero in un posto sicuro")
        v.addWidget(self.ck)
        self.b_ok = _b("Chiudi", "primario", self.accept)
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
        self.setWindowTitle("Protetta")
        self.setMinimumWidth(700)
        v = QVBoxLayout(self)
        v.addWidget(_s(f"🔒 {nome}"))
        fido = self.metodo == "fido2"
        senza_chiave = fido and not caveau.fido2_possibile()
        v.addWidget(_e("È cifrata. " + (
            "È protetta con una chiave di sicurezza, che su Windows non si può usare: si apre con la chiave di "
            "recupero." if senza_chiave else
            "Scegli la chiave di sicurezza con cui l'hai protetta, scrivi il suo PIN e premi «Apri»: poi toccala "
            "quando lampeggia."
            if fido else "Scrivi la password per aprirla."), None, True))
        self.chiavi = QComboBox()
        self.b_cerca = _b("↻", None, lambda: elenca_chiavi(self.chiavi), "Cerca di nuovo le chiavi collegate")
        self.box_chiavi = QWidget()
        g = QGridLayout(self.box_chiavi)
        g.setContentsMargins(0, 0, 0, 0)
        g.addWidget(_e("Chiave"), 0, 0)
        g.addWidget(self.chiavi, 0, 1)
        g.addWidget(self.b_cerca, 0, 2)
        g.setColumnStretch(1, 1)
        v.addWidget(self.box_chiavi)
        self.box_chiavi.setVisible(fido and not senza_chiave)
        if fido and not senza_chiave:
            elenca_chiavi(self.chiavi)
        self.segreto = campo_segreto("PIN della chiave" if fido else "password")
        v.addLayout(_r(_e("PIN" if fido else "Password"), self.segreto, stretch_fine=False))
        self.ck_rec = QCheckBox("Ho perso la " + ("chiave o il PIN" if fido else "password") + ": uso la chiave di recupero")
        v.addWidget(self.ck_rec)
        self.recupero = QLineEdit()
        self.recupero.setPlaceholderText("xxxxxxxx-xxxxxxxx-… (64 cifre)")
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
        bb.addButton(_b("🔓 Apri", "primario"), QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(_b("Annulla"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self._controlla)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        (self.recupero if senza_chiave else self.segreto).setFocus()

    def _controlla(self):
        if self.metodo == "fido2" and not self.ck_rec.isChecked():
            if not self.chiavi.currentData():
                return self.errore.setText("Scegli la chiave dall'elenco (se non c'è, collegala e premi ↻).")
            if len(self.segreto.text()) < 4:
                return self.errore.setText("Scrivi il PIN della chiave scelta (almeno 4 caratteri).")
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
            DialogoAttesa(parent, "Apro", lambda w: custode.sblocca(
                nome, avviso=lambda t: w.evento.emit("testo", t), **val), fermabile=False).esegui()
        except caveau.Errore as e:
            _m(parent, str(e), True)
            continue
        if val.get("recupero"):
            _m(parent, "Aperta con la chiave di recupero. Imposta subito una nuova password o chiave da «🔒 Protetti» "
                       + ("(«Cambia metodo o chiave»)." if caveau.fido2_possibile() else "(«Nuova chiave di recupero…»)."))
        return True


def apri_nascosta(parent, custode, cosa="sessione"):
    """Chiede il nome esatto di un elemento nascosto e lo apre. Ritorna il nome o None."""
    nome, ok = QInputDialog.getText(parent, "Apri nascosta", f"Nome esatto della {cosa}:", QLineEdit.EchoMode.Password)
    if not ok or not nome:
        return None
    if not custode.protezione(nome):
        _m(parent, f"Nessuna {cosa} nascosta con questo nome.", True)
        return None
    if custode.aperto(nome) or sblocca(parent, custode, nome):
        return nome
    return None


class DialogoProtetti(QDialog):
    """Stato della protezione di un elemento e le azioni: proteggi, blocca, cambia password o metodo,
    nascondi/mostra, togli la protezione.

    occupato(): True se non si può (lavoro in corso); rilascia(): l'app smette di usare la cartella;
    riapri(nome): l'app riapre l'elemento (aperto); chiudi(): l'app lo chiude (e lo blocca)."""

    def __init__(self, parent, custode, nome, cosa="sessione", occupato=None, rilascia=None, riapri=None,
                 chiudi=None, nota_proteggi=""):
        super().__init__(parent)
        self.c, self.nome, self.cosa = custode, nome, cosa
        self.occupato = occupato or (lambda: False)
        self.rilascia, self.riapri, self.chiudi = rilascia or (lambda: None), riapri, chiudi
        self.setWindowTitle("Protetti")
        self.setMinimumWidth(820)
        v = QVBoxLayout(self)
        v.addWidget(_s(f"Protetti · {nome}"))
        manca = caveau.disponibile()
        prot = custode.protezione(nome)
        if prot:
            metodo = "chiave di sicurezza (FIDO2) + PIN" if prot.get("metodo") == "fido2" else "password"
            v.addWidget(_e(f"● protetta con {metodo}. Ora è aperta (in chiaro solo in memoria, per te): si richiude "
                           f"chiudendo il programma, aprendo un'altra {cosa} o con «Blocca ora».", None, True))
            v.addLayout(_r(_e("Caveau cifrato"), campo_percorso(prot.get("cifrato")), stretch_fine=False))
            v.addLayout(_r(_b("🔒 Blocca ora", "primario", self.blocca, "La chiude e la rende illeggibile"),
                           _b("Cambia password", None, self.cambia_password) if prot.get("metodo") == "password" else None,
                           _b("Cambia metodo o chiave…", None, self.cambia_metodo,
                              "Da password a chiave di sicurezza (o viceversa), o un'altra chiave")
                           if caveau.fido2_possibile() else
                           _b("Nuova chiave di recupero…", None, self.cambia_metodo,
                              "Rifà il caveau con una nuova password e una nuova chiave di recupero")))
            if prot.get("nascosto"):
                v.addWidget(_e("● nascosta: non compare nell'elenco; si riapre con «Apri nascosta…» scrivendo il "
                               "nome esatto.", None, True))
                v.addLayout(_r(_b("Mostra nell'elenco", None, self.mostra)))
            else:
                v.addLayout(_r(_b("🙈 Nascondi dall'elenco e chiudi", None, self.nascondi,
                                  "Non compare più nell'elenco: per riaprirla serve il nome esatto")))
        else:
            v.addWidget(_e("Proteggendola, tutto quello che c'è nella sua cartella finisce in una cartella cifrata "
                           "(il caveau, AES-256): senza password o chiave di sicurezza è illeggibile. "
                           + nota_proteggi, None, True))
            v.addLayout(_r(_e("Cartella del caveau"), campo_percorso(custode.cifrati() / nome), stretch_fine=False))
            if manca:
                v.addWidget(_e(manca, "errore", True))
            b = _b("🔒 Proteggi…", "primario", self.proteggi)
            b.setEnabled(not manca)
            dokan = None
            if caveau.WINDOWS and not caveau.dokan_installato() and caveau.installatore_dokan():
                dokan = _b("Installa Dokany…", None, self.installa_dokan,
                           "Il driver che serve per aprire le cartelle protette (chiede il permesso di amministratore)")
            v.addLayout(_r(b, dokan))
        v.addLayout(_r(_b("Togli protezione…", "pericolo", self.togli) if prot else None, None,
                       _b("Chiudi", None, self.reject)))

    def installa_dokan(self):
        try:
            DialogoAttesa(self, "Installo Dokany", lambda w: caveau.installa_dokan(), fermabile=False).esegui()
        except caveau.Errore as e:
            return _m(self, str(e), True)
        _m(self, "Dokany installato: ora si può proteggere.")
        self.accept()

    def _no(self):
        if self.occupato():
            _m(self, "Attendi la fine dell'operazione in corso.", True)
            return True
        return False

    def proteggi(self):
        if self._no():
            return
        d = DialogoSegreto(self, "Proteggi", "Scegli come aprirla d'ora in poi.", nascondi=True)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        val = d.valori()
        self.rilascia()
        try:
            _mp, chiave = DialogoAttesa(self, "Proteggo", lambda w: self.c.proteggi(
                self.nome, val["metodo"], val["password"], val["pin"], val["dispositivo"], val["nascosto"],
                **_con_avanzamento(w))).esegui()
        except caveau.Errore as e:
            self.riapri and self.riapri(self.nome)
            return _m(self, f"Non protetta, niente è cambiato:\n{e}", True)
        DialogoChiaveRecupero(self, chiave, self.nome).exec()
        self.riapri and self.riapri(self.nome)
        self.accept()

    def blocca(self):
        if self._no():
            return
        self.chiudi and self.chiudi()
        self.accept()

    def cambia_password(self):
        vecchia, ok = QInputDialog.getText(self, "Cambia password", "Password attuale:", QLineEdit.EchoMode.Password)
        if not ok:
            return
        d = DialogoSegreto(self, "Nuova password", "", solo_password=True)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.c.cambia_password(self.nome, vecchia, d.valori()["password"])
        except caveau.Errore as e:
            return _m(self, str(e), True)
        _m(self, "Password cambiata. La chiave di recupero resta la stessa.")

    def cambia_metodo(self):
        if self._no():
            return
        prot = self.c.protezione(self.nome) or {}
        d = DialogoSegreto(self, "Cambia metodo o chiave" if caveau.fido2_possibile() else "Rifai il caveau",
                           "Il caveau viene rifatto con il nuovo metodo (copia di tutto, "
                           "poi scambio): riceverai una NUOVA chiave di recupero, la vecchia non varrà più.",
                           metodo="password" if prot.get("metodo") == "fido2" else "fido2")
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        val = d.valori()
        self.rilascia()
        try:
            chiave = DialogoAttesa(self, "Rifaccio il caveau", lambda w: self.c.cambia_metodo(
                self.nome, val["metodo"], val["password"], val["pin"], val["dispositivo"],
                **_con_avanzamento(w))).esegui()
        except caveau.Errore as e:
            if self.c.aperto(self.nome):
                self.riapri and self.riapri(self.nome)
            else:
                self.chiudi and self.chiudi()
            return _m(self, f"Metodo non cambiato:\n{e}", True)
        DialogoChiaveRecupero(self, chiave, self.nome).exec()
        self.riapri and self.riapri(self.nome)
        self.accept()

    def nascondi(self):
        if self._no():
            return
        if not _si(self, "Nascondi", f"«{self.nome}» sparisce dall'elenco e si chiude. Per riaprirla: «Apri nascosta…» "
                   "e il nome ESATTO (maiuscole comprese), poi password o chiave.\n\nSe dimentichi il nome, il "
                   "programma non la ritrova più. Continuare?"):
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
        _m(self, "Di nuovo nell'elenco.")
        self.accept()

    def togli(self):
        if self._no():
            return
        if not _si(self, "Togli protezione", "Torna in chiaro nella sua cartella e il caveau cifrato viene cancellato. "
                   "Continuare?"):
            return
        self.rilascia()
        try:
            DialogoAttesa(self, "Tolgo la protezione", lambda w: self.c.togli(
                self.nome, avanzamento=lambda f, n, nome: w.evento.emit("avanza", (f, n, nome)),
                fermati=w.stop.is_set)).esegui()
        except caveau.Errore as e:
            self.riapri and self.riapri(self.nome)
            return _m(self, f"Protezione non tolta, niente è cambiato:\n{e}", True)
        self.riapri and self.riapri(self.nome)
        _m(self, "Di nuovo in chiaro.")
        self.accept()


def mostra_errore_qt(parent, e):
    """Per i programmi che vogliono un messaggio semplice."""
    _m(parent, str(e), True)


__all__ = ["usa", "DialogoAttesa", "DialogoSegreto", "DialogoChiaveRecupero", "DialogoSblocca", "DialogoProtetti",
           "sblocca", "apri_nascosta", "campo_segreto", "campo_percorso", "Qt"]
