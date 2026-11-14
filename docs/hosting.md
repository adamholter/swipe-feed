# Hosting

The site is a Worker with a D1 database named `DB` and an R2 bucket named `BUCKET`. Build it from `site/`:

```
npm run build      # inlines app.html into dist/server/index.js
npm run validate
```

Migrations are in `site/drizzle/`. Apply new ones when you update: `0003_threads.sql` adds threads. Until it's applied, the feed and posting keep working and only thread actions report that it's missing.

Optional setting: `CAPTION_MAX`, the longest caption the app accepts. The default is 25,000, X Premium's limit. Set it to 280 for an account without Premium. The post sheet shows a count past 280 either way.

Without R2 (some accounts need a payment method to turn it on), bind a Workers KV namespace as `MEDIA` and leave `BUCKET` out. The Worker then keeps media in KV, which holds files up to 25 MB each.

Optional setting: `MANUAL_POST=1`, for when you post to X yourself. Swiping right then opens a sheet with Copy caption, Share video (the phone's share sheet, so you can send it straight to the X app or save it) and Mark as posted. No post request reaches the agent.

## Auth

The Worker refuses to run until `AUTH_MODE` is set, because it trusts identity headers from the platform in front of it. **Without that platform in front, anyone could fake those headers.** Set `OWNER_EMAIL` as well.

| AUTH_MODE | Owner is identified by | Agent is identified by |
|---|---|---|
| `sites` | ChatGPT Sites' signed-in owner header | Sites service token, checked by Sites |
| `cloudflare-access` | Cloudflare Access's email header | `Authorization: Bearer AGENT_TOKEN` |
| `password` | The Worker's own sign-in cookie, from `OWNER_PASSWORD` | `Authorization: Bearer AGENT_TOKEN` |

Media under `/m/` needs the same auth.

## Option C: Cloudflare Workers with a password

No Cloudflare Access (and no payment card). The Worker shows its own sign-in page, and one password works on every device you use.

1. Follow Option B's steps 1 to 3, with `AUTH_MODE = "password"` in `wrangler.toml`.
2. `wrangler secret put OWNER_PASSWORD` with a password of 16 or more characters. A correct password gets a 30-day cookie; changing the password signs every device out.
3. In `.env`, set `AUTH_MODE=password` and `FEED_TOKEN` to the same value as the Worker's `AGENT_TOKEN`.

## Option A: ChatGPT Sites

Copy `site/.openai/hosting.example.json` to `hosting.json`, then deploy with the Sites plugin in Codex. Keep the audience owner-only. Set `AUTH_MODE=sites` and `OWNER_EMAIL` in the Site's environment. Create a Sites service token for `FEED_TOKEN`, and use `AUTH_MODE=sites` in `.env`.

## Option B: Cloudflare Workers

1. Copy `site/wrangler.toml.example` to `wrangler.toml` and create the D1 database and R2 bucket.
2. `wrangler d1 migrations apply swipe-feed`, then `wrangler secret put AGENT_TOKEN`.
3. Build and `wrangler deploy`.
4. **Protect the hostname with Cloudflare Access**, allowing only your email, and add a bypass for `/api/agent/*`.
5. In `.env`, set `AUTH_MODE=cloudflare-access` and `FEED_TOKEN` to the same token.
6. Set `ACCESS_TEAM_DOMAIN` (like `yourteam.cloudflareaccess.com`) and `ACCESS_AUD` (the Access application's Audience tag) in the Worker's vars. The Worker then checks Access's signed token instead of trusting the email header, so a request that skips Access is refused. Until the real values are in, any placeholder for `ACCESS_AUD` keeps the app locked.

This option has been tested only against a local stand-in for the Worker, not on real Cloudflare or Access. Check that a logged-out browser gets refused before trusting it.
