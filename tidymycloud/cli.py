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

from . import core, opzioni, sistema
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
    print(c(CYA, "   MY CLOUD //  ") + c(GREY, f"doppioni · struttura · ia minima   v{core.VERSIONE}"))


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
        raise Errore(f"la sessione «{nome}» è protetta: aprila dalla finestra o da un terminale")
    prot = core.CUSTODE.protezione(nome) or {}
    print(c(YEL, f"🔒 la sessione «{nome}» è protetta"))
    if prot.get("metodo") == "fido2":
        val = {"dispositivo": core.caveau.scegli_chiave_terminale(),
               "pin": getpass.getpass("PIN della chiave scelta (poi toccala quando lampeggia): ")}
    else:
        val = {"password": getpass.getpass("Password: ")}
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
        errore("nessuna sessione: creane una con  tidy-my-cloud nuova NOME REMOTE:")
        sys.exit(1)
    return s


def stato(s):
    inv = s.d.get("inventario")
    print(c(GREY, "sessione ") + c(CYA, s.nome, True) + c(GREY, "  remote ") + c(CYA, s.remote))
    if inv:
        eta = s.eta_inventario_giorni()
        e = f" ({eta} giorni fa)" if eta else ""
        print(c(GREY, "inventario ") + f"{inv['file']} file, {human(inv['byte'])}{e}")
    else:
        print(c(GREY, "inventario ") + c(MAG, "non ancora fatto"))
    if s.inv.exists():
        a = s.analisi()
        print(c(GREY, "doppioni ") + f"{len(a.gruppi)} gruppi, {c(YEL, human(a.recuperabile))} recuperabili")
    print(c(GREY, "regole ") + f"{len(s.d['regole'])}   " + c(GREY, "risposta IA ") +
          (c(GRN, "presente") if s.inv.exists() and s.risposta_salvata() else c(GREY, "nessuna")))
    ex = s.d.get("esecuzione")
    if ex:
        st = "abbandonata" if ex.get("abbandonata") else "completata" if ex.get("finita") else "INTERROTTA"
        print(c(GREY, "esecuzione ") + c(MAG if st == "INTERROTTA" else GRN, st) +
              f"  {len(ex['fatti'])}/{len(ex['ops'])} operazioni")


# ------------------------------------------------------------------ comandi

def cmd_sessioni(a):
    titolo("sessioni")
    ult = core.ULTIMA.read_text(encoding="utf-8").strip() if core.ULTIMA.exists() else ""
    for x in Sessione.elenco():
        seg = c(YEL, "▶ ") if x["nome"] == ult else "  "
        print(f"{seg}{c(CYA, x['nome'], True)}  {x['remote']}  {c(GREY, x['aggiornata'][:16].replace('T', ' '))}"
              + (c(GREY, "  (aperta)") if x.get("aperta") else ""))
    print(c(GREY, f"cartella: {core.SESSIONI}"))


def cmd_annulla(a):
    s = sessione_corrente(a)
    if not s.locale:
        errore(f"per un cloud usa lo script {core.nome_script_annulla(s)}")
        sys.exit(1)
    if input("Rimetto ogni file spostato dov'era? Scrivi SI: ").strip() != "SI":
        errore("annullato")
        return
    try:
        rimessi, problemi = core.annulla_spostamenti(s)
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    (avviso if problemi else ok)(f"{rimessi} file rimessi a posto, {problemi} problemi. Rifai la scansione.")


def cmd_aggiorna(a):
    titolo("aggiornamenti")
    try:
        info = core.controlla_aggiornamenti()
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    if not info["disponibile"]:
        ok(f"Tidy My Cloud è aggiornato ({info['installata']})")
        return
    print(f"Disponibile la versione {info['ultima']} (installata: {info['installata']}):")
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
        ok("installatore avviato: Tidy My Cloud si chiude e si riapre aggiornato")
        return
    try:
        print(core.installa_aggiornamento())
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    ok("aggiornato: se la finestra era aperta, chiudila e riaprila")


