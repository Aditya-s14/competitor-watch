# Competitor Watch: Kuku FM vs Pocket FM

An automated system that tracks competitor pricing and product updates, built for two direct rivals in Indian audio entertainment. It collects from public sources on a schedule, stores every observation, detects what changed, and presents it as a dashboard, CSV exports and an alert digest.

It runs on the Python standard library alone (Python 3.9 or newer): no packages to install, no API keys.

```
python3 -m tracker run        # collect, detect changes, rebuild dashboard, write alert digest
open docs/index.html          # the dashboard
python3 -m tracker demo       # see an alert fire on a simulated price change (touches nothing real)
python3 -m unittest discover tests
```

## What it found

The repository already contains real data: a live run on 14 Dec 2026 plus 31 archived snapshots going back to January 2022.

| When (between snapshots) | Company | Finding |
|---|---|---|
| Mar → May 2023 | Kuku FM | Premium Yearly went from ₹199/₹399 to ₹899 |
| May 2024 → Jan 2025 | Kuku FM | Free Trial Quarterly rose ₹249 → ₹349 (+40%) |
| 2025 → 2026 | Kuku FM | Quarterly Premium gained ₹499 and ₹699 price points next to ₹299 |
| Nov 2025 → Apr 2026 | Pocket FM | Pocket Premium rose ₹109 → ₹129 (+18%) |
| 2022 → 2023 | Pocket FM | Smaller coin packs appeared in the top list: ₹9 from Apr 2022, then ₹19, ₹39 and ₹79 from Sep 2023 |

Today the two monetise differently. Kuku FM is subscription-led (₹99 monthly, ₹899 yearly, which works out to ₹75 a month). Pocket FM is pay-per-episode: eight of its nine top purchases are coin packs starting at ₹9, with one ₹129 subscription.

Dates are bounded by snapshot spacing: a change is known to have happened between two snapshots, not on a specific day. From here on the tracker runs daily, so new changes are dated to the day.

## Why these two, and why these sources

Kuku FM and Pocket FM sell the same thing to the same audience, so a price move by one is a real decision for the other.

Both are app-first businesses that show prices inside the app, so there is no public pricing page to scrape. The system uses the places where they are obliged to publish instead:

| Source | What it gives | Why it is reliable |
|---|---|---|
| App Store product page | Named in-app purchases with exact prices, version, release notes | Apple requires it for every app |
| App Store lookup API | Title, description, rating, rating count | Official JSON |
| Google Play page | In-app price band, last update, what's new, installs, rating | Google requires it |
| Company website | Positioning text, plus named offers such as "3 day trial for ₹1" | First party |
| Google News RSS | Launches, pricing stories, funding, tagged by keyword | Catches what never reaches a pricing page |
| Internet Archive | Old copies of the App Store page | Real history from day one |

Because the sources are app stores, the system works for any consumer app. Adding Netflix, Spotify or Cult.fit is a block in [config/companies.toml](config/companies.toml), with no code changes.

## How it works

```
config/companies.toml
        │
        ▼
   collectors ──► raw archive (gzip of every response, data/raw/)
        │
        ▼
 normalised facts ──► health check ──► snapshots (SQLite)
                                            │
                                            ▼
                                      diff engine ──► changes
                                                         │
                         ┌───────────────────────────────┼──────────────────┐
                         ▼                               ▼                  ▼
                 docs/index.html                data/exports/*.csv     alert digest
                                                                    (file, Slack optional)
```

1. **Collect.** Each collector fetches one source and returns facts in one shape: category (pricing, product, offer, metric), key, value, plus context.
2. **Archive.** The raw response is saved, so any number can be traced to the bytes it came from and parsers can be re-run on old pages.
3. **Check health.** A snapshot missing the fields its source should have is quarantined, not diffed.
4. **Diff.** Consecutive good snapshots are compared and each difference is classified and given a severity.
5. **Present.** One view of the database is rendered as the dashboard, CSVs and a Markdown digest.

### Code map

