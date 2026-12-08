# X Analytics

Analytics for your own posts on X. It shows what your breakouts do that their most similar flops don't, what is working in the last two weeks, and what changed.

It runs on demo data straight after cloning. The demo is a made-up account, @yourhandle, with made-up posts, numbers, replies and labels.

```
cd analytics
pip install -r requirements.txt
python3 server.py        # http://localhost:7468 (builds the demo the first time, about 20 seconds)
./xe insights            # the same numbers in a terminal
```

![Home on a phone](../docs/images/analytics-home-phone.png)

## What it does

- **Captures** your posts, X's own analytics for the last 7 days, reply threads, reposters, quotes and media, from a Chrome you are signed in to.
- **Measures** each visual: colors, light or dark, empty space, text size (OCR), motion, cuts and audio for videos.
- **Labels** each post with a vision model: format, hook, tone, topic, who it is about, how fast the point lands, and about 70 more. A second model rates the most-viewed posts as a check. Replies get a kind and a sentiment.
- **Pairs** each breakout with its most similar flop ("twins") and asks a model why one won.
- **Compares** the last 14 days with the 42 before: what is working now, which results moved, and whether you are posting more of what fails.
- **Writes** a short read of those numbers when something new arrives, and a feed of insight cards.
- **Learns** from you. Mark two posts "not twins", fix a label, or flag a card, and every analysis applies it within seconds.

Lift is the default metric: views divided by the median of your other posts within 3 days. It cancels out follower growth.

## The models

Every model call goes through a command line tool billed to a plan you already pay for: Codex (`codex exec`) or Claude Code (`claude -p`). Nothing here uses a metered API key. Sign in to the tools once, then pick a tool and a model per job in `config.json` under `llm`:

| job | default | what it does |
|---|---|---|
| `vision` | codex | labels each post from its caption and images |
| `second_rater` | claude haiku | rates the top `second_rater_top` posts again, so you can see how far to trust each label |
| `replies` | claude haiku | kind and sentiment of each reply |
| `contrasts` | codex | why a breakout beat its twin |
| `notes` | claude opus | the written read and the insight cards |

`"cli": "command"` with `"command": "..."` runs any other tool that reads the prompt on stdin. Set `second_rater_top` to 0 to skip the second rater.

## Use your own account

1. `cp config.example.json config.json`. Set `handle`, `since`, `timezone` and `niche`.
2. Write your own `topics` and `subjects` (who or what your posts are about). These become the topic and subject labels, so they decide what you can filter by. The example is for a cooking account. `keywords` adds caption counts, such as how often you name a product.
3. If your posts get far fewer or far more views than the defaults assume, change `views_buckets`, `hit_views`, `mid_views` and `flop_views`.
4. Start a Chrome with its own profile and remote debugging, and sign in to X there:
   ```
   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --user-data-dir="$HOME/.xe-chrome" --remote-debugging-port=9222
   ```
5. `npm i playwright-core` in this folder (or set `PLAYWRIGHT_CORE` to its path). Install `ffmpeg`, and `tesseract` if you want text measures.
6. `lib/refresh.sh` runs one capture cycle and rebuilds. `python3 lib/label_new.py` labels what is new. `python3 lib/insights_auto.py` writes the read.
7. Keep them running: `deploy/launchd/` has macOS examples, `deploy/systemd/` has Linux ones.

Your data lives in the workspace (`workspace` in `config.json`, default this folder): `data/`, `media/` and `raw/`. All three are ignored by git.

Capture is gentle on purpose: about 5 page loads per cycle, one window at a time, each closed when its step ends. X only loads a thread in a visible tab, and full page loads are rate limited, so the capture moves between posts inside X's own page.

## Ask it

The UI, the `xe` command and the HTTP API run one engine (`lib/stats.py`), so an agent sees the numbers you see.

```
xe insights                      # what is working now vs before, and the written read
xe consensus                     # levers that agree across four tests (start here)
xe twins --min-lift 10           # breakouts beside their closest flops
xe post ID                       # one post: fields, replies, similar posts, twin note
xe posts --where "q_topic=recipes;lift>=5" --cols q_format,chars
xe sql "select kind, count(*) from conversation group by 1"
xe --help                        # everything else
```

- HTTP: `GET /api` lists every endpoint. Add `--json` to any `xe` command for JSON.
- MCP: `claude mcp add x-analytics -- python3 /path/to/swipe-feed/analytics/mcp_server.py` gives any MCP client the same tools.
- Agent skill: [skills/x-analytics/SKILL.md](../skills/x-analytics/SKILL.md).

## Posts from the swipe feed

`lib/from_feed.py` reads the feed agent's posted ledger and marks which of your posts went out through the swipe feed. The Insights page then compares them with your other media posts, and `from_feed` works as a filter. It needs no network: set `feed_ledger` and `feed_pieces` in `config.json` if yours are not in the default places.

## Open it on your phone

The server listens on 127.0.0.1 by default and only answers requests addressed to localhost. To reach it from your phone, set `"bind": "0.0.0.0"` and a long random `"token"` in `config.json`. The first visit then needs `?token=...` once; after that a cookie does it. POSTs from other websites are always refused. The Android app in [../android](../android) can carry the token for you.

## Files

| file | what it does |
|---|---|
| `server.py`, `app.html`, `static/` | the web UI and the JSON API |
| `xe` | the command line |
| `mcp_server.py` | MCP tools over the HTTP API |
| `lib/config.py` | reads `config.json`; every script uses it |
| `lib/llm.py` | runs Codex or Claude Code for every model call |
| `lib/stats.py`, `lib/insights.py` | the analysis engine |
| `lib/insights_auto.py`, `lib/insights_notes.py` | insight cards and the written read |
| `lib/feedback.py` | your corrections |
| `lib/cap.js`, `lib/spa.js`, `lib/xanalytics.js`, `lib/refresh.sh` | capture from Chrome |
| `lib/universe.py`, `lib/refresh_post.py`, `lib/media.py` | turn captures into posts, metrics and media files |
| `lib/features_media.py` | measured visual features |
| `lib/label_posts.py`, `lib/label_replies.py`, `lib/contrasts.py`, `lib/label_new.py` | the model labels |
| `lib/schema.py` | the label schema |
| `lib/build_db.py`, `lib/derive.py`, `lib/sync.sh` | the catalog, thumbnails, twins |
| `lib/from_feed.py` | which posts came from the swipe feed |
| `demo/make_demo.py` | builds the demo; `demo/screenshots.py` takes the screenshots in `docs/images` |

Fonts: Geist (SIL Open Font License). Icons: Phosphor (MIT). Charts: d3 (ISC).