def cmd_cloud(a):
    titolo("cloud configurati in rclone")
    rem = core.elenco_remote()
    for r in rem:
        print(f"  {c(CYA, r['remote'], True)}  {c(GREY, core.NOMI_TIPO.get(r['tipo'], r['tipo']))}"
              + (f"  {c(GREY, '(radice in Cloud-sync: ' + r['radice'] + ')')}" if r["radice"] else ""))
    if not rem:
        avviso("nessun cloud trovato (rclone config per aggiungerne)")
    print(c(GREY, "anche una cartella del PC va bene, es.: tidy-my-cloud nuova pulizia-doc /home/io/Documenti"))


def completa_hash(s):
    """Cartella del PC: confronta i file con la stessa dimensione (hash solo dove serve)."""
    if not s.locale:
        return
    t0 = time.time()

    def avanz(f, tot, b):
        print(f"\r{c(CYA, '◢◤')} confronto file con la stessa dimensione: {f}/{tot} · {human(b)} letti · "
              f"{int(time.time() - t0)} s   ", end="", flush=True)
    try:
        n = s.completa_hash_locali(avanz)
    except KeyboardInterrupt:
        print()
        avviso("confronto fermato: rilancia 'scansiona --hash' per completarlo")
        return
    print()
    ok(f"{n} file letti per trovare i doppioni" +
       (f" · {s.impronte_riprese} impronte riprese dalla memoria" if getattr(s, "impronte_riprese", 0) else ""))


def cmd_nuova(a):
    try:
        s = Sessione.nuova(a.nome, a.remote)
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    ok(f"sessione '{s.nome}' creata su {s.remote}. Ora: tidy-my-cloud scansiona")


def cmd_usa(a):
    try:
        s = apri_sessione(a.nome)
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    ok(f"sessione attiva: {s.nome}")


def cmd_blocca(a):
    """Richiude le sessioni protette aperte (anche quelle lasciate aperte dalla finestra)."""
    core.CUSTODE.blocca_tutti()
    ok("sessioni protette chiuse")


def cmd_scansiona(a):
    s = sessione_corrente(a)
    if getattr(a, "cartella", None):
        return scansiona_cartelle(s, a.cartella)
    if getattr(a, "recupera", False) or (s.scansione_recuperabile() and not a.rifai and not s.inv.exists()):
        if not s.scansione_recuperabile():
            errore("non c'è una scansione completa da usare: rifalla con  scansiona --rifai")
            sys.exit(1)
        try:
            s.registra_inventario(s.scansione_parziale, _avvisi_scansione(s))
        except Errore as e:
            errore(str(e))
            sys.exit(1)
        ok(f"usata la scansione già completata: {s.d['inventario']['file']} file")
        completa_hash(s)
        return
    if getattr(a, "hash", False):
        return completa_hash(s)
    if s.inv.exists() and not a.rifai:
        avviso("inventario già presente: uso quello (--rifai per rifarlo)")
        return
    if s.locale:
        return scansiona_locale_cli(s)
    if not sistema.trova_rclone():
        errore("rclone non trovato")
        sys.exit(1)
    titolo("scansione")
    print(c(GREY, "sola lettura: rclone elenca i file con il loro hash, senza scaricarli"))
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
                print(f"\r{c(CYA, '◢◤')} {n} file trovati  {int(time.time() - t0)} s   ", end="", flush=True)
        except KeyboardInterrupt:
            p.terminate()
            p.wait()
            print()
            errore("scansione interrotta")
            sys.exit(1)
    print()
    if p.returncode < 0:                # chiuso da fuori: l'elenco può sembrare intero ma non lo è
        errore("scansione interrotta: rclone è stato chiuso")
        sys.exit(1)
    s.segna_scansione_finita()
    avvisi = _avvisi_scansione(s)
    for r in avvisi[:10]:
        avviso(r)
    try:
        s.registra_inventario(tmp, avvisi)
    except Errore as e:
        errore(f"rclone è uscito con codice {p.returncode}: {e}")
        sys.exit(1)
    completa_hash(s)
    if avvisi:
        avviso(f"{len(avvisi)} cartelle non leggibili saltate" +
               (" (il Vault personale di OneDrive è normale)" if s.tipo == "onedrive" else ""))
    q = core.spazio_remote(s.remote)
    if q:
        s.d["quota_prima"] = q
        s.salva()
    ok(f"{s.d['inventario']['file']} file, {human(s.d['inventario']['byte'])}")


