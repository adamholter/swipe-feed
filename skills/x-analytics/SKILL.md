---
name: x-analytics
description: Query the owner's X post analytics (every post with views, lift, judged labels, measured visuals, replies, and breakouts paired with their closest flops). Use when asked what makes their posts perform, to check a post or a pattern, to ground a post idea in their data, or when they mention xe, breakouts, twins or the ladder.
---

# X analytics

One catalog of the owner's posts on X: views, likes, replies and quotes; measured visual features (color, text size, motion); judged labels (format, hook, tone, topic); every captured reply with kind and sentiment; and each breakout paired with its most similar flop ("twins"). The web UI, the `xe` command and the HTTP API run one engine (`analytics/lib/stats.py`), so your numbers match what the owner sees in the UI.

`xe` lives in `analytics/` of the swipe-feed repo. Run `xe config` to see the handle, the workspace and the server port. With no `config.json` it reads a made-up demo account; say so if that is what you are looking at.

## Use `xe`

Run `xe --help` for the full list. Start with the question, not a data dump:

| question | command |
|---|---|
| What is working lately, what stopped, what changed? | `xe insights` (last 14 days vs the 42 before: levers now, result shifts, mix shifts, the written read) |
| What reliably separates breakouts? | `xe consensus` (levers that agree across twins, ladder, lift, hit-level vs mid-level posts) |
| Why did this post win or flop? | `xe post ID` (fields, twin note, replies, similar posts) |
| What do breakouts do that similar flops don't? | `xe twins --min-lift 10` |
| What changes as posts climb the views buckets? | `xe ladder`, or `xe compare --a "views>=100000" --b "views>=10000;views<50000"` |
| How does one attribute behave? | `xe field q_format --where "media_type=video"` |
| Find posts | `xe posts --where "q_topic=recipes;lift>=5" --cols q_format,chars` |
| Anything else | `xe sql "select ..."` (read-only; tables posts, conversation, features, labels, media_features, analytics, extras) |

Filters: `--where "field op value;..."` with ops `>= <= != = > < ~`, values `a|b`, and `q~text` for caption search. `xe schema --grep word` finds fields; topic values come from the owner's config. Add `--json` for JSON. HTTP mirrors every command under `/api/...` (GET `/api` lists endpoints). An MCP server with the same tools is in `analytics/mcp_server.py`.

## Reading the numbers

- **Lift** is the default metric: views divided by the median of the owner's other posts within 3 days. Use it over raw views, because follower counts change.
- A **breakout** is lift 5x or more. A few posts carry most views, so medians describe the typical post, not what matters.
- Everything is correlation. Trust a lever more when `xe consensus` shows it agreeing in 3 or 4 tests, and most when it shows up within twins (topic and format held roughly equal).
- Scope `aftermath` (replies, reposters, the owner's own answers) follows from reach. Never present it as a cause.
- Check coverage with `xe status` before leaning on judged (`q_`) or conversation fields; a field's `n` says how many posts have it.
- `from_feed` marks posts that went out through the swipe feed. The Insights page compares them with other media posts.

## Show, don't just tell

`xe url twins --where "media_type=video"` prints the UI link for a view. Give that link beside your answer, and name post ids so the owner can open them.

## The owner's corrections

The owner can mark pairs "not twins", correct judged labels, flag feed cards and leave notes (UI Corrections page, `xe feedback`). Every analysis applies them within seconds, and they override the raw data. Read `xe feedback` before building on twins or judged labels, never cite a pair they rejected, and record a correction they give you in chat with `xe notwins A,B --note ...`, `xe fix POST --field q_x --value V` or `xe note --note ...`.

## Upkeep

`lib/refresh.sh` captures new posts and metrics from a signed-in Chrome, `lib/label_new.py` labels them with plan CLIs (Codex, Claude Code), and `xe build` rebuilds the catalog. Setup is in `analytics/README.md`.
