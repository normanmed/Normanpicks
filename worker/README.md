# NormanPicks live-systems Worker

One free Cloudflare Worker + one KV namespace. It receives what a static
site cannot: **comment submissions, reaction votes, newsletter
subscriptions and contact messages**. Plain JS, zero dependencies, no
paid services, no analytics.

Comments are **never public from the Worker**: they wait in KV as
`pending` until the dashboard approves them. Approval returns the record
to the dashboard, which writes it into `data.json` on Publish — the
static site stays the single source of truth for everything public.

## Deploy (one time, free tier)

```bash
cd worker
npx wrangler kv namespace create NP_KV   # paste the id into wrangler.toml
npx wrangler secret put ADMIN_KEY        # choose a long random value
npx wrangler deploy                      # note the workers.dev URL
```

Then, in the dashboard (**Settings → Live services (Worker)**):

| Field | Value |
|---|---|
| Comments & reactions Worker URL | the Worker base URL, no trailing path |
| Newsletter Worker URL | the same base URL |
| Contact Worker URL | the same base URL |
| Worker admin key | the same value given to `wrangler secret put ADMIN_KEY` |

The three URLs are stored in `data.json` (`settings.commentsEndpoint`,
`settings.newsletterEndpoint`, `settings.contactFormEndpoint`). The
**admin key is never stored in data.json** — the dashboard keeps it in
the browser's localStorage only and sends it as the `X-Admin-Key`
header, exactly like the GitHub token model.

Saving those settings and publishing is all it takes: the site's forms
switch on, and the dashboard's Comments / Newsletter / Messages sections
start reading from the Worker automatically. Clear the fields and the
site returns to its honest inactive states.

## API contract

CORS: only `https://normanpicks.pages.dev` and `https://normanpicks.com`
are allowed. All bodies are JSON. Every public POST is honeypot-guarded
(a filled `company_website` field gets a fake success and stores
nothing), length-capped, and best-effort rate-limited per IP.

### Public

| Endpoint | Body / query | Response | Storage |
|---|---|---|---|
| `POST /comment` | `{slug, name, email, body, parentId?, company_website?}` | `{ok, status:"pending"}` | `cmt:<slug>:<ts>:<rand>` |
| `POST /react` | `{slug, emoji}` — emoji ∈ 👍 ❤️ 🔥 🤔 👏 | `{ok, slug, counts}` | `rxn:<slug>` |
| `GET /reactions?slug=` | — | `{ok, slug, counts}` (all five emojis, zero-filled) | reads `rxn:<slug>` |
| `POST /subscribe` | `{email, company_website?}` | `{ok}` or `{ok, already:true}` | `sub:<email-lowercase>` |
| `POST /contact` | `{name, email, subject, body, company_website?}` | `{ok}` | `msg:<ts>:<rand>`, `read:false` |

Legacy tolerance: `POST /` with `{type:"comment"|"reaction", articleSlug, …}`
routes to the same handlers, so older cached pages keep working.

Validation failures return `{ok:false, error}` with HTTP 400
(`bad_slug`, `bad_email`, `name_required`, `body_required`,
`bad_emoji`, `bad_json`); rate excess returns 429 `rate_limited`.

### Admin — header `X-Admin-Key: <ADMIN_KEY>` required (401 without, 503 if the secret is unset)

| Endpoint | Body / query | Response | Effect |
|---|---|---|---|
| `GET /admin/queue` | — | `{ok, comments:[…]}` oldest first | — |
| `POST /admin/moderate` | `{key, action:"approve"\|"reject"}` | approve → `{ok, comment}` (record, `status:"approved"`); reject → `{ok, removed:true}` | deletes the pending `cmt:` entry either way |
| `GET /admin/subscribers` | `?format=csv` for CSV | `{ok, subscribers:[{email, date, source}]}` or `text/csv` | — |
| `DELETE /admin/subscribers?email=` | — | `{ok, removed}` | deletes `sub:<email>` |
| `GET /admin/messages` | — | `{ok, messages:[…]}` newest first | — |
| `POST /admin/messages/read` | `{key, read?}` (default `true`) | `{ok, message}` | sets the `read` flag |

### How the dashboard maps Worker records

- **Comments:** approve in the dashboard → the returned comment is
  inserted into `data.comments` with `slug` mapped to **`articleSlug`**,
  `status:"approved"`, and `verifiedSupporter` set when the name matches
  a verified supporter. It reaches the repo on the next **Save &
  Publish**; the Worker entry is already gone.
- **Newsletter:** the section lists/deletes/exports the Worker's
  subscribers directly; `data.subscribers` is used only when no Worker
  is configured.
- **Messages:** the section shows the Worker's inbox above the manual
  entries and writes read-state back through the Worker; replies still
  go through the owner's mail app (server sending arrives with the
  custom domain).

## Notes

- Reaction counts live only in KV (`rxn:<slug>`); guide pages show the
  static counts from `data.json` as a baseline and replace them with the
  live counts on load when the endpoint is set.
- Nothing in this Worker sends email. Subscriptions are collection
  only, exactly like ShinobuTech's first phase.