def scansiona_locale_cli(s):
    titolo("scansione della cartella")
    print(c(GREY, "sola lettura: solo i metadati (nome, dimensione, data); nessun file viene aperto"))
    tmp = s.dir / "inventario.json.parziale"
    try:
        avvisi = core.scansiona_locale(s.remote, tmp)
        s.registra_inventario(tmp, avvisi)
    except KeyboardInterrupt:
        errore("scansione interrotta")
        sys.exit(1)
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    for r in avvisi[:10]:
        avviso(r)
    ok(f"{s.d['inventario']['file']} file, {human(s.d['inventario']['byte'])}")
    completa_hash(s)
    n_on = s.d["inventario"].get("solo_online")
    if n_on:
        avviso(f"{n_on} file «solo online» (OneDrive): mai aperti né scaricati, esclusi dal confronto")


def scansiona_cartelle(s, cartelle):
    """Riscansiona solo alcune cartelle e le sostituisce nell'inventario."""
    if not s.inv.exists():
        errore("serve prima una scansione completa")
        sys.exit(1)
    titolo("scansione di cartelle")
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
        ok(f"{cart}: {prima} → {dopo} file" + ("  (cartella non più presente)" if codice == core.CARTELLA_NON_TROVATA else ""))
    tmp.unlink(missing_ok=True)
    completa_hash(s)
    an = s.analisi(ricalcola=True)
    print(f"inventario: {s.d['inventario']['file']} file · doppioni {len(an.gruppi)} gruppi, "
          f"{human(an.recuperabile)} recuperabili")


def cmd_elimina(a):
    s = sessione_corrente(a)
    percorsi = list(a.percorsi)
    if a.da_file:
        percorsi += [x for x in Path(a.da_file).read_text(encoding="utf-8").split("\n") if x.strip()]
    esistenti = {f.p for f in s.files()}
    percorsi = [p if p in esistenti else core.norm(p) for p in percorsi]
    mancanti = [p for p in percorsi if p not in esistenti]
    for p in mancanti:
        avviso(f"non è nell'inventario: {p}")
    percorsi = [p for p in percorsi if p in esistenti]
    if not percorsi:
        errore("nessun file da eliminare")
        sys.exit(1)
    unici, gruppi = core.senza_altre_copie(s, percorsi)
    titolo("eliminazione immediata")
    for p in percorsi[:20]:
        print("  " + p)
    if len(percorsi) > 20:
        print(f"  … e altri {len(percorsi) - 20}")
    if unici or gruppi:
        avviso(f"{unici + gruppi} file non avranno più NESSUNA copia (restano solo nel {core.cestino_di(s)})")
    if input(f"Eliminare ora {len(percorsi)} file da {s.remote}? Scrivi SI: ").strip() != "SI":
        errore("annullato")
        return
    try:
        core.elimina_subito(s, percorsi)
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    ok(f"{len(percorsi)} file eliminati (nel {core.cestino_di(s)}) e tolti dall'inventario")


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
    titolo("analisi")
    print(f"file {an.totale_file}  ·  spazio {human(an.totale_byte)}")
    print(f"doppioni {len(an.gruppi)} gruppi  ·  recuperabili {c(YEL, human(an.recuperabile), True)}")
    fuori = [x for x in (f"{an.esclusi} file esclusi" if an.esclusi else "",
                         f"{an.ignorati} gruppi «non sono doppioni»" if an.ignorati else "",
                         f"{an.collegati} collegamenti fisici" if an.collegati else "") if x]
    if fuori:
        print(c(GREY, "lasciati fuori: " + " · ".join(fuori)))
    o = s.d["opzioni"]
    print(c(GREY, f"copia tenuta in automatico: {core.REGOLE_COPIA.get(o.get('regola_copia', 'predefinita'))}"
                  + (", nome senza «(1)»/«Copia di» prima" if o.get("nome_pulito") else "")))
    print(f"omonimi con contenuto diverso {len(an.omonimi)}  ·  file spazzatura {len(an.spazzatura)}")
    print(f"riepilogo per l'IA: {len(an.righe)} cartelle, ~{len(s.prompt()) // 4} token "
          f"(profondità {an.profondita})")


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
        ok("esclusioni salvate (valgono per tutte le sessioni)")
    titolo("esclusioni")
    print("schemi: " + ("; ".join(e["schemi"]) or c(GREY, "nessuno")))
    print(f"file nascosti (nome con il punto): {'esclusi' if e['nascosti'] else 'inclusi'}")
    print(f"dimensione massima: {str(e['max_mb']) + ' MB' if e['max_mb'] else 'nessuna'}")
    print(c(GREY, "schema senza / = nome di cartella o file ovunque (node_modules, *.tmp); con / = percorso "
                  "dalla radice (Foto/2014, */Cache)"))


