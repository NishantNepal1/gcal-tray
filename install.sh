#!/usr/bin/env bash
# Installs gcal-tray: venv, dependencies, launcher, and autostart on login.
set -euo pipefail
APP_DIR="$(cd "$(dirname "$0")" && pwd)"

if ! /usr/bin/python3 -c "import gi; gi.require_version('AyatanaAppIndicator3','0.1')" 2>/dev/null; then
  echo ">> Installing tray-icon bindings (needs sudo)…"
  sudo apt-get install -y gir1.2-ayatanaappindicator3-0.1
fi

echo ">> Creating virtualenv…"
/usr/bin/python3 -m venv --system-site-packages "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install -q --upgrade pip
"$APP_DIR/.venv/bin/pip" install -q google-api-python-client google-auth-oauthlib google-auth-httplib2

mkdir -p ~/.config/gcal-tray ~/.config/autostart ~/.local/share/applications
DESKTOP="[Desktop Entry]
Type=Application
Name=Google Calendar
Comment=Upcoming Google Calendar events in the top bar
Exec=$APP_DIR/.venv/bin/python $APP_DIR/gcal_tray.py
Icon=x-office-calendar
Terminal=false
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=5"
echo "$DESKTOP" > ~/.local/share/applications/gcal-tray.desktop
echo "$DESKTOP" | sed "s|gcal_tray.py$|gcal_tray.py --hidden|" > ~/.config/autostart/gcal-tray.desktop

echo
echo "Installed. It will start automatically on login."
echo "Start it now with:  $APP_DIR/.venv/bin/python $APP_DIR/gcal_tray.py &"
[ -f ~/.config/gcal-tray/credentials.json ] || \
  echo "NOTE: put your Google OAuth client file at ~/.config/gcal-tray/credentials.json (see README.md)"
