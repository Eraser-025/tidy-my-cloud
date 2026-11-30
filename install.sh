#!/bin/sh
# Installa Riordina OneDrive per l'utente corrente (niente sudo):
#   ~/.local/bin/riordina-onedrive, ~/.local/bin/riordina-onedrive-gui e la voce nel menu.
#   ./install.sh            installa (collegamenti a questa cartella: gli aggiornamenti sono immediati)
#   ./install.sh --rimuovi  toglie collegamenti e voce di menu (sessioni e chiave restano)
set -e
QUI="$(cd "$(dirname "$0")" && pwd)"
BIN="$HOME/.local/bin"
APP="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICO="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

if [ "$1" = "--rimuovi" ]; then
    rm -f "$BIN/riordina-onedrive" "$BIN/riordina-onedrive-gui" "$BIN/riordina-onedrive-update" \
          "$APP/riordina-onedrive.desktop" \
          "$ICO/riordina-onedrive.svg"
    echo "Rimosso. Sessioni in ~/.local/share/riordina-onedrive, chiave in ~/.config/riordina-onedrive."
    exit 0
fi

command -v rclone >/dev/null || echo "ATTENZIONE: rclone non trovato (serve per scansione ed esecuzione)."
python3 -c "import PyQt6.QtWidgets" 2>/dev/null || echo "ATTENZIONE: manca PyQt6 per la finestra (pacman -S python-pyqt6)."

mkdir -p "$BIN" "$APP" "$ICO"
ln -sf "$QUI/riordina-onedrive" "$BIN/riordina-onedrive"
ln -sf "$QUI/riordina-onedrive-gui" "$BIN/riordina-onedrive-gui"
# l'aggiornatore è una copia vera (non un collegamento): config-backup lo salva per il restore
install -m 755 "$QUI/riordina-onedrive-update" "$BIN/riordina-onedrive-update"
cp "$QUI/riordina/icona.svg" "$ICO/riordina-onedrive.svg"
cat > "$APP/riordina-onedrive.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Riordina OneDrive
Comment=Doppioni e riorganizzazione delle cartelle sul cloud (rclone)
Exec=$BIN/riordina-onedrive-gui
Icon=riordina-onedrive
Terminal=false
Categories=Utility;FileTools;
Keywords=onedrive;rclone;doppioni;duplicati;cloud;
StartupWMClass=riordina-onedrive
DESK
command -v update-desktop-database >/dev/null && update-desktop-database "$APP" 2>/dev/null || true
echo "Installato: 'riordina-onedrive' (terminale), 'riordina-onedrive-gui' o il menu «Riordina OneDrive»."