| Path | Role |
|---|---|
| [tracker/collectors/](tracker/collectors/) | One file per source; pure parse functions |
| [tracker/diff.py](tracker/diff.py) | Change rules and severity; no I/O |
| [tracker/pipeline.py](tracker/pipeline.py) | Run orchestration, history backfill, replay |
| [tracker/store.py](tracker/store.py) | SQLite schema |
| [tracker/report.py](tracker/report.py), [tracker/dashboard.html](tracker/dashboard.html) | Dashboard, exports, digest |
| [tracker/notify.py](tracker/notify.py) | Digest delivery |
| [tests/test_tracker.py](tests/test_tracker.py) | 18 tests on parsers, diff rules and safety behaviour |

## Design decisions

**A broken scraper must never look like a competitor's move.** Pages change layout and requests get blocked. If the App Store page parses with no prices, the snapshot is marked suspect and skipped, and the next good snapshot is compared with the last good one. The dashboard shows source health, and the scheduled job fails loudly when most sources break.

**Changes are derived, snapshots are truth.** The change log is a pure function of the snapshot sequence. When a rule improves, `python3 -m tracker rebuild` re-derives the whole log. Replaying is idempotent, so nothing is duplicated or alerted twice.

**Severity reflects what a pricing manager would act on.**

| Severity | Trigger |
|---|---|
| High | A listed price changed; an offer changed |
| Medium | An item entered or left the list; a new price point under an existing name; positioning text changed; a release whose notes describe something new |
| Low | Routine "bug fixes" release |

**Apple lists only top in-app purchases.** An item leaving the list may mean it became less popular, not that it was withdrawn, so that is medium, not high. When an item returns at a different price, it is compared with the last time it was seen. That rule is what caught Pocket Premium going from ₹109 to ₹129 across a gap.

**Normalise before comparing.** Google Play renders the same date as "Dec 13, 2026" or "13 Dec 2026" depending on the server; without normalising, that flip would be reported as an app update. Ratings and install counts are stored as time series and never raise alerts. Release notes are context, so rewording them alone does not fire.

**Compare like with like.** Purchases are classified as subscription or coin pack, and subscriptions are converted to a per-month figure, so a yearly plan can be compared with a monthly one.

**History from day one.** `python3 -m tracker backfill` runs the live parser over Internet Archive copies of the same page, including Apple's older page layout. This is why the dashboard has four years of price history after a single live run.

## Automation

- **GitHub Actions** ([.github/workflows/track.yml](.github/workflows/track.yml)): runs daily at 09:00 IST, runs the tests, collects, commits the new data and dashboard back to the repository. Serving `docs/` with GitHub Pages gives a dashboard URL that updates itself. Setting a `SLACK_WEBHOOK_URL` secret turns the digest into a Slack message.
- **Local**: [run_daily.sh](run_daily.sh) on cron.

Alerts are marked as sent only after delivery succeeds, so a failed post is retried on the next run.

## Outputs

| File | Use |
|---|---|
| [docs/index.html](docs/index.html) | Dashboard: head-to-head, price lists, price history, change log, news, source health |
| [data/exports/current_prices.csv](data/exports/current_prices.csv) | Current price list with per-month equivalents |
| [data/exports/changes.csv](data/exports/changes.csv) | Full change log |
| [data/exports/news.csv](data/exports/news.csv) | Tagged headlines |
| [data/exports/digest-latest.md](data/exports/digest-latest.md) | Latest alert digest |
| data/tracker.db | SQLite database, queryable directly |

## Limits

- Prices are App Store India list prices. In-app prices can differ on Android, on the web, or per user through experiments and promotions; Google Play exposes only a price band.
- Apple shows the top ten or so purchases, not the full catalogue.
- Archived history is as dense as the Internet Archive's captures: roughly quarterly here.
- News tagging is keyword-based and will mis-tag some headlines.
- Scrapers depend on page markup. The health check contains the damage when markup changes, but a parser fix is still manual.

## What I would build next

1. **Logged-in price capture** on an Android emulator to see actual paywall prices, trial terms and A/B variants.
2. **An LLM step** to summarise release notes and news into a weekly brief and to classify headlines better than keywords.
3. **More signals**: review text for complaints about pricing, ad-library creatives for promotional offers, job posts for product direction.
4. **More countries**, since both companies price differently in the US.
