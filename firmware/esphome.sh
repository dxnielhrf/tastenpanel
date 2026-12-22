#!/bin/sh
cd "$(dirname "$0")" || exit 1
export ESPHOME_DATA_DIR="$HOME/.cache/tastenpanel-esphome"
exec uvx --python 3.13 --from esphome==2026.12.2 esphome "$@"
