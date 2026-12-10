# NormanPicks

**We research. You save.**

NormanPicks is a Wirecutter-style buying-guide and deals publication in English for the US market — the general companion to the tech-focused ShinobuTech. It is built on the same engine pattern as ShinobuTech: one data file, one dependency-free generator, a truly multi-page static site.

Phase 1 (this build): skeleton, static generator, and pages, with the cleaned sample content from the ASKKAIBAPRO prototype ported in as **drafts**. Nothing is published yet.

## Structure

```
data.json          Single source of truth: settings, categories, brands,
                   products, articles, deals, affiliates, supporters, pages.
build/generate.py  Python stdlib-only static generator.
build/style.css    The whole design. No external assets, no CDN, no trackers.
build/dashboard.html  The Phase 2 admin dashboard (single self-contained
                   page). The generator copies it verbatim to
                   uramon/index.html in both builds.
deploy/            Default build output (generated, git-ignored).
deploy-preview/    Preview build output (generated, git-ignored).
```

## Build

```bash
python3 build/generate.py              # -> deploy/  (published content only)
PREVIEW=1 python3 build/generate.py    # -> deploy-preview/  (drafts too)
```

- The **default build** contains only published content plus all structural and policy pages. While every article and deal is a draft, the homepage shows the hero, the category tiles, an honest empty "Latest guides" state, the methodology strip and the supporters strip.
- **Categories: the full set from the start** (owner decision, 2026-12-08, superseding the earlier "start with 4" plan). All 16 categories exist as real pages from day one, listed on the homepage grid and on the `/categories/` index, and all 16 are in the sitemap. Categories with no published guides render an honest "Guides in research" empty state — description, subcategories, and a link to How We Review — with no fake counts, dates or placeholder guides.
- The **preview build** also renders draft articles and deals. Every draft page carries a visible red "DRAFT — NOT PUBLISHED" banner, and preview pages are `noindex`.
- `sitemap.xml` only ever lists published and structural URLs — never drafts, in either build.
- Affiliate redirect pages under `/go/<slug>/` are generated from the `affiliates` registry in `data.json` (active entries only). The registry starts empty, so no `/go/` pages exist yet.

## Dashboard (Phase 2)

- **Where:** the dashboard is a single self-contained page, `build/dashboard.html`, copied by the generator to **`/uramon/`** in both builds (`deploy/uramon/index.html`, `deploy-preview/uramon/index.html`). It carries a `noindex` meta and never appears in the sitemap. It is a separate, standalone dashboard for this site only — adapted from ShinobuTech's `/uramon/` admin code, not linked to it.
- **Token model:** sign-in is the owner's GitHub **fine-grained personal access token**, scoped to **this repository only** with **Contents: Read and write**. The token is stored only in the browser's local storage and is sent only to `api.github.com`. There are no keys or credentials in the code. The dashboard loads `data.json` through the GitHub Contents API, edits it in memory (unknown fields are preserved verbatim), and saves it back as a commit with a descriptive message; a changed file on GitHub (SHA conflict) produces a clear reload warning instead of overwriting.
- **Sections:** Overview (real counts + site-health checks), Articles (full review editor: status with banner, picks with pick types, per-pick verdict / pros / cons / research scores with basis, table of contents, Markdown body with section templates), Products (prices, editorial rating, image URL, last price check, specs, scores, retailers), Deals, Categories (incl. `iconName` and subcategories), Brands, Affiliate & CPA Registry (drives `/go/<slug>/`; active entries only), Supporters (drives the public supporter wall), Comments (moderation queue over a `comments` array in `data.json` — approve/reject and verified-supporter marking; live submissions arrive with the Phase 3 Worker), Pages (the 8 policy/support pages), Settings (site identity, Ko-fi URL, Amazon tag, VPN protection mode), Backup (export `data.json`; restore with an automatic pre-restore snapshot kept in the browser), Activity log (local to the browser).

## Content rules (non-negotiable)

- **No fake claims, ever.** No invented lab tests, testing hours, addresses, analytics IDs, authors or scores. Research scores are editorial scores and must state their basis (published specifications, manufacturer data, verified owner feedback).
- Articles and deals have a `status`. Nothing renders in the default build unless it is `"published"`, and nothing is published without the owner's approval.
- The affiliate registry starts empty; retailer links are added deliberately, never scraped in.
- Hands-on claims may only appear for products actually bought and tested, and must be labelled as hands-on in the guide.

## Design

Clean editorial layout in the Wirecutter manner: white `#FFFFFF`, ink `#16181D`, deal green `#0E7A4F` for picks, links and buttons, amber `#D97706` used **only** for price-drop tags. Sans headlines (Inter / system stack), hairline borders, sticky header, responsive with a mobile breakpoint. Product photography is not hotlinked: cards render a typographic plate until real, owned product images are added as local assets in the content phase.

## Identity

- Name: **NormanPicks** — Tagline: **We research. You save.**
- Current canonical address: `https://normanpicks.pages.dev` (`settings.baseUrl` — canonical/sitemap/robots/feed all derive from it, so Search Console verifies the real live site). Planned custom domain: `normanpicks.com` (not bought yet); after buying/connecting it, change `baseUrl` in the dashboard Settings, re-verify in Google Search Console and Bing Webmaster Tools, and resubmit the sitemap.
- Digital products & subscriptions: top-level `commerce` in `data.json` (separate from the affiliate `products`), managed in the dashboard's "Digital products & subscriptions" section. Ships disabled and empty — no shop section, cards or platform scripts render until enabled with a valid product. When live, the shop is a section on the existing `/digital/` hub, and `[[digital:slug]]` tokens embed buy cards in articles.
- Settings live in `data.json` (`settings`): no postal address, no analytics ID, `amazonTag` and `kofiUrl` start empty and are set by the owner. `vpnProtection` is recorded as data (`enabled: true, mode: "clicks"`) — the click-protection layer itself is a later phase, not part of Phase 1.

## Phase plan

1. **Phase 1 — skeleton + generator + pages** (this build), sample content as cleaned drafts.
2. **Phase 2 — dashboard** (built): a standalone admin at `/uramon/`, adapted from ShinobuTech's dashboard code, saving to this repo's `data.json` via the GitHub Contents API. See the Dashboard section above.
3. **Phase 3 — live systems**: internal pre-moderated comments (ShinobuTech model), newsletter collection, and the VPN/proxy click-protection layer on `/go/` links (free Cloudflare layers only; click protection by default, full-block mode switchable from the dashboard).
4. **Phase 4 — deploy + real content** (in progress): Cloudflare Pages project `normanpicks` created 2026-12-08 and connected to this repo (build command `python3 build/generate.py`, output `deploy`, production branch `main`) — live at https://normanpicks.pages.dev/. Then live verification, and the first real researched guides — each approved by the owner before publication.