def cmd_non_doppioni(a):
    if a.svuota:
        ok(f"{core.togli_non_doppioni()} gruppi tornano a essere proposti")
    elif a.togli:
        ok(f"{core.togli_non_doppioni(a.togli)} gruppi tornano a essere proposti")
    elif a.segna:
        s = sessione_corrente(a)
        an = s.analisi()
        scelti = [g for g in an.gruppi if any(f.p in a.segna for f in g.files)]
        if not scelti:
            errore("nessun gruppo di doppioni contiene questi percorsi")
            sys.exit(1)
        ok(f"{core.segna_non_doppioni(scelti)} gruppi segnati: non verranno più proposti")
    d = core.non_doppioni()
    titolo(f"non sono doppioni ({len(d)})")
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
                titolo("modelli gemini disponibili per la tua chiave")
                for mid, nome_m in core.modelli_gemini():
                    print(f"  {mid:<34} {c(GREY, nome_m)}")
            if a.test:
                s = sessione_corrente(a, obbligatoria=False)
                mod = a.modello or (s.d["ia"].get("modello_gemini") if s else "") or core.MODELLO_GEMINI
                ok(f"test riuscito con {mod}: «{core.prova_gemini(mod)}»")
        except Errore as e:
            errore(str(e))
            sys.exit(1)
        return
    s = sessione_corrente(a)
    prompt = s.prompt()
    salvata = s.risposta_salvata()
    if salvata and not a.forza:
        ok(f"risposta già in sessione ({salvata['provider']}, {salvata['quando'][:16]}): nessuna richiesta.")
        if a.riapplica:
            mostra_errori(s.applica_risposta(salvata["testo"], salvata["provider"]))
        return
    prov = a.provider or s.d["ia"].get("provider", "manuale")
    if prov == "manuale":
        f = s.dir / "richiesta_ia.txt"
        core.scrivi_atomico(f, prompt)
        titolo("richiesta per l'ia")
        if copia_appunti(prompt):
            ok(f"richiesta copiata negli appunti ({len(prompt)} caratteri, ~{len(prompt) // 4} token)")
        else:
            print(f"apri e copia: {f}")
        print("incollala in claude.ai o gemini.google.com, salva la risposta in un file e poi:\n"
              "  tidy-my-cloud importa FILE      (oppure  importa -  e incolla, poi Ctrl+D)")
        return
    titolo(f"richiesta a {prov}")
    print(f"UNA richiesta, ~{len(prompt) // 4} token")
    try:
        mod_g = s.d["ia"].get("modello_gemini")
        mod_g = core.MODELLO_GEMINI if not mod_g or mod_g in core.MODELLI_RITIRATI else mod_g
        testo = core.chiama_gemini(prompt, a.modello or mod_g) if prov == "gemini" \
            else core.chiama_claude(prompt, s.dir, a.modello or "haiku")
        mostra_errori(s.applica_risposta(testo, prov))
    except Errore as e:
        errore(str(e))
        sys.exit(1)
    ok(f"{len(s.d['regole'])} regole, {len(s.d['da_decidere'])} cartelle da decidere")
    if s.d["note_ia"]:
        print(c(CYA, "note IA: ") + s.d["note_ia"])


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
    ok(f"risposta importata: {len(s.d['regole'])} regole, {len(s.d['da_decidere'])} da decidere")


