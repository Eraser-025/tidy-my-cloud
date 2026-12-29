#!/bin/sh
# Installa Tidy My Cloud per l'utente corrente (niente sudo):
#   ~/.local/bin/tidy-my-cloud, ~/.local/bin/tidy-my-cloud-gui e la voce nel menu.
#   ./install.sh            installa (collegamenti a questa cartella: gli aggiornamenti sono immediati)
#   ./install.sh --rimuovi  toglie collegamenti e voce di menu (sessioni e chiave restano)
set -e
QUI="$(cd "$(dirname "$0")" && pwd)"
BIN="$HOME/.local/bin"
APP="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICO="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

if [ "$1" = "--rimuovi" ]; then
    rm -f "$BIN/tidy-my-cloud" "$BIN/tidy-my-cloud-gui" "$BIN/tidy-my-cloud-update" \
          "$APP/tidy-my-cloud.desktop" \
          "$ICO/tidy-my-cloud.svg"
    echo "Rimosso. Sessioni in ~/.local/share/tidy-my-cloud, chiave in ~/.config/tidy-my-cloud."
    exit 0
fi

command -v rclone >/dev/null || echo "ATTENZIONE: rclone non trovato (serve per scansione ed esecuzione)."
python3 -c "import PyQt6.QtWidgets" 2>/dev/null || echo "ATTENZIONE: manca PyQt6 per la finestra (pacman -S python-pyqt6)."
command -v gocryptfs >/dev/null || echo "Per le sessioni protette (facoltativo): pacman -S gocryptfs fuse3 libfido2 (libfido2 anche per aprire il programma con una chiave di sicurezza)."

# file delle versioni fino alla 0.13: chi si aggiorna dalle release li ha ancora accanto ai nuovi (ora stanno in base/)
for f in caveau caveau_qt cornice_qt errori_qt languages languages_qt lingua_qt misure_qt opzioni; do
    rm -f "$QUI/tidymycloud/$f.py"
done
rm -rf "$QUI/tidymycloud/fonts"

mkdir -p "$BIN" "$APP" "$ICO"
# nome precedente (Riordina OneDrive, fino alla 0.3.0): via comandi, voce di menu e icona vecchi.
# Sessioni e impostazioni si spostano da sole al primo avvio di tidy-my-cloud.
rm -f "$BIN/riordina-onedrive" "$BIN/riordina-onedrive-gui" "$BIN/riordina-onedrive-update" \
      "$APP/riordina-onedrive.desktop" "$ICO/riordina-onedrive.svg" \
      "${XDG_STATE_HOME:-$HOME/.local/state}/riordina-onedrive-installed-commit"
ln -sf "$QUI/tidy-my-cloud" "$BIN/tidy-my-cloud"
ln -sf "$QUI/tidy-my-cloud-gui" "$BIN/tidy-my-cloud-gui"
# l'aggiornatore è una copia vera (non un collegamento): config-backup lo salva per il restore
install -m 755 "$QUI/tidy-my-cloud-update" "$BIN/tidy-my-cloud-update"
# icona: la variante scelta nelle Opzioni dell'app (predefinita 3-glitch)
SCELTA="$(cat "${XDG_CONFIG_HOME:-$HOME/.config}/tidy-my-cloud/icona" 2>/dev/null \
         || cat "${XDG_CONFIG_HOME:-$HOME/.config}/riordina-onedrive/icona" 2>/dev/null || true)"
[ -f "$QUI/tidymycloud/icone/$SCELTA.svg" ] || SCELTA="3-glitch"
cp "$QUI/tidymycloud/icone/$SCELTA.svg" "$ICO/tidy-my-cloud.svg"
cat > "$APP/tidy-my-cloud.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Tidy My Cloud
Comment=Doppioni e riorganizzazione delle cartelle sul cloud (rclone)
Exec=$BIN/tidy-my-cloud-gui
Icon=tidy-my-cloud
Terminal=false
Categories=Utility;FileTools;
Keywords=onedrive;rclone;doppioni;duplicati;cloud;
StartupWMClass=tidy-my-cloud
DESK
command -v update-desktop-database >/dev/null && update-desktop-database "$APP" 2>/dev/null || true
echo "Installato: 'tidy-my-cloud' (terminale), 'tidy-my-cloud-gui' o il menu «Tidy My Cloud»."
