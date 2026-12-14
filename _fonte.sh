# _fonte.sh - DA DOVE PRENDERE IL CODICE DI UN'APP (incluso dagli installatori, non si lancia da solo)
#
# Due fonti, scelte da sole:
#   git  il repository di Marco (Eraser-025/…): chi ha accesso (Marco, o una copia git già presente)
#        scarica e aggiorna con git, come sempre.
#   org  l'organizzazione eraser-launcher (amici invitati): l'ultima release della copia «solo app»
#        (<repo>-<versione>.tar.gz, controllato con SHA256SUMS) estratta SOPRA la cartella dell'app:
#        i file dell'utente (venv, video, configurazioni) restano dove sono.
# ERASER_FONTE=git|org forza la scelta (lo passa eraser-apps). ERASER_ORG cambia l'organizzazione.
#
# Uso negli installatori (dopo aver impostato REPO, SRC, STAMP):
#   . "$(dirname "$(readlink -f "$0")")/_fonte.sh"
#   prendi_sorgente "$FORCE"        -> imposta FONTE e head (commit, oppure "release:vX.Y.Z")
#   [ "$FONTE" = git ] && git -C "$SRC" log …     (solo con git c'è la storia)

ERASER_ORG="${ERASER_ORG:-eraser-launcher}"

repo_org() { echo "$ERASER_ORG/${1##*/}"; }

_fonte_git() {
    GIT_TERMINAL_PROMPT=0 git -c credential.https://github.com.helper= \
        -c 'credential.https://github.com.helper=!gh auth git-credential' "$@"
}

fonte_scegli() {   # usa REPO e SRC; imposta FONTE
    if [ -n "${ERASER_FONTE:-}" ]; then FONTE="$ERASER_FONTE"
    elif [ -d "$SRC/.git" ]; then FONTE=git
    elif [ -n "$(ls -A "$SRC" 2>/dev/null)" ]; then FONTE=org     # copia senza .git: viene da una release
    elif command -v git >/dev/null 2>&1 && gh api "repos/$REPO" --silent >/dev/null 2>&1; then FONTE=git
    else FONTE=org; fi
}

_prendi_da_org() {   # $1 = force (0/1)
    ORG_REPO=$(repo_org "$REPO")
    tag=$(gh release view --repo "$ORG_REPO" --json tagName -q .tagName 2>/dev/null) || tag=""
    if [ -z "$tag" ]; then
        echo "Non riesco a leggere le release di $ORG_REPO: serve l'invito nell'organizzazione $ERASER_ORG" >&2
        echo "(e il collegamento a GitHub: gh auth login)." >&2
        return 1
    fi
    head="release:$tag"
    if [ "$(cat "$STAMP" 2>/dev/null || true)" = "$head" ] && [ "${1:-0}" = 0 ] && [ -d "$SRC" ]; then
        return 0                       # già questa versione: niente da scaricare
    fi
    nome="${ORG_REPO##*/}-${tag#v}.tar.gz"
    tmp_fonte=$(mktemp -d)
    echo "Scarico ${ORG_REPO} ${tag}…"
    if ! gh release download "$tag" --repo "$ORG_REPO" --dir "$tmp_fonte" --pattern "$nome" --pattern SHA256SUMS; then
        rm -rf "$tmp_fonte"; echo "Scaricamento non riuscito." >&2; return 1
    fi
    if ! (cd "$tmp_fonte" && grep " $nome\$" SHA256SUMS | sha256sum -c - >/dev/null 2>&1); then
        rm -rf "$tmp_fonte"; echo "Il controllo SHA256 di $nome non torna: annullo." >&2; return 1
    fi
    if ! { mkdir -p "$SRC" && tar -xzf "$tmp_fonte/$nome" -C "$SRC" --strip-components=1; }; then
        rm -rf "$tmp_fonte"; echo "Estrazione di $nome non riuscita." >&2; return 1
    fi
    rm -rf "$tmp_fonte"
}

prendi_sorgente() {   # $1 = force (0/1) -> FONTE, head
    fonte_scegli
    if [ "$FONTE" = git ]; then
        if [ -d "$SRC/.git" ]; then
            echo "Controllo gli aggiornamenti su GitHub…"
            if ! _fonte_git -C "$SRC" pull --ff-only --quiet; then
                # la copia git non ha più accesso (o GitHub non risponde): si prova l'organizzazione
                if [ -z "${ERASER_FONTE:-}" ] && gh release view --repo "$(repo_org "$REPO")" >/dev/null 2>&1; then
                    echo "Il repository $REPO non risponde: uso le release di $(repo_org "$REPO")."
                    FONTE=org
                    _prendi_da_org "${1:-0}"
                    return
                fi
                return 1
            fi
        elif [ -n "$(ls -A "$SRC" 2>/dev/null)" ]; then
            # copia già installata da una release (senza .git): resta sulle release
            FONTE=org
            _prendi_da_org "${1:-0}"
            return
        else
            echo "Scarico $REPO in $SRC…"
            mkdir -p "$(dirname "$SRC")"
            gh repo clone "$REPO" "$SRC" -- --quiet || return 1
        fi
        head=$(git -C "$SRC" rev-parse HEAD)
    else
        _prendi_da_org "${1:-0}"
    fi
}

versione_sorgente() {   # per i messaggi: commit corto o versione della release
    if [ "$FONTE" = git ]; then git -C "$SRC" log -1 --format='%h'; else echo "${head#release:}"; fi
}
