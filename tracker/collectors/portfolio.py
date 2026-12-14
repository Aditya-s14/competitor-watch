"""The competitor's whole app portfolio, and where each app sits in the charts.

Pricing pages show what a company charges today. Its developer account shows
where it is going: a new app in the list is a product launch, often visible
here before any press coverage. Top-grossing rank is the closest public proxy
for revenue, so it shows which bets are paying off.
"""
import json

from ..http import fetch
from .common import fact

_charts = {}  # url -> {app id: rank}; charts are shared by all companies in a run


def chart(country, kind, genre, settings):
    url = f"https://itunes.apple.com/{country}/rss/top{kind}applications/limit=200"
    url += (f"/genre={genre}" if genre else "") + "/json"
    if url not in _charts:
        entries = json.loads(fetch(url, settings.get("user_agent", "Mozilla/5.0"),
                                   settings.get("request_timeout", 30)))["feed"].get("entry", [])
        _charts[url] = {e["id"]["attributes"]["im:id"]: i + 1 for i, e in enumerate(entries)}
    return _charts[url]


def parse(lookup_text, ranks=lambda app_id, genre: (None, None)):
    apps = [r for r in json.loads(lookup_text).get("results", []) if r.get("wrapperType") == "software"]
    facts = []
    for a in sorted(apps, key=lambda a: a.get("releaseDate", "")):
        app_id = str(a["trackId"])
        facts.append(fact("product", f"app:{app_id}", a["trackName"], a["trackName"],
                          {"released": a.get("releaseDate", "")[:10], "genre": a.get("primaryGenreName")}))
        overall, in_genre = ranks(app_id, a.get("primaryGenreId"))
        # Ranks and rating counts move daily: metrics, never alerts. None = outside the top 100.
        facts.append(fact("metric", f"gross_rank:{app_id}", "Top-grossing rank", overall))
        facts.append(fact("metric", f"gross_genre_rank:{app_id}", "Top-grossing rank in category", in_genre))
        facts.append(fact("metric", f"ratings:{app_id}", "Ratings", a.get("userRatingCount") or 0))
    return facts


def collect(company, settings):
    country = settings.get("country", "in")
    ua, timeout = settings.get("user_agent", "Mozilla/5.0"), settings.get("request_timeout", 30)
    app = json.loads(fetch(f"https://itunes.apple.com/lookup?id={company['appstore_id']}&country={country}",
                           ua, timeout))["results"][0]
    url = (f"https://itunes.apple.com/lookup?id={app['artistId']}&entity=software"
           f"&country={country}&limit=200")
    text = fetch(url, ua, timeout)

    def ranks(app_id, genre):
        return (chart(country, "grossing", None, settings).get(app_id),
                chart(country, "grossing", genre, settings).get(app_id) if genre else None)

    return url, text, parse(text, ranks)
