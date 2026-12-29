from __future__ import annotations

import logging
import os
import secrets
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

logger = logging.getLogger(__name__)


def _get_env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name, default)
    if value in (None, ""):
        logger.warning("WARNING: %s not set - using fallback mode", name)
    return value

# The date someone last compared PRICES with its sources. Shown in the app.
PRICES_CHECKED = "2026-12-29"

_MTA_FARES = "https://www.mta.info/fares-tolls/subway-bus"
_CITIBIKE = "https://citibikenyc.com/pricing"


def _price(label, amount, unit, source_url, *, note="", verified=True, checked=PRICES_CHECKED):
    return {
        "label": label,
        "amount": amount,
        "unit": unit,
        "source_url": source_url,
        "checked": checked,
        # False means the operator's own page did not confirm it. The app labels it an estimate.
        "verified": verified,
        "note": note,
    }


def _parking(borough, amount):
    return _price(
        f"Parking in {borough}", amount, "a day", None, verified=False, note="Rough planning figure with no published source."
    )


# The only place prices live. Update the amount, source and date together, then PRICES_CHECKED.
PRICES = {
    "transit_ride": _price("Subway or local bus ride", 3.00, "a ride", _MTA_FARES),
    "transit_weekly_cap": _price(
        "Subway and local bus weekly cap", 35.00, "in 7 days", _MTA_FARES, note="Rolling 7 days on the same card or device."
    ),
    "citibike_annual": _price("Citi Bike annual membership", 239.00, "a year", _CITIBIKE, note="Billed once, up front."),
    "citibike_member_overage": _price(
        "Citi Bike member extra time", 0.27, "a minute", _CITIBIKE, note="Classic bike, after 45 minutes."
    ),
    "citibike_single_ride": _price("Citi Bike single ride", 4.99, "a ride", _CITIBIKE, note="Classic bike, up to 30 minutes."),
    "citibike_day_pass": _price("Citi Bike day pass", 25.00, "a day", _CITIBIKE, note="Classic bike rides up to 30 minutes."),
    "citibike_casual_overage": _price(
        "Citi Bike non-member extra time", 0.41, "a minute", _CITIBIKE, note="Classic bike, after 30 minutes."
    ),
    "congestion_toll": _price(
        "Congestion Relief Zone toll",
        9.00,
        "a day",
        "https://www.mta.info/fares-tolls/tolls/congestion-relief-zone/about",
        note="Car with E-ZPass, peak hours, Manhattan at or below 60 St.",
    ),
    "mta_bridge_toll": _price(
        "Verrazzano and other major MTA crossings",
        7.46,
        "each way",
        "https://www.mta.info/fares-tolls/tolls/vehicle-types",
        note="Car with a New York E-ZPass. Staten Island residents pay less.",
    ),
    "port_authority_toll": _price(
        "Port Authority bridges and tunnels",
        16.79,
        "entering New York",
        "https://www.panynj.gov/bridges-tunnels/en/tolls.html",
        verified=False,
        note="Car with E-ZPass, peak hours. From December 2025 and 2026 news reports; the official page could not be read.",
    ),
    "gas_gallon": _price(
        "Regular gas in New York City",
        3.38,
        "a gallon",
        "https://www.eia.gov/petroleum/gasdiesel/",
        note="U.S. Energy Information Administration average for the week of December 21, 2026.",
    ),
    "parking_manhattan": _parking("Manhattan", 40.00),
    "parking_brooklyn": _parking("Brooklyn", 15.00),
    "parking_queens": _parking("Queens", 12.00),
    "parking_bronx": _parking("the Bronx", 10.00),
    "parking_staten_island": _parking("Staten Island", 8.00),
}

# Announced or reported changes that PRICES does not include yet.
UPCOMING_PRICE_CHANGES = [
    {
        "text": "January 3, 2027: Port Authority peak E-ZPass toll reported to rise to $17.67.",
        "source_url": "https://www.timeout.com/newyork/news/port-authority-is-jacking-up-tolls-and-fares-next-yearwhat-ny-and-nj-drivers-need-to-know-122326",
    },
    {
        "text": "January 19, 2027: Citi Bike member e-bike rides up to 45 minutes reported to be capped at $3.65.",
        "source_url": "https://abc7ny.com/post/nyc-citi-bike-caps-member-fares-365-freezes-prices-2029/20070440/",
    },
    {
        "text": "Around April 2027: MTA fare and toll increase expected. The new amounts are not confirmed here.",
        "source_url": "https://ny1.com/nyc/all-boroughs/traffic_and_transit/2026/12/16/some-mta-board-members-question-fare-increase-amid-affordability-concerns",
    },
]


