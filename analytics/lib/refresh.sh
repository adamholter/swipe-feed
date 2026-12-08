#!/bin/bash
# One capture cycle, on the machine that runs your signed-in Chrome. Run it a few times a day (deploy/ has a launchd and a systemd
# example), or by hand. Everything runs in that Chrome over CDP (config "cdp"), one window at a time, each closed when its step ends:
# about 5 page loads per cycle, the rest is in-app navigation.
#   1. profile listing (newest ~2 days)         -> raw/live/<stamp>/profile      new posts
#   2. X analytics, Overview then Content tab   -> raw/live/<stamp>/analytics    last 7 days of metrics for every post, daily follows
#   3. universe.py, then queue posts the listing missed (data/missing_ids.json)
#   4. spa.js detail / retweets / quotes --once  replies, reposters, quotes for new posts, plus one re-capture once a post is 36h old
#   5. media.py                                  images and videos for new posts
#   6. sync.sh                                   rebuild the catalog
# Labels are a separate job (lib/label_new.py), so a slow model never holds up a capture.
# Start Chrome once with its own profile and sign in to X there, for example:
#   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --user-data-dir="$HOME/.xe-chrome" --remote-debugging-port=9222
# Log: <workspace>/raw/refresh.log. Status: <workspace>/data/refresh_status.json.
LIB="$(cd "$(dirname "$0")" && pwd)"
eval "$(python3 "$LIB/config.py" --shell)"
if [ -n "$XE_DEMO" ]; then echo "No config.json: copy config.example.json to config.json and set your handle first."; exit 1; fi
export XE_HANDLE XE_HOME XE_CDP
mkdir -p "$XE_HOME/raw" "$XE_HOME/data"; cd "$XE_HOME" || exit 1
LOCK=raw/refresh.lock
if ! mkdir "$LOCK" 2>/dev/null; then echo "$(date '+%F %T') previous cycle still running" >> raw/refresh.log; exit 0; fi
trap 'rmdir "$LOCK"' EXIT
log() { echo "$(date '+%F %T') $*" >> raw/refresh.log; }
TO() { if command -v timeout >/dev/null; then timeout "$@"; elif command -v gtimeout >/dev/null; then gtimeout "$@"; else shift; "$@"; fi; }
STAMP=$(date -u +%Y-%m-%dT%H%M); D=raw/live/$STAMP; mkdir -p "$D"
ERR=""
log "cycle $STAMP start"
if ! curl -sf --max-time 20 "$XE_CDP/json/version" > /dev/null; then
  log "Chrome CDP at $XE_CDP not answering; skipping capture"
  python3 "$LIB/refresh_post.py" status "{\"ok\": false, \"error\": \"Chrome CDP at $XE_CDP not answering\"}" >> raw/refresh.log 2>&1
  exit 1
fi

TO 600 node "$LIB/cap.js" "https://x.com/$XE_HANDLE" "$D/profile" --count 100 --max 25 --idle 8000 --need UserOriginalsTimeline >> raw/refresh.log 2>&1
rc=$?; log "profile rc=$rc"; [ $rc -ne 0 ] && ERR="$ERR profile:$rc"
sleep 20
TO 300 node "$LIB/xanalytics.js" "$D/analytics" >> raw/refresh.log 2>&1
rc=$?; log "analytics rc=$rc"; [ $rc -ne 0 ] && ERR="$ERR analytics:$rc"
python3 "$LIB/refresh_post.py" analytics "$D/analytics" >> raw/refresh.log 2>&1
python3 "$LIB/universe.py" >> raw/refresh.log 2>&1
python3 "$LIB/refresh_post.py" missing "$D/analytics" >> raw/refresh.log 2>&1

for k in detail retweets quotes; do
  sleep 20
  TO 3000 node "$LIB/spa.js" $k --once --max 400 --minutes 45 >> raw/refresh.log 2>&1
  rc=$?; log "$k rc=$rc"; [ $rc -ne 0 ] && ERR="$ERR $k:$rc"
done
python3 "$LIB/universe.py" >> raw/refresh.log 2>&1
TO 1800 python3 "$LIB/media.py" >> raw/refresh.log 2>&1

OK=true; [ -n "$ERR" ] && OK=false
python3 "$LIB/refresh_post.py" status "{\"ok\": $OK, \"errors\": \"${ERR# }\", \"stamp\": \"$STAMP\"}" >> raw/refresh.log 2>&1
log "cycle $STAMP done${ERR:+ (errors:$ERR)}"
bash "$LIB/sync.sh" >> raw/refresh.log 2>&1
