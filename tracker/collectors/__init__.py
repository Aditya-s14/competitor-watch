from . import appstore, playstore, portfolio, website

# source name -> (collector, config key that must be present on the company)
SOURCES = {
    "appstore_api": (appstore.collect_api, "appstore_id"),
    "appstore_page": (appstore.collect_page, "appstore_id"),
    "play_store": (playstore.collect, "play_package"),
    "website": (website.collect, "website"),
    "portfolio": (portfolio.collect, "appstore_id"),
}