def cmd_piano(a):
    s = sessione_corrente(a)
    pl = s.piano()
    d = core.scrivi_report(s, pl)
    titolo("piano")
    print(f"da eliminare   {len(pl.elimina)} file, {c(YEL, human(pl.byte_liberati), True)}")
    print(f"spostamenti    {len(pl.spostamenti)} cartelle, {pl.file_spostati} file")
    print(f"rinomine       {len(pl.rinomina)}")
    print("conflitti      " + (c(RED, str(len(pl.conflitti))) if pl.conflitti else "0"))
    for e in pl.errori:
        errore(e)
    print(c(GREY, f"dettagli in {d}/  (per scegliere caso per caso: tidy-my-cloud gui)"))


def cmd_esegui(a):
    s = sessione_corrente(a)
    if a.abbandona:
        core.abbandona_esecuzione(s)
        ok("esecuzione interrotta dimenticata")
        return
    eta = s.eta_inventario_giorni()
    if eta and eta >= 3:
        avviso(f"l'inventario ha {eta} giorni: se hai cambiato file, rifai la scansione")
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
                avviso(f"modifiche REALI. I file eliminati vanno nel {core.cestino_di(s)}.")
                if input("Scrivi SI per procedere: ").strip() != "SI":
                    errore("annullato")
                    return
                q = core.spazio_remote(s.remote)
                if q:
                    s.d["quota_prima"] = q
            ex = core.inizia_esecuzione(s, opz)
            if ripresa:
                avviso(f"riprendo l'esecuzione interrotta: {len(ex['fatti'])}/{len(ex['ops'])} già fatte")
            ops, fatti = ex["ops"], ex["fatti"]
    except Errore as e:
        errore(str(e))
        sys.exit(1)

    titolo("prova (dry-run)" if prova else "esecuzione")
    log = None if prova else s.dir / "esecuzione.log"
    for i, op in enumerate(ops, 1):
        if op["id"] in fatti:
            print(c(GREY, f"[{i}/{len(ops)}] già fatto: {op['desc']}"))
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
            errore(f"operazione non riuscita (codice {codice}). Rilancia lo stesso comando per riprendere.")
            sys.exit(1)
        if not prova:
            core.segna_fatta(s, op["id"])
    if prova:
        ok("prova finita: nulla è stato modificato. Per eseguire: esegui --davvero")
    else:
        q = core.spazio_remote(s.remote)
        if q:
            s.d["quota_dopo"] = q
            s.salva()
        ok(f"fatto. Log: {log}. Per annullare gli spostamenti: {core.nome_script_annulla(s)}")
        avviso(f"controlla il risultato, poi svuota il {core.cestino_di(s)} per liberare spazio")


def cmd_opzioni(a):
    sys.exit(opzioni.comando(a.cambi + (["--su", a.su] if a.su else []), core.voci_opzioni()))


def cmd_gui(a):
    try:
        from . import gui
    except ImportError as e:
        errore(f"interfaccia grafica non disponibile ({e}): installa python-pyqt6")
        sys.exit(1)
    sys.exit(gui.main(a.sessione))


# ------------------------------------------------------------------ menu