class Config:
    PRODUCTION = os.getenv("FLASK_ENV", "development") == "production"
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY")
    if not SECRET_KEY:
        if PRODUCTION:
            raise RuntimeError("Set FLASK_SECRET_KEY before starting in production.")
        SECRET_KEY = secrets.token_hex(32)
    OFFLINE = os.getenv("COMMUTESMART_OFFLINE", "0") == "1"
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{(BASE_DIR / 'commutesmart.db').as_posix()}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    DEBUG = False
    GOOGLE_MAPS_API_KEY = None if OFFLINE else _get_env("GOOGLE_MAPS_API_KEY")
    NEWSAPI_KEY = None if OFFLINE else _get_env("NEWSAPI_KEY")
    COLLECT_API_KEY = None if OFFLINE else _get_env("COLLECT_API_KEY")
    OPENAI_API_KEY = None if OFFLINE else _get_env("OPENAI_API_KEY")
    SESSION_COOKIE_NAME = "commutesmart_session"
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600
    SESSION_COOKIE_SECURE = PRODUCTION
    REMEMBER_COOKIE_SECURE = PRODUCTION
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(seconds=86400)

    # Every amount below comes from PRICES, so update it there.
    OMNY_PER_RIDE = PRICES["transit_ride"]["amount"]
    OMNY_WEEKLY_CAP = PRICES["transit_weekly_cap"]["amount"]

    CITIBIKE_ANNUAL = PRICES["citibike_annual"]["amount"]
    CITIBIKE_MEMBER_OVERAGE = PRICES["citibike_member_overage"]["amount"]
    CITIBIKE_MEMBER_MINUTES = 45
    CITIBIKE_SINGLE_RIDE = PRICES["citibike_single_ride"]["amount"]
    CITIBIKE_DAY_PASS = PRICES["citibike_day_pass"]["amount"]
    CITIBIKE_CASUAL_OVERAGE = PRICES["citibike_casual_overage"]["amount"]
    CITIBIKE_CASUAL_MINUTES = 30

    # E-ZPass passenger-car rates.
    TOLLS = {
        "holland_tunnel": PRICES["port_authority_toll"]["amount"],
        "lincoln_tunnel": PRICES["port_authority_toll"]["amount"],
        "george_washington": PRICES["port_authority_toll"]["amount"],
        "goethals": PRICES["port_authority_toll"]["amount"],
        "battery_tunnel": PRICES["mta_bridge_toll"]["amount"],
        "midtown_tunnel": PRICES["mta_bridge_toll"]["amount"],
        "verrazano": PRICES["mta_bridge_toll"]["amount"],
        "congestion_pricing_enter_manhattan": PRICES["congestion_toll"]["amount"],
    }

    DEFAULT_GAS_PRICE_NYC = PRICES["gas_gallon"]["amount"]
    DEFAULT_MPG = 28.0
    PARKING_ESTIMATES = {
        "manhattan": PRICES["parking_manhattan"]["amount"],
        "brooklyn": PRICES["parking_brooklyn"]["amount"],
        "queens": PRICES["parking_queens"]["amount"],
        "bronx": PRICES["parking_bronx"]["amount"],
        "staten_island": PRICES["parking_staten_island"]["amount"],
    }

    # A new profile starts at the most a subway and local bus rider can pay in a week.
    DEFAULT_WEEKLY_BUDGET = OMNY_WEEKLY_CAP

    DAILY_AI_CALL_LIMIT = 50
    MAPS_CACHE_DURATION = 1800
    MTA_SUBWAY_CACHE_DURATION = 60
    MTA_BUS_CACHE_DURATION = 60
    CITIBIKE_CACHE_DURATION = 30
    NEWS_CACHE_DURATION = 3600
    GAS_CACHE_DURATION = 21600
    AI_CACHE_DURATION = 600

    DEFAULT_SCHOOLS = [
        {
            "name": "The City College of New York",
            "address": "160 Convent Ave, New York, NY 10031",
        },
        {
            "name": "Brooklyn College",
            "address": "2900 Bedford Ave, Brooklyn, NY 11210",
        },
        {
            "name": "Queens College",
            "address": "65-30 Kissena Blvd, Queens, NY 11367",
        },
        {
            "name": "Baruch College",
            "address": "55 Lexington Ave, New York, NY 10010",
        },
        {
            "name": "Hunter College",
            "address": "695 Park Ave, New York, NY 10065",
        },
        {
            "name": "City Tech",
            "address": "300 Jay St, Brooklyn, NY 11201",
        },
        {
            "name": "Lehman College",
            "address": "250 Bedford Park Blvd W, Bronx, NY 10468",
        },
        {
            "name": "College of Staten Island",
            "address": "2800 Victory Blvd, Staten Island, NY 10314",
        },
        {
            "name": "Medgar Evers College",
            "address": "1650 Bedford Ave, Brooklyn, NY 11225",
        },
        {
            "name": "York College",
            "address": "94-20 Guy R Brewer Blvd, Jamaica, NY 11451",
        },
    ]

    FALLBACK_NEWS = [
        {
            "title": "Fair Fares NYC",
            "summary": "Half-price subway and bus fares for eligible New Yorkers.",
            "url": "https://www.nyc.gov/site/fairfares/index.page",
            "published_at": "Always available",
        },
        {
            "title": "CUNY ASAP Transit Support",
            "summary": "Academic support programs that can include transit fare help for eligible students.",
            "url": "https://www.cuny.edu/about/administration/offices/undergraduate-studies/asap/",
            "published_at": "Program resource",
        },
        {
            "title": "NYC Commuter Benefits",
            "summary": "Pre-tax commuter savings options for students who also work.",
            "url": "https://www.nyc.gov/site/olr/commuter-benefits/commuter-benefits.page",
            "published_at": "Program resource",
        },
    ]


def missing_env_keys() -> list[str]:
    keys = [
        "FLASK_SECRET_KEY",
        "GOOGLE_MAPS_API_KEY",
        "NEWSAPI_KEY",
        "COLLECT_API_KEY",
        "OPENAI_API_KEY",
    ]
    return [key for key in keys if not os.getenv(key)]
