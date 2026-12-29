"""Tidy My Cloud da terminale: comandi singoli e menu interattivo.

  tidy-my-cloud                     menu interattivo
  tidy-my-cloud gui                 apre la finestra grafica
  tidy-my-cloud nuova NOME REMOTE   crea una sessione (es. nuova pulizia OneDrive:)
  tidy-my-cloud scansiona | analizza | ia | importa FILE | piano | esegui [--davvero]
"""

import argparse
import atexit
import getpass
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import core, lingua, sistema
from .lingua import _
from .core import Errore, Sessione, human

# palette dello splash di audio-guida-generate
YEL, CYA, MAG, RED, GRN = "252;238;9", "0;240;255", "255;0;168", "255;51;85", "57;255;20"
GREY = "100;112;140"
TTY = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def c(rgb, t, bold=False):
    if not TTY:
        return t
    return f"\033[{'1;' if bold else ''}38;2;{rgb}m{t}\033[0m"


def titolo(t):
    print("\n" + c(YEL, "▌", True) + c(YEL, f" {t.upper()} ", True) + c(GREY, "─" * max(4, 60 - len(t))))


def domanda_si_no(testo):
    """Domanda con risposta breve: y, o la lettera della lingua del programma. Invio = no."""
    si = {"it": "s", "es": "s", "pt": "s", "fr": "o", "de": "j"}.get(lingua.testi().code, "y")
    return input(f"{testo} [{si}/N] ").strip().lower() in (si, "y")


def ok(t):
    print(c(GRN, "✔ ") + t)


def avviso(t):
    print(c(YEL, "▲ ") + t)


def errore(t):
    print(c(RED, "✖ ") + t, file=sys.stderr)


BANNER = r"""
████████╗██╗██████╗ ██╗   ██╗
╚══██╔══╝██║██╔══██╗╚██╗ ██╔╝
   ██║   ██║██║  ██║ ╚████╔╝
   ██║   ██║██║  ██║  ╚██╔╝
   ██║   ██║██████╔╝   ██║
   ╚═╝   ╚═╝╚═════╝    ╚═╝"""


def banner():
    righe = BANNER.strip("\n").splitlines()
    for i, r in enumerate(righe):
        print(c(YEL if i < 3 else MAG, r, True))
    print(c(CYA, "   MY CLOUD //  ") + c(GREY, _("duplicates · structure · minimal ai   v{VERSIONE}").format(VERSIONE=core.VERSIONE)))


# ------------------------------------------------------------------ sessione

_SBLOCCATE: list = []


@atexit.register
def _richiudi():
    """Le sessioni protette aperte dal terminale si richiudono all'uscita."""
    for n in _SBLOCCATE:
        core.CUSTODE.blocca(n)


def sblocca(nome):
    """Chiede password o PIN e apre la sessione protetta «nome»."""
    if not sys.stdin.isatty():
        raise Errore(_("The session «{nome}» is protected: open it from the window or a terminal.").format(nome=nome))
    prot = core.CUSTODE.protezione(nome) or {}
    print(c(YEL, _("🔒 The session «{nome}» is protected").format(nome=nome)))
    if prot.get("metodo") == "fido2":
        val = {"dispositivo": core.caveau.scegli_chiave_terminale(),
               "pin": getpass.getpass(_("PIN of the chosen key (then touch it when it flashes):") + " ")}
    else:
        val = {"password": getpass.getpass(_("Password:") + " ")}
    core.CUSTODE.sblocca(nome, avviso=print, **val)
    _SBLOCCATE.append(nome)
    return Sessione.apri(nome)


def apri_sessione(nome=None):
    try:
        return Sessione.apri(nome) if nome else Sessione.ultima()
    except core.Bloccato as e:
        return sblocca(e.nome)


def sessione_corrente(a, obbligatoria=True):
    try:
        s = apri_sessione(a.sessione)
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    if s is None and obbligatoria:
        errore(_("No session: create one with  tidy-my-cloud nuova NAME REMOTE:"))
        sys.exit(1)
    return s


def stato(s):
    inv = s.d.get("inventario")
    print(c(GREY, _("session") + " ") + c(CYA, s.nome, True) + c(GREY, "  remote ") + c(CYA, s.remote))
    if inv:
        eta = s.eta_inventario_giorni()
        e = (" " + _("({eta} days ago)").format(eta=eta)) if eta else ""
        print(c(GREY, _("inventory") + " ") + _("{n} files, {spazio}").format(n=inv["file"], spazio=human(inv["byte"])) + e)
    else:
        print(c(GREY, _("inventory") + " ") + c(MAG, _("not done yet")))
    if s.inv.exists():
        a = s.analisi()
        print(c(GREY, _("duplicates") + " ") + _("{gruppi} groups, {YEL} recoverable").format(gruppi=len(a.gruppi), YEL=c(YEL, human(a.recuperabile))))
    print(c(GREY, _("rules") + " ") + f"{len(s.d['regole'])}   " + c(GREY, (_("AI response") + " ")) +
          (c(GRN, _("present")) if s.inv.exists() and s.risposta_salvata() else c(GREY, _("none"))))
    ex = s.d.get("esecuzione")
    if ex:
        interrotta = not ex.get("abbandonata") and not ex.get("finita")
        st = _("abandoned") if ex.get("abbandonata") else _("completed") if ex.get("finita") else _("INTERRUPTED")
        print(c(GREY, _("run") + " ") + c(MAG if interrotta else GRN, st) +
              ("  " + _("{fatti}/{ops} operations").format(fatti=len(ex['fatti']), ops=len(ex['ops']))))