def menu(a):
    voci = [
        ("1", "scansiona", "inventario (rclone, sola lettura)"),
        ("2", "analizza", "doppioni e riepilogo per l'IA"),
        ("3", "ia", "una richiesta all'IA (o copia manuale)"),
        ("4", "importa", "importa la risposta copiata dall'IA"),
        ("5", "piano", "calcola il piano e i report"),
        ("6", "prova", "esegui in prova (dry-run)"),
        ("7", "esegui", "esegui davvero"),
        ("g", "gui", "apri la finestra grafica"),
        ("s", "sessioni", "elenco / cambia / nuova sessione"),
        ("q", "esci", ""),
    ]
    banner()
    while True:
        s = sessione_corrente(a, obbligatoria=False)
        print()
        if s:
            stato(s)
        else:
            avviso("nessuna sessione: premi s per crearne una")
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
                ns.rifai = s is not None and s.inv.exists() and input("Rifare la scansione? [s/N] ").lower() == "s"
                cmd_scansiona(ns)
            elif scelta == "2":
                cmd_analizza(ns)
            elif scelta == "3":
                p = input("IA: [m]anuale (gratis), [g]emini, [c]laude code? ").strip().lower()[:1]
                ns.provider = {"g": "gemini", "c": "claude"}.get(p, "manuale")
                cmd_ia(ns)
            elif scelta == "4":
                print("Incolla la risposta e premi Ctrl+D:")
                ns.file = "-"
                cmd_importa(ns)
            elif scelta == "5":
                cmd_piano(ns)
            elif scelta in ("6", "7"):
                ns.davvero = scelta == "7"
                ns.vuote = input("Rimuovere alla fine le cartelle vuote? [s/N] ").lower() == "s"
                cmd_esegui(ns)
            elif scelta == "g":
                cmd_gui(ns)
            elif scelta == "s":
                cmd_sessioni(ns)
                x = input("Nome da aprire, '+' per crearne una, Invio per tornare: ").strip()
                if x == "+":
                    ns.nome = input("Nome nuova sessione: ")
                    rem = core.elenco_remote()
                    for i, r in enumerate(rem, 1):
                        print(f"  {i}) {r['etichetta']}" + (f"   (radice Cloud-sync: {r['radice']})" if r["radice"] else ""))
                    x = input("Numero del cloud, oppure remote (OneDrive:Cartella) o cartella del PC (/home/…): ").strip()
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
    ap = argparse.ArgumentParser(prog="tidy-my-cloud", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sessione", help="nome della sessione (default: l'ultima usata)")
    ap.add_argument("--version", action="version", version=core.VERSIONE)
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("sessioni", help="elenca le sessioni").set_defaults(f=cmd_sessioni)
    sub.add_parser("cloud", help="elenca i cloud configurati in rclone").set_defaults(f=cmd_cloud)
    sub.add_parser("annulla", help="cartella del PC: rimette dov'erano i file spostati").set_defaults(f=cmd_annulla)
    p = sub.add_parser("aggiorna", help="controlla e installa la versione nuova da GitHub")
    p.add_argument("--controlla", action="store_true", help="controlla soltanto, senza installare")
    p.set_defaults(f=cmd_aggiorna)
    p = sub.add_parser("nuova", help="crea una sessione")
    p.add_argument("nome")
    p.add_argument("remote", help="es. OneDrive:  oppure  OneDrive:Cartella  oppure  /home/io/Documenti")
    p.set_defaults(f=cmd_nuova)
    sub.add_parser("blocca", help="richiude le sessioni protette aperte").set_defaults(f=cmd_blocca)
    p = sub.add_parser("usa", help="rende attiva una sessione")
    p.add_argument("nome")
    p.set_defaults(f=cmd_usa)
    p = sub.add_parser("scansiona", help="inventario con rclone (sola lettura)")
    p.add_argument("--rifai", action="store_true")
    p.add_argument("--cartella", action="append", metavar="PERCORSO",
                   help="riscansiona solo questa cartella (ripetibile) e aggiorna l'inventario")
    p.add_argument("--recupera", action="store_true",
                   help="usa una scansione finita con avvisi (es. Vault personale) senza rifarla")
    p.add_argument("--hash", action="store_true",
                   help="cartella del PC: completa il confronto dei file se era stato fermato")
    p.set_defaults(f=cmd_scansiona)
    p = sub.add_parser("analizza", help="doppioni e riepilogo per l'IA (locale)")
    p.add_argument("--profondita", type=int)
    p.add_argument("--max-figli", type=int)
    p.add_argument("--min-dim", type=int)
    p.add_argument("--regola", dest="regola_copia", choices=list(core.REGOLE_COPIA),
                   help="copia da tenere in automatico: " + "; ".join(f"{k} = {v}" for k, v in core.REGOLE_COPIA.items()))
    p.add_argument("--nome-pulito", dest="nome_pulito", action="store_true", default=None,
                   help="prima le copie senza «(1)», «Copia di», «- Copy» nel nome")
    p.add_argument("--no-nome-pulito", dest="nome_pulito", action="store_false")
    p.set_defaults(f=cmd_analizza)
    p = sub.add_parser("esclusioni", help="cartelle e file da non considerare mai doppioni (tutte le sessioni)")
    p.add_argument("--aggiungi", nargs="+", metavar="SCHEMA", help="es. node_modules *.tmp Foto/2014")
    p.add_argument("--togli", nargs="+", metavar="SCHEMA")
    p.add_argument("--svuota", action="store_true", help="toglie tutti gli schemi")
    p.add_argument("--nascosti", choices=["si", "no"], help="escludere i file e le cartelle che iniziano con il punto")
    p.add_argument("--max-mb", type=int, help="escludi i file più grandi di N MB (0 = nessun limite)")
    p.set_defaults(f=cmd_esclusioni)
    p = sub.add_parser("non-doppioni", help="gruppi da non proporre più (backup voluti), per tutte le sessioni")
    p.add_argument("--segna", nargs="+", metavar="PERCORSO", help="segna i gruppi che contengono questi file")
    p.add_argument("--togli", nargs="+", metavar="CHIAVE")
    p.add_argument("--svuota", action="store_true")
    p.set_defaults(f=cmd_non_doppioni)
    p = sub.add_parser("ia", help="UNA richiesta all'IA, o copia manuale")
    p.add_argument("--provider", choices=["manuale", "gemini", "claude"])
    p.add_argument("--modello", help="modello Gemini (vedi --modelli)")
    p.add_argument("--modelli", action="store_true", help="elenca i modelli Gemini usabili con la tua chiave")
    p.add_argument("--test", action="store_true", help="prova chiave e modello Gemini con una richiesta minima")
    p.add_argument("--forza", action="store_true", help="ignora la risposta già salvata")
    p.add_argument("--riapplica", action="store_true", help="riapplica la risposta salvata")
    p.set_defaults(f=cmd_ia)
    p = sub.add_parser("importa", help="importa la risposta dell'IA (file o - per incollare)")
    p.add_argument("file")
    p.set_defaults(f=cmd_importa)
    p = sub.add_parser("elimina", help="elimina subito dal cloud alcuni file dell'inventario (vanno nel cestino)")
    p.add_argument("percorsi", nargs="*")
    p.add_argument("--da-file", help="file con un percorso per riga")
    p.set_defaults(f=cmd_elimina)
    sub.add_parser("piano", help="calcola il piano (nessuna modifica)").set_defaults(f=cmd_piano)
    p = sub.add_parser("esegui", help="applica il piano (prova finché non metti --davvero)")
    p.add_argument("--davvero", action="store_true")
    p.add_argument("--vuote", action="store_true", help="alla fine rimuove le cartelle vuote")
    p.add_argument("--no-doppioni", action="store_true")
    p.add_argument("--no-spostamenti", action="store_true")
    p.add_argument("--abbandona", action="store_true", help="dimentica un'esecuzione interrotta")
    p.set_defaults(f=cmd_esegui)
    p = sub.add_parser("opzioni", help="impostazioni semplici in JSON; con id=valore le cambia (usato da Eraser Launcher)")
    p.add_argument("cambi", nargs="*", metavar="id=valore")
    p.add_argument("--su", metavar="FILE", help="scrive la risposta in un file")
    p.set_defaults(f=cmd_opzioni)
    sub.add_parser("gui", help="apre la finestra grafica").set_defaults(f=cmd_gui)

    a = ap.parse_args(argv)
    if a.cmd == "opzioni":                      # l'uscita dev'essere solo JSON: niente messaggi
        core.migra_dal_vecchio_nome()
        a.f(a)
    for x in core.migra_dal_vecchio_nome():
        ok(f"spostato dal vecchio nome: {x}")
    if not a.cmd:
        menu(a)
    else:
        a.f(a)
