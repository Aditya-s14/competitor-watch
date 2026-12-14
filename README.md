# Competitor Watch: Kuku FM vs Pocket FM

An automated system that tracks competitor pricing and product updates for two direct rivals in Indian audio entertainment. Every day it collects from public sources, stores what changed, and turns the data into a short list of findings, a dashboard, CSV exports and an alert.

<a href="https://aditya-s14.github.io/competitor-watch/docs/story.html"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/story-dark.jpg"><img src="docs/img/story-light.jpg" alt="The story page opens on the three latest price changes as price tags, old price struck through"></picture></a>

**[Open the dashboard](https://aditya-s14.github.io/competitor-watch/docs/)** &nbsp;|&nbsp; **[Read it as a scroll story](https://aditya-s14.github.io/competitor-watch/docs/story.html)** &nbsp;|&nbsp; [![Daily run](https://github.com/Aditya-s14/competitor-watch/actions/workflows/track.yml/badge.svg)](https://github.com/Aditya-s14/competitor-watch/actions/workflows/track.yml)

| 8 | 4 years | 5 to 7 s | 0 | 25 |
|:-:|:-:|:-:|:-:|:-:|
| public sources | of price history | per full run | packages or API keys | tests |

It runs on the Python standard library alone (3.9 or newer), with no server.

```
python3 -m tracker run        # collect, detect changes, rebuild dashboard, write alert digest
open docs/index.html          # the dashboard
python3 -m tracker demo       # watch alerts fire on a simulated price change and app launch
python3 -m unittest discover tests
```

## What it found

These sentences are written by the system itself, from data collected on 14 Dec 2026. They appear at the top of the dashboard and of every alert:

> - The company behind Kuku FM launched 2 new apps in the last 60 days: Kuku Aiva (19 Nov) and Kumiyo (5 Dec).
> - Kuku TV now out-ranks Kuku FM itself for App Store revenue: #18 against #47 among top-grossing Entertainment apps.
> - Pocket FM is the #11 top-grossing Entertainment app on India's App Store. Kuku FM is #47.
> - Kuku FM lists Quarterly Premium at 3 different prices (₹299, ₹499, ₹699), which points to price testing or to tiers sharing one name.

Price history, rebuilt from archived copies of each App Store page back to January 2022:

| Between snapshots | Company | Finding |
|---|---|---|
| Mar → May 2023 | Kuku FM | Premium Yearly went from ₹199/₹399 to ₹899 |
| May → Jul 2023 | Pocket FM | "Get More Coins" pack rose ₹179 → ₹199 (+11%) |
| May 2024 → Jan 2025 | Kuku FM | Free Trial Quarterly rose ₹249 → ₹349 (+40%) |
| 2025 → 2026 | Kuku FM | Quarterly Premium gained ₹499 and ₹699 price points next to ₹299 |
| Nov 2025 → Mar 2026 | Pocket FM | Pocket Premium rose ₹109 → ₹129 (+18%) |

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/prices-dark.jpg"><img src="docs/img/prices-light.jpg" alt="A chapter of the story: Pocket FM's two price rises as tags above a timeline"></picture>

The two monetise differently. Pocket FM sells coins to unlock episodes: eight of its nine purchases are coin packs from ₹9, with one ₹129 subscription. Kuku FM sells both ways: five subscriptions (₹99 monthly, ₹899 yearly, which is ₹75 a month) and, since 2024, eight coin packs from ₹9 to ₹399, the model its rival is built on.

Read together, the data says something no single pricing page would: Kuku is raising subscription prices on its audio app while its growth has moved to a newer video app and a run of fresh launches, and Pocket FM out-earns it on the App Store with small, frequent coin purchases.

Historical dates are bounded by snapshot spacing: a change happened between two snapshots, not on a known day. From here on the tracker runs daily, so new changes are dated to the day.

## Why these two, and why these sources

Kuku FM and Pocket FM sell the same thing to the same audience, so a move by one is a real decision for the other.

Both are app-first businesses that show prices inside the app, so there is no pricing page to scrape. The system reads the places where they are obliged to publish instead:

| Source | What it gives | Why it is reliable |
|---|---|---|
| App Store product page | Named in-app purchases with exact prices, version, release notes | Apple requires it for every app |
| App Store developer account | Every app the company has, with launch dates | A new entry is a launch, often before any press |
| App Store top-grossing chart | Revenue rank, overall and in category | The closest public proxy for revenue |
| App Store lookup API | Title, description, rating | Official JSON |
| Google Play page | In-app price band, last update, what's new, installs | Google requires it |
| Company website | Positioning text and named offers ("3 day trial for ₹1") | First party |
| Google News RSS | Launches, pricing stories, funding | Catches what never reaches a store page |
| Internet Archive | Old copies of the App Store page | Real price history from day one |

Because the sources are app stores, the system works for any consumer app. To check that claim I ran it, with only a config block each, against Netflix, Spotify, Seekho, Cult.fit and HealthifyMe: it captured prices, portfolio and rank for four of them and correctly quarantined Spotify, which sells no subscriptions through the App Store. Adding a company is a block in [config/companies.toml](config/companies.toml).

## How it works

```mermaid
flowchart TD
    cfg["config/companies.toml"] --> col["Collectors<br/>all sources fetched at once"]
    col --> facts["Normalised facts"]
    facts --> health{"Health check"}
    health -- "fields missing" --> q["Quarantined<br/>never compared"]
    health -- "ok" --> snap[("Snapshots in SQLite<br/>stored only when something differs")]
    snap --> diff["Diff engine"] --> changes["Change log with severity"]
    changes --> ins["Insight rules"] --> out["Findings"]
    out --> dash["Dashboard and story<br/>docs/"]
    out --> csv["CSV exports<br/>data/exports/"]
    out --> alert["Alert digest<br/>file, Slack optional"]
```

1. **Collect.** Each collector fetches one source and returns facts in one shape: category (pricing, product, offer, metric), key, value, plus context.
2. **Check health.** A snapshot missing the fields its source should have is quarantined, not diffed.
3. **Store.** A snapshot is written only when it differs from the last one, with the raw page beside it as the audit trail.
4. **Diff.** Consecutive good snapshots are compared; each difference is classified and given a severity.
5. **Explain.** Insight rules turn current data into a few ranked sentences, each linked to its evidence.
6. **Present.** One view of the database is rendered as the dashboard, CSVs and a Markdown digest.

### Code map

| Path | Role |
|---|---|
| [tracker/collectors/](tracker/collectors/) | One file per source; pure parse functions |
| [tracker/diff.py](tracker/diff.py) | Change rules and severity; no I/O |
| [tracker/insights.py](tracker/insights.py) | Finding rules; plain functions, no model |
| [tracker/pipeline.py](tracker/pipeline.py) | Run orchestration, history backfill, replay |
| [tracker/store.py](tracker/store.py) | SQLite schema |
| [tracker/report.py](tracker/report.py), [tracker/dashboard.html](tracker/dashboard.html), [tracker/story.html](tracker/story.html) | Dashboard, story page, exports, digest |
| [tracker/notify.py](tracker/notify.py) | Digest delivery |
| [tests/test_tracker.py](tests/test_tracker.py) | 25 tests on parsers, diff rules, insight rules and safety behaviour |

## Design decisions

**A broken scraper must never look like a competitor's move.** Pages change layout and requests get blocked. If the App Store page parses with no prices, the snapshot is quarantined and the next good one is compared with the last good one. The dashboard shows source health, and the scheduled job fails loudly when most sources break.

**Changes are derived, snapshots are truth.** The change log is a pure function of the snapshot sequence. When a rule improves, `python3 -m tracker rebuild` re-derives the whole log. Replaying is idempotent, so nothing is duplicated or alerted twice.

**Severity reflects what a pricing or product manager would act on.**

| Severity | Trigger |
|---|---|
| High | A listed price changed; an offer changed; a new app appeared on the developer account |
| Medium | An item entered or left the price list; a new price point under an existing name; positioning text changed; a release whose notes describe something new |
| Low | Routine "bug fixes" release |

**A price list is a sample, not a catalogue.** The first run on GitHub's servers proved this the hard way: asked from another network, the same India App Store page returned a different set of Kuku FM's purchases, and the company website showed its overseas trial offer ("7 days for $2") instead of the Indian one ("3 days for ₹1"). Compared naively, that was twelve changes, none of them real. So one absence is never news. An item is reported the first time it is ever seen, re-priced when it comes back at another price, and marked as gone only after 30 days unseen. The current price list is everything seen in the last 30 days at its latest price, which means runs from different places now add to the picture instead of contradicting each other. Offers seen from abroad are kept under their own name.

**Apple lists only top in-app purchases.** An item leaving the list may mean it became less popular, not that it was withdrawn, so even after 30 days unseen that is low severity. When an item returns at a different price it is compared with the last time it was seen. That rule is what caught Pocket Premium going from ₹109 to ₹129 across a gap.

**Findings are rules, not a language model.** Each sentence comes from a small function with a stated condition (a sibling app out-ranking the flagship, a plan listed at three or more prices, an app launched in the last 60 days). They cost nothing to run, give the same answer every time, and each one opens the rows it was computed from. Ranks are only compared within one category.

**Normalise before comparing.** Google Play renders the same date as "Dec 13, 2026" or "13 Dec 2026" depending on the server; without normalising, that flip would be reported as an app update. Ratings, ranks and install counts are stored as time series and never raise alerts. Rewording release notes alone does not fire.

**Compare like with like.** Purchases are classified as subscription or coin pack, and subscriptions are converted to a per-month figure, so a yearly plan can be compared with a monthly one.

**History from day one.** `python3 -m tracker backfill` runs the live parser over Internet Archive copies of the same page, including Apple's older page layout. That is why the dashboard has four years of price history after one day of live runs.

## Built to stay small

The system is meant to run every day for years at no cost, so each part does the least work that still answers the question.

| Choice | Effect |
|---|---|
| Store a snapshot only when something differs from the last one | Storage grows with the number of changes, not the number of runs. A quiet day writes one timestamp. |
| Save the raw page only alongside a stored snapshot; archived history keeps a link, not a copy | The audit trail holds the pages that mattered. The data folder is under 2 MB. |
| Fetch all sources at once; fetch each chart once per run | A full run takes 5 to 7 seconds. |
| Standard library only, SQLite in a file, static HTML | No server, no database service, no dependencies to patch. Hosting is free on GitHub Actions and Pages. |
| Sources chosen so one parser serves every app | Adding a company costs a config block, not a new scraper. |

## The dashboard

[docs/index.html](docs/index.html) is one static file, rebuilt on every run. It is built to be read in ten seconds and explored for ten minutes:

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/dashboard-dark.jpg"><img src="docs/img/dashboard-light.jpg" alt="The dashboard: one-sentence answer, four findings, the two companies side by side and every price on one ruler"></picture>

- one sentence that answers "did a price change?"
- up to four findings, each opening its evidence
- the two companies side by side, with every current price as a dot on one ruler
- a timeline of price changes, app launches and price-list changes since 2022
- four counts (price changes, items added or dropped, app releases, headlines), each opening its own list; a price change opens that item's full price trail

## The story page

[docs/story.html](docs/story.html) tells the same data as a scroll story, for someone who wants the narrative before the detail. It opens on the latest re-prices as price tags, old price struck through. Then one stage stays in view and changes as the reader scrolls: every price on a ruler, each company's re-prices as tags above a timeline, the apps each company has shipped, and revenue rank. The chapters and their wording are generated from the data on every run, and a chapter is left out when its data is missing, so the story stays true as the market moves.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/apps-dark.jpg"><img src="docs/img/apps-light.jpg" alt="A chapter of the story: every app each company has shipped, as tiles"></picture>

## Automation

- **GitHub Actions** ([.github/workflows/track.yml](.github/workflows/track.yml)): runs daily at 09:00 IST, runs the tests, collects, and commits the new data and dashboard back to the repository. Serving `docs/` with GitHub Pages gives a dashboard link that updates itself. Setting a `SLACK_WEBHOOK_URL` secret turns the digest into a Slack message.
- **Local**: [run_daily.sh](run_daily.sh) on cron.

Alerts are marked as sent only after delivery succeeds, so a failed post is retried on the next run.

## Outputs

| File | Use |
|---|---|
| [docs/index.html](docs/index.html) | Dashboard |
| [docs/story.html](docs/story.html) | The same data as a scroll story |
| [data/exports/digest-latest.md](data/exports/digest-latest.md) | Latest alert: findings, then changes, then sources needing attention |
| [data/exports/current_prices.csv](data/exports/current_prices.csv) | Current price list with per-month equivalents |
| [data/exports/changes.csv](data/exports/changes.csv) | Full change log |
| [data/exports/news.csv](data/exports/news.csv) | Tagged headlines |
| data/tracker.db | SQLite database, queryable directly |

## Limits

- Prices are App Store India list prices. In-app prices can differ on Android, on the web, or per user through experiments and promotions; Google Play exposes only a price band.
- Apple shows a sample of about ten purchases per request, not the full catalogue. The tracker accumulates samples over 30 days, so a rarely shown item can still be missed.
- The scheduled run is on GitHub's servers outside India, so the website is read as an overseas visitor sees it. The Indian trial offer is refreshed only by a run from India.
- Revenue rank is iOS only and is a rank, not a revenue figure. On Android-heavy audiences it understates scale.
- Rank and rating history starts on the first live run; only price history could be backfilled.
- Archived history is as dense as the Internet Archive's captures.
- News tagging is keyword-based and will mis-tag some headlines.
- App Store customer reviews were a planned source, but Apple's public review feed returned nothing for these apps, so the system does not claim to read user sentiment.
- Scrapers depend on page markup. The health check contains the damage when markup changes, but a parser fix is still manual.

## What I would build next

1. **Logged-in price capture** on an Android emulator to see actual paywall prices, trial terms and A/B variants.
2. **A language-model step** on top of the rule-based findings, to summarise release notes and news into a weekly brief.
3. **More signals**: review text for complaints about pricing, ad-library creatives for promotional offers, job posts for product direction.
4. **More countries**: both companies list different plans and prices abroad.
