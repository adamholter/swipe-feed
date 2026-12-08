#!/usr/bin/env bash
# Builds a debug APK of the Android app. Reads the feed address from ../.env (FEED_URL) and, if you have one, the analytics token
# from ../analytics/config.json. Set ANALYTICS_URL to the address your phone uses for the analytics server, for example
#   ANALYTICS_URL=http://192.168.1.20:7468/ android/scripts/build.sh
# Needs JDK 17 and the Android SDK (ANDROID_HOME, or sdk.dir in android/local.properties).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [ -z "${FEED_URL:-}" ] && [ -f ../.env ]; then FEED_URL="$(grep -E '^FEED_URL=' ../.env | head -1 | cut -d= -f2-)"; export FEED_URL; fi
if [ -z "${ANALYTICS_TOKEN:-}" ] && [ -f ../analytics/config.json ]; then
  ANALYTICS_TOKEN="$(python3 -c 'import json;print(json.load(open("../analytics/config.json")).get("token",""))')"; export ANALYTICS_TOKEN
fi
[ -n "${FEED_URL:-}" ] && case "$FEED_URL" in */) ;; *) export FEED_URL="$FEED_URL/";; esac
echo "feed: ${FEED_URL:-default}  analytics: ${ANALYTICS_URL:-default (emulator 10.0.2.2:7468)}"
./gradlew --quiet assembleDebug
ls -la app/build/outputs/apk/debug/app-debug.apk
