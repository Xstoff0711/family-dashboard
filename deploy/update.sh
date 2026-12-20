#!/usr/bin/env bash
# Holt das neueste Image aus der GitHub-Registry und spielt es ein, wenn es neu ist.
# Läuft alle paar Minuten per systemd-Timer (deploy/install.sh) und tut nur dann etwas,
# wenn auf main eine neue Version gebaut wurde:
#   Sicherung von ./data -> neues Image starten -> Healthcheck -> bei Fehler zurück auf die alte Version.
# Nach jedem Versuch kommt eine Push-Nachricht an die Administratoren (abschaltbar: DEPLOY_NOTIFY=0).
set -u -o pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR" || exit 1

IMAGE="${DASHBOARD_IMAGE:-ghcr.io/xstoff0711/family-dashboard:latest}"
NAME="${DASHBOARD_CONTAINER:-familiendashboard}"
KEEP="${BACKUPS_KEEP:-7}"
WAIT_SECONDS="${HEALTH_WAIT_SECONDS:-180}"
STATE="$DIR/.deploy"
ROLLBACK_TAG="familiendashboard-rollback:latest"

mkdir -p "$STATE" "$DIR/backups"
exec 9>"$STATE/lock"
flock -n 9 || exit 0   # läuft schon

export DASHBOARD_IMAGE="$IMAGE"
log() { echo "[deploy] $*"; }

label() { # label <image-oder-id> -> Version, z. B. v25
  docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.version"}}' "$1" 2>/dev/null || true
}

notify() { # notify <titel> <text>
  [ "${DEPLOY_NOTIFY:-1}" = "0" ] && return 0
  local args=()
  [ -f "$DIR/.env" ] && args=(--env-file "$DIR/.env")
  docker run --rm "${args[@]}" -e DB_PATH=/data/familie.db -v "$DIR/data:/data" \
    --entrypoint python "$IMAGE" notify.py "$1" "$2" || log "Benachrichtigung nicht möglich (egal)"
}

in_image() { # in_image <befehl…>  – läuft als root im Image, mit dem Projektordner unter /work
  docker run --rm -v "$DIR:/work" --entrypoint sh "$IMAGE" -c "$1"
}

wait_healthy() {
  local waited=0 s
  while [ "$waited" -lt "$WAIT_SECONDS" ]; do
    s=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$NAME" 2>/dev/null || echo missing)
    [ "$s" = "healthy" ] && return 0
    [ "$s" = "unhealthy" ] && return 1
    sleep 3
    waited=$((waited + 3))
  done
  return 1
}

cur_id=$(docker inspect -f '{{.Image}}' "$NAME" 2>/dev/null || true)

if ! docker pull -q "$IMAGE" >/dev/null 2>&1; then
  log "Image nicht abrufbar (kein Netz oder noch nicht veröffentlicht) – nichts zu tun"
  exit 0
fi
new_id=$(docker image inspect -f '{{.Id}}' "$IMAGE")

[ "$new_id" = "$cur_id" ] && exit 0                                   # schon aktuell
[ -f "$STATE/failed" ] && [ "$(cat "$STATE/failed")" = "$new_id" ] && exit 0   # dieses Image ist schon einmal gescheitert

new_ver=$(label "$new_id"); new_ver=${new_ver:-neue Version}
old_ver=""
if [ -n "$cur_id" ]; then
  old_ver=$(label "$cur_id")
  docker tag "$cur_id" "$ROLLBACK_TAG"
fi
log "Neue Version $new_ver (bisher: ${old_ver:-unbekannt}) – spiele ein"

ts=$(date +%Y%m%d-%H%M%S)
backup="backups/data-$ts.tar.gz"

# Daten sichern, solange der Container steht (keine halb geschriebene Datenbank)
docker compose stop >/dev/null 2>&1 || true
mkdir -p "$DIR/data"
if ! in_image "tar -czf /work/$backup -C /work data"; then
  log "Sicherung fehlgeschlagen – breche ab, die alte Version wird wieder gestartet"
  docker compose up -d --no-build ${cur_id:+--force-recreate} >/dev/null 2>&1 || true
  exit 1
fi

docker compose up -d --no-build --force-recreate >/dev/null 2>&1
if wait_healthy; then
  rm -f "$STATE/failed"
  log "Version $new_ver läuft"
  notify "🏡 Update eingespielt" "Das Dashboard läuft jetzt mit $new_ver."
  # alte Sicherungen aufräumen, nicht mehr gebrauchte Images entfernen
  # shellcheck disable=SC2012
  ls -1t "$DIR"/backups/data-*.tar.gz 2>/dev/null | tail -n +"$((KEEP + 1))" | xargs -r rm -f
  docker image prune -f >/dev/null 2>&1 || true
  exit 0
fi

# ---- Fehler: zurück auf die alte Version ----
log "Version $new_ver wird nicht gesund – zurück auf ${old_ver:-die alte Version}"
docker compose logs --tail 60 >"$STATE/failed.log" 2>&1 || true
echo "$new_id" >"$STATE/failed"
docker compose stop >/dev/null 2>&1 || true
in_image "mv /work/data /work/data.failed-$ts && tar -xzf /work/$backup -C /work" \
  || log "Daten konnten nicht zurückgespielt werden – Sicherung liegt in $backup"
if [ -n "$cur_id" ]; then
  DASHBOARD_IMAGE="$ROLLBACK_TAG" docker compose up -d --no-build --force-recreate >/dev/null 2>&1
  if wait_healthy; then
    log "Alte Version läuft wieder"
    notify "⚠️ Update fehlgeschlagen" "$new_ver ließ sich nicht starten. Die alte Version ${old_ver:-} läuft weiter. Protokoll: .deploy/failed.log"
  else
    log "Auch die alte Version startet nicht – bitte prüfen (docker compose logs)"
    notify "🚨 Dashboard startet nicht" "Update auf $new_ver und Rückfall sind gescheitert. Bitte am Server nachsehen."
  fi
else
  log "Es gab keine alte Version zum Zurückgehen"
fi
exit 1
