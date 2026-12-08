#!/bin/bash
# Rebuild the catalog from what is in the workspace: measure new media, build data/x.sqlite and data/explorer.json, thumbnails and
# twins, then the fresh-insights feed (no model call). One pass, then exit. lib/refresh.sh runs it at the end of each capture cycle;
# run it by hand with `xe build`. The server swaps the new catalog in by itself.
# Optional: put X's own CSV exports (Analytics > Content > Export) in <workspace>/data/analytics/ as content_<date>.csv. Newer files win.
LIB="$(cd "$(dirname "$0")" && pwd)"
eval "$(python3 "$LIB/config.py" --shell)"
cd "$XE_HOME" || exit 1
mkdir -p raw data
[ -f data/universe.json ] || { echo "no data/universe.json in $XE_HOME yet: run lib/refresh.sh first (or use the demo)"; exit 1; }
python3 "$LIB/features_media.py" 4 >> raw/features_media.out 2>&1
python3 "$LIB/build_db.py" >> raw/build.out 2>&1 || { echo "build_db failed, see $XE_HOME/raw/build.out"; exit 1; }
python3 "$LIB/derive.py" >> raw/derive.out 2>&1 || { echo "derive failed, see $XE_HOME/raw/derive.out"; exit 1; }
python3 "$LIB/insights_auto.py" --no-llm >> raw/insights_notes.log 2>&1 || true
date >> raw/sync.log
tail -n 1 raw/build.out
