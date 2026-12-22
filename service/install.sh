#!/bin/bash
set -euo pipefail

if [ $# -ne 1 ] || [ ! -f "$1" ]; then
    echo "Aufruf: install.sh <config.json> (die Datei muss existieren)" >&2
    exit 1
fi

folder=$(cd "$(dirname "$0")" && pwd)
config=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
label=local.tastenpanel
plist="$HOME/Library/LaunchAgents/$label.plist"
log="$HOME/Library/Logs/tastenpanel.log"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

# plistlib maskiert Sonderzeichen in Pfaden.
/usr/bin/python3 -I - "$plist" "$label" "$folder/server.py" "$config" "$log" <<'PY'
import plistlib, sys
plist, label, server, config, log = sys.argv[1:]
with open(plist, "wb") as f:
    plistlib.dump({"Label": label, "ProgramArguments": ["/usr/bin/python3", server, config],
                   "RunAtLoad": True, "KeepAlive": True,
                   "StandardOutPath": log, "StandardErrorPath": log}, f)
PY
plutil -lint "$plist"

launchctl bootout "gui/$UID/$label" 2>/dev/null || true
# Direkt nach bootout meldet bootstrap Fehler 5, solange der alte Dienst noch endet.
for attempt in 1 2 3 4 5; do
    if launchctl bootstrap "gui/$UID" "$plist"; then
        echo "Dienst gestartet, Protokoll: $log"
        exit 0
    fi
    sleep 1
done
echo "Dienst nicht gestartet: launchctl bootstrap ist fünfmal fehlgeschlagen." >&2
exit 1
