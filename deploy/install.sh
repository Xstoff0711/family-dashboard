#!/usr/bin/env bash
# Richtet auf dem Homeserver den automatischen Abruf ein (systemd-Timer, alle 5 Minuten).
# Aufruf, einmalig:  sudo bash deploy/install.sh
set -euo pipefail

if [ "$(id -u)" != "0" ] || [ -z "${SUDO_USER:-}" ] || [ "$SUDO_USER" = "root" ]; then
  echo "Bitte als normaler Benutzer mit sudo starten:  sudo bash deploy/install.sh"
  exit 1
fi
USER_NAME="$SUDO_USER"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

command -v docker >/dev/null || { echo "Docker fehlt."; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "Das Docker-Compose-Plugin fehlt (docker compose)."; exit 1; }
user_groups=" $(id -nG "$USER_NAME") "
[[ "$user_groups" == *" docker "* ]] || echo "Hinweis: $USER_NAME ist nicht in der Gruppe docker (sudo usermod -aG docker $USER_NAME, danach neu anmelden)."
grep -q 'DASHBOARD_IMAGE' "$DIR/docker-compose.yml" || { echo "docker-compose.yml ist noch alt (ohne DASHBOARD_IMAGE). Bitte zuerst die neue Version einspielen."; exit 1; }

chmod +x "$DIR/deploy/update.sh"

cat >/etc/systemd/system/familiendashboard-update.service <<UNIT
[Unit]
Description=Familiendashboard: neue Version holen und einspielen
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=$USER_NAME
WorkingDirectory=$DIR
ExecStart=/usr/bin/env bash $DIR/deploy/update.sh
Nice=10
TimeoutStartSec=15min
UNIT

cat >/etc/systemd/system/familiendashboard-update.timer <<UNIT
[Unit]
Description=Familiendashboard: alle 5 Minuten nach einer neuen Version sehen

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
RandomizedDelaySec=20

[Install]
WantedBy=timers.target
UNIT

systemctl daemon-reload
systemctl enable --now familiendashboard-update.timer
echo
echo "Fertig. Der Timer läuft (alle 5 Minuten)."
echo "  Sofort prüfen:   sudo systemctl start familiendashboard-update.service"
echo "  Protokoll:       journalctl -u familiendashboard-update.service -n 50"
echo "  Abschalten:      sudo systemctl disable --now familiendashboard-update.timer"