# ------------------------------------------------------------------ comandi

def cmd_sessioni(a):
    titolo(_("sessions"))
    ult = core.ULTIMA.read_text(encoding="utf-8").strip() if core.ULTIMA.exists() else ""
    for x in Sessione.elenco():
        seg = c(YEL, "▶ ") if x["nome"] == ult else "  "
        print(f"{seg}{c(CYA, x['nome'], True)}  {x['remote']}  {c(GREY, x['aggiornata'][:16].replace('T', ' '))}"
              + (c(GREY, "  " + _("(open)")) if x.get("aperta") else ""))
    print(c(GREY, _("folder: {cartella}").format(cartella=core.SESSIONI)))


def cmd_annulla(a):
    s = sessione_corrente(a)
    if not s.locale:
        errore(_("For a cloud, use the script {s}").format(s=core.nome_script_annulla(s)))
        sys.exit(1)
    if not core.ha_scritto_si(input(_("Move every file back to where it was? Type {si}: ").format(si=core.SI))):
        errore(_("canceled"))
        return
    try:
        rimessi, problemi = core.annulla_spostamenti(s)
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    (avviso if problemi else ok)(_("{rimessi} files put back, {problemi} issues. Run the scan again.").format(rimessi=rimessi, problemi=problemi))


def cmd_aggiorna(a):
    titolo(_("updates"))
    try:
        info = core.controlla_aggiornamenti()
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    if not info["disponibile"]:
        ok(_("Tidy My Cloud is up to date ({installata})").format(installata=info['installata']))
        return
    print(_("Version {ultima} is available (installed: {installata}):").format(ultima=info['ultima'], installata=info['installata']))
    for n in info["novita"]:
        print("    " + n)
    if a.controlla:
        return
    if core.sistema.CONGELATO:
        try:
            setup = core.scarica_installatore()
        except Errore as e:
            errore(str(e))
            sys.exit(1)
        subprocess.Popen([str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"])
        ok(_("Installer started: Tidy My Cloud will close and reopen updated."))
        return
    try:
        print(core.installa_aggiornamento())
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    ok(_("Updated: if the window was open, close and reopen it."))


def cmd_cloud(a):
    titolo(_("clouds configured in rclone"))
    rem = core.elenco_remote()
    for r in rem:
        print(f"  {c(CYA, r['remote'], True)}  {c(GREY, core.NOMI_TIPO.get(r['tipo'], r['tipo']))}"
              + (f"  {c(GREY, (_('(root in Cloud-sync:') + ' ') + r['radice'] + ')')}" if r["radice"] else ""))
    if not rem:
        avviso(_("No cloud found (rclone config to add one)"))
    print(c(GREY, _("A PC folder works too, e.g.: tidy-my-cloud nuova doc-clean /home/me/Documents")))


def completa_hash(s):
    """Cartella del PC: confronta i file con la stessa dimensione (hash solo dove serve)."""
    if not s.locale:
        return
    t0 = time.time()

    def avanz(f, tot, b):
        print((_("\r{CYA} comparing files with the same size: {f}/{tot} · {b} read · {x} s").format(CYA=c(CYA, '◢◤'), f=f, tot=tot, b=human(b), x=int(time.time() - t0)) + "   "), end="", flush=True)
    try:
        n = s.completa_hash_locali(avanz)
    except KeyboardInterrupt:
        print()
        avviso(_("Comparison stopped: run 'scansiona --hash' again to complete it."))
        return
    print()
    ok(_("{n} files read to find duplicates").format(n=n) +
       ((" · " + _("{impronte_riprese} fingerprints retrieved from memory").format(impronte_riprese=s.impronte_riprese)) if getattr(s, "impronte_riprese", 0) else ""))


def cmd_nuova(a):
    try:
        s = Sessione.nuova(a.nome, a.remote)
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    ok(_("Session '{nome}' created on {remote}. Now: tidy-my-cloud scansiona").format(nome=s.nome, remote=s.remote))


def cmd_usa(a):
    try:
        s = apri_sessione(a.nome)
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    ok(_("active session: {nome}").format(nome=s.nome))


def cmd_blocca(a):
    """Richiude le sessioni protette aperte (anche quelle lasciate aperte dalla finestra)."""
    core.CUSTODE.blocca_tutti()
    ok(_("protected sessions closed"))


def cmd_scansiona(a):
    s = sessione_corrente(a)
    if getattr(a, "cartella", None):
        return scansiona_cartelle(s, a.cartella)
    if getattr(a, "recupera", False) or (s.scansione_recuperabile() and not a.rifai and not s.inv.exists()):
        if not s.scansione_recuperabile():
            errore(_("No complete scan to use: run it again with scansiona --rifai"))
            sys.exit(1)
        try:
            s.registra_inventario(s.scansione_parziale, _avvisi_scansione(s))
        except Errore as e:
            errore(str(e))
            sys.exit(1)
        ok(_("Used the already completed scan: {file} files").format(file=s.d['inventario']['file']))
        completa_hash(s)
        return
    if getattr(a, "hash", False):
        return completa_hash(s)
    if s.inv.exists() and not a.rifai:
        avviso(_("Inventory already present: using existing one (--rifai to redo it)"))
        return
    if s.locale:
        return scansiona_locale_cli(s)
    if not sistema.trova_rclone():
        errore(_("rclone not found"))
        sys.exit(1)
    titolo(_("scan"))
    print(c(GREY, _("read-only: rclone lists files with their hash without downloading them")))
    tmp = s.dir / "inventario.json.parziale"
    s.segna_scansione_finita(False)
    t0 = time.time()
    log_err = s.dir / "scansione-errori.log"
    with open(tmp, "w", encoding="utf-8") as out, open(log_err, "w", encoding="utf-8") as err:
        p = subprocess.Popen(core.comando_scansione(s.remote), stdout=out, stderr=err)
        try:
            while p.poll() is None:
                time.sleep(2)
                n = core.conta_righe_parziali(tmp)
                print((_("\r{CYA} {n} files found  {x} s").format(CYA=c(CYA, '◢◤'), n=n, x=int(time.time() - t0)) + "   "), end="", flush=True)
        except KeyboardInterrupt:
            p.terminate()
            p.wait()
            print()
            errore(_("Scan interrupted"))
            sys.exit(1)
    print()
    if p.returncode < 0:                # chiuso da fuori: l'elenco può sembrare intero ma non lo è
        errore(_("Scan interrupted: rclone was closed"))
        sys.exit(1)
    s.segna_scansione_finita()
    avvisi = _avvisi_scansione(s)
    for r in avvisi[:10]:
        avviso(r)
    try:
        s.registra_inventario(tmp, avvisi)
    except Errore as e:
        errore(_("rclone exited with code {returncode}: {e}").format(returncode=p.returncode, e=e))
        sys.exit(1)
    completa_hash(s)
    if avvisi:
        avviso(_("{avvisi} unreadable folders skipped").format(avvisi=len(avvisi)) +
               ((" " + _("(OneDrive Personal Vault is normal)")) if s.tipo == "onedrive" else ""))
    q = core.spazio_remote(s.remote)
    if q:
        s.d["quota_prima"] = q
        s.salva()
    ok(_("{n} files, {spazio}").format(n=s.d["inventario"]["file"], spazio=human(s.d["inventario"]["byte"])))


def scansiona_locale_cli(s):
    titolo(_("folder scan"))
    print(c(GREY, _("read-only: metadata only (name, size, date); no files are opened")))
    tmp = s.dir / "inventario.json.parziale"
    try:
        avvisi = core.scansiona_locale(s.remote, tmp)
        s.registra_inventario(tmp, avvisi)
    except KeyboardInterrupt:
        errore(_("Scan interrupted"))
        sys.exit(1)
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    for r in avvisi[:10]:
        avviso(r)
    ok(_("{n} files, {spazio}").format(n=s.d["inventario"]["file"], spazio=human(s.d["inventario"]["byte"])))
    completa_hash(s)
    n_on = s.d["inventario"].get("solo_online")
    if n_on:
        avviso(_("{n_on} «online-only» files (OneDrive): never opened or downloaded, excluded from comparison").format(n_on=n_on))


def scansiona_cartelle(s, cartelle):
    """Riscansiona solo alcune cartelle e le sostituisce nell'inventario."""
    if not s.inv.exists():
        errore(_("full scan required first"))
        sys.exit(1)
    titolo(_("folder scan"))
    for cart in cartelle:
        cart = "/".join(core.parts(cart))
        tmp = s.dir / "cartella.json.parziale"
        print(c(CYA, "◢◤ ") + cart)
        if s.locale:
            radice_c = Path(os.path.expanduser(s.remote)) / cart
            codice = core.CARTELLA_NON_TROVATA if not radice_c.is_dir() else 0
            if not codice:
                for riga_err in core.scansiona_locale(radice_c, tmp):
                    avviso(riga_err)
        else:
            with open(tmp, "w", encoding="utf-8") as out:
                r = subprocess.run(core.comando_scansione(core.rpath(s.remote, cart)), stdout=out,
                                   stderr=subprocess.PIPE, encoding="utf-8", errors="replace", **core.sistema.senza_console())
            for riga_err in r.stderr.splitlines():
                if "ERROR" in riga_err:
                    avviso(riga_err)
            codice = r.returncode
        try:
            prima, dopo = s.unisci_scansione_cartella(cart, tmp, non_trovata=codice == core.CARTELLA_NON_TROVATA)
        except Errore as e:
            errore(str(e))
            sys.exit(1)
        ok(_("{cart}: {prima} → {dopo} files").format(cart=cart, prima=prima, dopo=dopo) + (("  " + _("(folder no longer exists)")) if codice == core.CARTELLA_NON_TROVATA else ""))
    tmp.unlink(missing_ok=True)
    completa_hash(s)
    an = s.analisi(ricalcola=True)
    print(_("inventory: {file} files · duplicates {gruppi} groups, {recuperabile} recoverable").format(file=s.d['inventario']['file'], gruppi=len(an.gruppi), recuperabile=human(an.recuperabile)))


def cmd_elimina(a):
    s = sessione_corrente(a)
    percorsi = list(a.percorsi)
    if a.da_file:
        percorsi += [x for x in Path(a.da_file).read_text(encoding="utf-8").split("\n") if x.strip()]
    esistenti = {f.p for f in s.files()}
    percorsi = [p if p in esistenti else core.norm(p) for p in percorsi]
    mancanti = [p for p in percorsi if p not in esistenti]
    for p in mancanti:
        avviso(_("not in inventory: {p}").format(p=p))
    percorsi = [p for p in percorsi if p in esistenti]
    if not percorsi:
        errore(_("no files to delete"))
        sys.exit(1)
    unici, gruppi = core.senza_altre_copie(s, percorsi)
    titolo(_("immediate deletion"))
    for p in percorsi[:20]:
        print("  " + p)
    if len(percorsi) > 20:
        print("  " + _("… and {x} more").format(x=len(percorsi) - 20))
    if unici or gruppi:
        avviso(_("{x} files will have NO copies left (they remain only in {s})").format(x=unici + gruppi, s=core.cestino_di(s)))
    if not core.ha_scritto_si(input(_("Delete {n} files from {remote} now? Type {si}: ").format(n=len(percorsi), remote=s.remote, si=core.SI))):
        errore(_("canceled"))
        return
    try:
        core.elimina_subito(s, percorsi)
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    ok(_("{percorsi} files deleted (in {s}) and removed from inventory").format(percorsi=len(percorsi), s=core.cestino_di(s)))


def _avvisi_scansione(s):
    try:
        return [r for r in (s.dir / "scansione-errori.log").read_text(errors="replace").splitlines() if "ERROR" in r]
    except OSError:
        return []


def cmd_analizza(a):
    s = sessione_corrente(a)
    for k in ("profondita", "max_figli", "min_dim", "regola_copia", "nome_pulito"):
        v = getattr(a, k, None)
        if v is not None:
            s.d["opzioni"][k] = v
    s.salva()
    an = s.analisi(ricalcola=True)
    titolo(_("analysis"))
    print(_("files {totale_file}  ·  space {totale_byte}").format(totale_file=an.totale_file, totale_byte=human(an.totale_byte)))
    print(_("duplicates {gruppi} groups  ·  recoverable {YEL}").format(gruppi=len(an.gruppi), YEL=c(YEL, human(an.recuperabile), True)))
    fuori = [x for x in (_("{esclusi} files excluded").format(esclusi=an.esclusi) if an.esclusi else "",
                         _("{ignorati} groups \"not duplicates\"").format(ignorati=an.ignorati) if an.ignorati else "",
                         _("{collegati} hard links").format(collegati=an.collegati) if an.collegati else "") if x]
    if fuori:
        print(c(GREY, (_("left out:") + " ") + " · ".join(fuori)))
    o = s.d["opzioni"]
    print(c(GREY, _("automatically kept copy: {x}").format(x=core.REGOLE_COPIA.get(o.get('regola_copia', 'predefinita')))
                  + (_(", name without \"(1)\" / \"Copy of\" first") if o.get("nome_pulito") else "")))
    print(_("same name but different content {omonimi}  ·  junk files {spazzatura}").format(omonimi=len(an.omonimi), spazzatura=len(an.spazzatura)))
    print(_("AI summary: {righe} folders, ~{x} tokens (depth {profondita})").format(righe=len(an.righe), x=len(s.prompt()) // 4, profondita=an.profondita))


def cmd_esclusioni(a):
    e = core.esclusioni()
    if a.svuota:
        e["schemi"] = []
    e["schemi"] = [x for x in e["schemi"] if x not in (a.togli or [])] + (a.aggiungi or [])
    if a.nascosti is not None:
        e["nascosti"] = a.nascosti == "si"
    if a.max_mb is not None:
        e["max_mb"] = a.max_mb
    if a.aggiungi or a.togli or a.svuota or a.nascosti is not None or a.max_mb is not None:
        core.salva_esclusioni(e)
        e = core.esclusioni()
        ok(_("exclusions saved (apply to all sessions)"))
    titolo(_("exclusions"))
    print(_("patterns:") + " " + ("; ".join(e["schemi"]) or c(GREY, _("none"))))
    print(_("hidden files (name starting with dot): {x}").format(x=_("excluded") if e["nascosti"] else _("included")))
    print(_("maximum size: {x}").format(x=str(e['max_mb']) + ' MB' if e['max_mb'] else _("none")))
    print(c(GREY, _("pattern without / = folder or file name anywhere (node_modules, *.tmp); with / = path from root "
                    "(Photos/2014, */Cache)")))


def cmd_non_doppioni(a):
    if a.svuota:
        ok(_("{togli_non_doppioni} groups will be suggested again").format(togli_non_doppioni=core.togli_non_doppioni()))
    elif a.togli:
        ok(_("{togli} groups will be suggested again").format(togli=core.togli_non_doppioni(a.togli)))
    elif a.segna:
        s = sessione_corrente(a)
        an = s.analisi()
        scelti = [g for g in an.gruppi if any(f.p in a.segna for f in g.files)]
        if not scelti:
            errore(_("no duplicate groups contain these paths"))
            sys.exit(1)
        ok(_("{scelti} groups marked: they will no longer be suggested").format(scelti=core.segna_non_doppioni(scelti)))
    d = core.non_doppioni()
    titolo(_("not duplicates ({d})").format(d=len(d)))
    for k, v in sorted(d.items(), key=lambda x: x[1].get("data", "")):
        print(f"{v.get('nome', '?')}  {c(GREY, k)}")


def copia_appunti(testo):
    if core.sistema.WINDOWS:
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", "$input | Set-Clipboard"], input=testo,
                           text=True, encoding="utf-8", timeout=20, check=True, **core.sistema.senza_console())
            return True
        except (OSError, subprocess.SubprocessError):
            return False
    for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-b", "-i"]):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, input=testo, text=True, timeout=10, check=True)
                return True
            except (OSError, subprocess.SubprocessError):
                pass
    return False


def cmd_ia(a):
    if getattr(a, "modelli", False) or getattr(a, "test", False):
        try:
            if a.modelli:
                titolo(_("gemini models available for your key"))
                for mid, nome_m in core.modelli_gemini():
                    print(f"  {mid:<34} {c(GREY, nome_m)}")
            if a.test:
                s = sessione_corrente(a, obbligatoria=False)
                mod = a.modello or (s.d["ia"].get("modello_gemini") if s else "") or core.MODELLO_GEMINI
                ok(_("test successful with {mod}: «{mod2}»").format(mod=mod, mod2=core.prova_gemini(mod)))
        except Errore as e:
            errore(str(e))
            sys.exit(1)
        return
    s = sessione_corrente(a)
    prompt = s.prompt()
    salvata = s.risposta_salvata()
    if salvata and not a.forza:
        ok(_("response already in session ({provider}, {x}): no request made.").format(provider=salvata['provider'], x=salvata['quando'][:16]))
        if a.riapplica:
            mostra_errori(s.applica_risposta(salvata["testo"], salvata["provider"]))
        return
    prov = a.provider or s.d["ia"].get("provider", "manuale")
    if prov == "manuale":
        f = s.dir / "richiesta_ia.txt"
        core.scrivi_atomico(f, prompt)
        titolo(_("AI prompt"))
        if copia_appunti(prompt):
            ok(_("prompt copied to clipboard ({prompt} characters, ~{x} tokens)").format(prompt=len(prompt), x=len(prompt) // 4))
        else:
            print(_("open and copy: {f}").format(f=f))
        print(_("paste it into claude.ai or gemini.google.com, save the response to a file, and then:\n  "
                "tidy-my-cloud importa FILE      (or  importa -  and paste, then Ctrl+D)"))
        return
    titolo(_("request to {prov}").format(prov=prov))
    print(_("ONE request, ~{x} tokens").format(x=len(prompt) // 4))
    try:
        mod_g = s.d["ia"].get("modello_gemini")
        mod_g = core.MODELLO_GEMINI if not mod_g or mod_g in core.MODELLI_RITIRATI else mod_g
        testo = core.chiama_gemini(prompt, a.modello or mod_g) if prov == "gemini" \
            else core.chiama_claude(prompt, s.dir, a.modello or "haiku")
        mostra_errori(s.applica_risposta(testo, prov))
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    ok(_("{regole} rules, {da_decidere} folders to decide").format(regole=len(s.d['regole']), da_decidere=len(s.d['da_decidere'])))
    if s.d["note_ia"]:
        print(c(CYA, (_("AI notes:") + " ")) + s.d["note_ia"])


def mostra_errori(err):
    for e in err:
        avviso(e)


def cmd_importa(a):
    s = sessione_corrente(a)
    testo = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")
    try:
        mostra_errori(s.applica_risposta(testo, "manuale"))
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    ok(_("response imported: {regole} rules, {da_decidere} to decide").format(regole=len(s.d['regole']), da_decidere=len(s.d['da_decidere'])))


def cmd_piano(a):
    s = sessione_corrente(a)
    pl = s.piano()
    d = core.scrivi_report(s, pl)
    titolo(_("plan"))
    print(_("to delete {elimina} files, {YEL}").format(elimina=len(pl.elimina), YEL=c(YEL, human(pl.byte_liberati), True)))
    print(_("moves {spostamenti} folders, {file_spostati} files").format(spostamenti=len(pl.spostamenti), file_spostati=pl.file_spostati))
    print(_("renames") + f"  {len(pl.rinomina)}")
    print(_("conflicts") + "  " + (c(RED, str(len(pl.conflitti))) if pl.conflitti else "0"))
    for e in pl.errori:
        errore(e)
    print(c(GREY, _("details in {d}/  (to choose case by case: tidy-my-cloud gui)").format(d=d)))


def cmd_esegui(a):
    s = sessione_corrente(a)
    if a.abbandona:
        core.abbandona_esecuzione(s)
        ok(_("interrupted run forgotten"))
        return
    eta = s.eta_inventario_giorni()
    if eta and eta >= 3:
        avviso(_("the inventory is {eta} days old: if you changed files, rescan").format(eta=eta))
    opz = {"doppioni": not a.no_doppioni, "spostamenti": not a.no_spostamenti, "vuote": a.vuote}
    prova = not a.davvero
    try:
        if prova:
            ops = core.operazioni(s, core.piano_eseguibile(s, opz), opz)
            fatti = []
        else:
            ex = s.d.get("esecuzione")
            ripresa = bool(ex and not ex.get("finita"))
            if not ripresa:
                avviso(_("REAL changes. Deleted files go to the {s}.").format(s=core.cestino_di(s)))
                if not core.ha_scritto_si(input(_("Type {si} to proceed: ").format(si=core.SI))):
                    errore(_("canceled"))
                    return
                q = core.spazio_remote(s.remote)
                if q:
                    s.d["quota_prima"] = q
            ex = core.inizia_esecuzione(s, opz)
            if ripresa:
                avviso(_("resuming interrupted execution: {fatti}/{ops} already done").format(fatti=len(ex['fatti']), ops=len(ex['ops'])))
            ops, fatti = ex["ops"], ex["fatti"]
    except Errore as e:
        errore(str(e))
        sys.exit(1)

    titolo(_("test (dry-run)") if prova else _("run"))
    log = None if prova else s.dir / "esecuzione.log"
    for i, op in enumerate(ops, 1):
        if op["id"] in fatti:
            print(c(GREY, _("[{i}/{ops}] already done: {desc}").format(i=i, ops=len(ops), desc=op['desc'])))
            continue
        print(c(CYA, f"[{i}/{len(ops)}] ") + op["desc"])
        if op.get("programma") == "locale":
            codice = core.esegui_locale(s, op, prova)
        else:
            if op["id"] == "elimina" and not prova:
                try:
                    core.verifica_copie(s, core.leggi_elenco(op["args"][-1]))
                except Errore as e:
                    errore(str(e))
                    sys.exit(1)
            if not prova:
                core.segna_avviata(s)
            codice = core.esito_rclone(op, subprocess.run(core.comando_rclone(op, prova, log)).returncode)
        if codice != 0:
            errore(_("operation failed (code {codice}). Rerun the same command to resume.").format(codice=codice))
            sys.exit(1)
        if not prova:
            core.segna_fatta(s, op["id"])
    if prova:
        ok(_("test finished: nothing was changed. To do it for real: esegui --davvero"))
    else:
        q = core.spazio_remote(s.remote)
        if q:
            s.d["quota_dopo"] = q
            s.salva()
        ok(_("done. Log: {log}. To undo the moves: {s}").format(log=log, s=core.nome_script_annulla(s)))
        avviso(_("check the result, then empty the {s} to free up space").format(s=core.cestino_di(s)))


def cmd_opzioni(a):
    from .base import avvio, opzioni
    try:
        voci = avvio.voci_opzioni()
    except (Errore, ImportError) as e:
        print(e, file=sys.stderr)
        sys.exit(1)
    sys.exit(opzioni.comando(a.cambi + (["--su", a.su] if a.su else []), voci))


def cmd_gui(a):
    try:
        from . import gui
    except ImportError as e:
        errore(_("graphical interface not available ({e}): please install python-pyqt6").format(e=e))
        sys.exit(1)
    sys.exit(gui.main(["--sessione", a.sessione] if a.sessione else []))


# ------------------------------------------------------------------ menu

def menu(a):
    voci = [
        ("1", "scansiona", _("inventory (rclone, read-only)")),
        ("2", "analizza", _("duplicates and summary for the AI")),
        ("3", "ia", _("one request to the AI (or manual copy)")),
        ("4", "importa", _("import the response copied from the AI")),
        ("5", "piano", _("calculate the plan and reports")),
        ("6", "prova", _("run as test (dry-run)")),
        ("7", "esegui", _("execute for real")),
        ("g", "gui", _("open the graphical window")),
        ("s", "sessioni", _("list / change / new session")),
        ("q", "esci", ""),
    ]
    banner()
    while True:
        s = sessione_corrente(a, obbligatoria=False)
        print()
        if s:
            stato(s)
        else:
            avviso(_("no sessions: press s to create one"))
        print()
        for k, n, d in voci:
            print(f"  {c(YEL, k, True)} {c(CYA, n.ljust(10))} {c(GREY, d)}")
        try:
            scelta = input(c(MAG, "\n▶ ")).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        ns = argparse.Namespace(**vars(a))
        ns.__dict__.update(rifai=False, forza=False, riapplica=False, provider=None, modello=None,
                           davvero=False, abbandona=False, no_doppioni=False, no_spostamenti=False,
                           vuote=False, profondita=None, max_figli=None, min_dim=None)
        try:
            if scelta == "q":
                return
            elif scelta == "1":
                ns.rifai = s is not None and s.inv.exists() and domanda_si_no(_("Scan again?"))
                cmd_scansiona(ns)
            elif scelta == "2":
                cmd_analizza(ns)
            elif scelta == "3":
                p = input(_("AI: m = by hand (free), g = Gemini, c = Claude Code? ")).strip().lower()[:1]
                ns.provider = {"g": "gemini", "c": "claude"}.get(p, "manuale")
                cmd_ia(ns)
            elif scelta == "4":
                print(_("Paste the response and press Ctrl+D:"))
                ns.file = "-"
                cmd_importa(ns)
            elif scelta == "5":
                cmd_piano(ns)
            elif scelta in ("6", "7"):
                ns.davvero = scelta == "7"
                ns.vuote = domanda_si_no(_("Remove the empty folders at the end?"))
                cmd_esegui(ns)
            elif scelta == "g":
                cmd_gui(ns)
            elif scelta == "s":
                cmd_sessioni(ns)
                x = input(_("Name to open, '+' to create one, ENTER to go back:") + " ").strip()
                if x == "+":
                    ns.nome = input(_("New session name:") + " ")
                    rem = core.elenco_remote()
                    for i, r in enumerate(rem, 1):
                        print(f"  {i}) {r['etichetta']}" + (("   " + _("(Cloud-sync root: {radice})").format(radice=r['radice'])) if r["radice"] else ""))
                    x = input(_("Cloud number, or remote (OneDrive:Folder) or PC folder (/home/…):") + " ").strip()
                    ns.remote = rem[int(x) - 1]["remote"] if x.isdigit() and 0 < int(x) <= len(rem) else x
                    cmd_nuova(ns)
                    a.sessione = None
                elif x:
                    cmd_usa(argparse.Namespace(nome=x))
                    a.sessione = None
        except SystemExit:
            pass
        except Errore as e:
            errore(str(e))


# ------------------------------------------------------------------ main

def main(argv=None):
    core.sistema.output_sicuro()
    ap = argparse.ArgumentParser(prog="tidy-my-cloud", description=_("Tidy My Cloud from the terminal: single commands and interactive menu.\n"
                                 "\n"
                                 "  tidy-my-cloud                     interactive menu\n"
                                 "  tidy-my-cloud gui                 open the graphical window\n"
                                 "  tidy-my-cloud nuova NAME REMOTE   create a session (e.g. nuova cleanup OneDrive:)\n"
                                 "  tidy-my-cloud scansiona | analizza | ia | importa FILE | piano | esegui [--davvero]"),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sessione", help=_("session name (default: last used)"))
    ap.add_argument("--version", action="version", version=core.VERSIONE)
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("sessioni", help=_("list sessions")).set_defaults(f=cmd_sessioni)
    sub.add_parser("cloud", help=_("list clouds configured in rclone")).set_defaults(f=cmd_cloud)
    sub.add_parser("annulla", help=_("PC folder: puts moved files back where they were")).set_defaults(f=cmd_annulla)
    p = sub.add_parser("aggiorna", help=_("check and install the new version from GitHub"))
    p.add_argument("--controlla", action="store_true", help=_("check only, without installing"))
    p.set_defaults(f=cmd_aggiorna)
    p = sub.add_parser("nuova", help=_("create a session"))
    p.add_argument("nome")
    p.add_argument("remote", help=_("e.g. OneDrive:  or  OneDrive:Folder  or  /home/me/Documents"))
    p.set_defaults(f=cmd_nuova)
    sub.add_parser("blocca", help=_("lock open protected sessions")).set_defaults(f=cmd_blocca)
    p = sub.add_parser("usa", help=_("make a session active"))
    p.add_argument("nome")
    p.set_defaults(f=cmd_usa)
    p = sub.add_parser("scansiona", help=_("inventory with rclone (read-only)"))
    p.add_argument("--rifai", action="store_true")
    p.add_argument("--cartella", action="append", metavar="PERCORSO",
                   help=_("rescan only this folder (repeatable) and update the inventory"))
    p.add_argument("--recupera", action="store_true",
                   help=_("use a completed scan with warnings (e.g. Personal Vault) without running it again"))
    p.add_argument("--hash", action="store_true",
                   help=_("PC folder: complete file comparison if it was stopped"))
    p.set_defaults(f=cmd_scansiona)
    p = sub.add_parser("analizza", help=_("duplicates and summary for the AI (local)"))
    p.add_argument("--profondita", type=int)
    p.add_argument("--max-figli", type=int)
    p.add_argument("--min-dim", type=int)
    p.add_argument("--regola", dest="regola_copia", choices=list(core.REGOLE_COPIA),
                   help=(_("copy to keep automatically:") + " ") + "; ".join(f"{k} = {v}" for k, v in core.REGOLE_COPIA.items()))
    p.add_argument("--nome-pulito", dest="nome_pulito", action="store_true", default=None,
                   help=_("copies without «(1)», «Copy of», «- Copy» in the name first"))
    p.add_argument("--no-nome-pulito", dest="nome_pulito", action="store_false")
    p.set_defaults(f=cmd_analizza)
    p = sub.add_parser("esclusioni", help=_("folders and files to never consider duplicates (all sessions)"))
    p.add_argument("--aggiungi", nargs="+", metavar="SCHEMA", help="es. node_modules *.tmp Foto/2014")
    p.add_argument("--togli", nargs="+", metavar="SCHEMA")
    p.add_argument("--svuota", action="store_true", help=_("remove all patterns"))
    p.add_argument("--nascosti", choices=["si", "no"], help=_("exclude files and folders starting with a dot"))
    p.add_argument("--max-mb", type=int, help=_("exclude files larger than N MB (0 = no limit)"))
    p.set_defaults(f=cmd_esclusioni)
    p = sub.add_parser("non-doppioni", help=_("groups to no longer suggest (wanted backups), for all sessions"))
    p.add_argument("--segna", nargs="+", metavar="PERCORSO", help=_("mark groups containing these files"))
    p.add_argument("--togli", nargs="+", metavar="CHIAVE")
    p.add_argument("--svuota", action="store_true")
    p.set_defaults(f=cmd_non_doppioni)
    p = sub.add_parser("ia", help=_("ONE request to the AI, or manual copy"))
    p.add_argument("--provider", choices=["manuale", "gemini", "claude"])
    p.add_argument("--modello", help=_("Gemini model (see --modelli)"))
    p.add_argument("--modelli", action="store_true", help=_("list usable Gemini models with your key"))
    p.add_argument("--test", action="store_true", help=_("test Gemini key and model with a minimal request"))
    p.add_argument("--forza", action="store_true", help=_("ignore the already saved response"))
    p.add_argument("--riapplica", action="store_true", help=_("reapply the saved response"))
    p.set_defaults(f=cmd_ia)
    p = sub.add_parser("importa", help=_("import the AI response (file or - to paste)"))
    p.add_argument("file")
    p.set_defaults(f=cmd_importa)
    p = sub.add_parser("elimina", help=_("delete some inventory files from the cloud immediately (they go to the trash)"))
    p.add_argument("percorsi", nargs="*")
    p.add_argument("--da-file", help=_("file with one path per line"))
    p.set_defaults(f=cmd_elimina)
    sub.add_parser("piano", help=_("calculate plan (no changes)")).set_defaults(f=cmd_piano)
    p = sub.add_parser("esegui", help=_("apply the plan (only a test until you add --davvero)"))
    p.add_argument("--davvero", action="store_true")
    p.add_argument("--vuote", action="store_true", help=_("remove empty folders at the end"))
    p.add_argument("--no-doppioni", action="store_true")
    p.add_argument("--no-spostamenti", action="store_true")
    p.add_argument("--abbandona", action="store_true", help=_("forget an interrupted run"))
    p.set_defaults(f=cmd_esegui)
    p = sub.add_parser("opzioni", help=_("simple JSON settings; with id=value changes them (used by Eraser Launcher)"))
    p.add_argument("cambi", nargs="*", metavar="id=valore")
    p.add_argument("--su", metavar="FILE", help=_("write the response to a file"))
    p.set_defaults(f=cmd_opzioni)
    sub.add_parser("gui", help=_("open the graphical window")).set_defaults(f=cmd_gui)

    a = ap.parse_args(argv)
    if a.cmd == "opzioni":                      # l'uscita dev'essere solo JSON: niente messaggi
        core.migra_dal_vecchio_nome()
        a.f(a)
    for x in core.migra_dal_vecchio_nome():
        ok(_("moved from old name: {x}").format(x=x))
    if not a.cmd:
        menu(a)
    else:
        a.f(a)
