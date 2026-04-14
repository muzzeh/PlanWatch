"""
PlanWatch configuration.
Add / remove councils from COUNCILS list to adjust coverage.
All South East England councils using Idox planning software are pre-populated.
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Council:
    name: str
    short_name: str          # used in application refs
    base_url: str            # root of the Idox planning portal
    platform: str = "idox"   # idox | northgate | bespoke
    region: str = "South East"
    active: bool = True


# ── South East England – Idox councils ──────────────────────────────────────
COUNCILS: list[Council] = [
    # Surrey
    Council("Guildford Borough Council",        "GU",  "https://www.guildford.gov.uk/planning"),
    Council("Waverley Borough Council",          "WAV", "https://planning.waverley.gov.uk"),
    Council("Mole Valley District Council",      "MO",  "https://www.molevalley.gov.uk/planning"),
    Council("Reigate & Banstead Borough Council","RB",  "https://reigate-banstead.gov.uk/planning"),
    Council("Elmbridge Borough Council",         "ELM", "https://www.elmbridge.gov.uk/planning"),
    Council("Epsom & Ewell Borough Council",     "EP",  "https://www.epsom-ewell.gov.uk/planning"),
    Council("Woking Borough Council",            "WO",  "https://www.woking.gov.uk/planning"),
    Council("Surrey Heath Borough Council",      "SH",  "https://www.surreyheath.gov.uk/planning"),
    Council("Tandridge District Council",        "TA",  "https://www.tandridge.gov.uk/planning"),
    Council("Spelthorne Borough Council",        "SP",  "https://www.spelthorne.gov.uk/planning"),
    # Kent
    Council("Maidstone Borough Council",         "MD",  "https://www.maidstone.gov.uk/planning"),
    Council("Canterbury City Council",           "CA",  "https://www.canterbury.gov.uk/planning"),
    Council("Tunbridge Wells Borough Council",   "TW",  "https://www.tunbridgewells.gov.uk/planning"),
    Council("Ashford Borough Council",           "AE",  "https://www.ashford.gov.uk/planning"),
    Council("Folkestone & Hythe District Council","FH", "https://www.folkestone-hythe.gov.uk/planning"),
    Council("Dover District Council",            "DO",  "https://www.dover.gov.uk/planning"),
    Council("Thanet District Council",           "TH",  "https://www.thanet.gov.uk/planning"),
    Council("Swale Borough Council",             "SW",  "https://www.swale.gov.uk/planning"),
    Council("Tonbridge & Malling Borough Council","TM", "https://www.tmbc.gov.uk/planning"),
    Council("Sevenoaks District Council",        "SE",  "https://www.sevenoaks.gov.uk/planning"),
    # East & West Sussex
    Council("Brighton & Hove City Council",      "BH",  "https://www.brighton-hove.gov.uk/planning"),
    Council("Crawley Borough Council",           "CW",  "https://www.crawley.gov.uk/planning"),
    Council("Worthing Borough Council",          "WB",  "https://www.adur-worthing.gov.uk/planning"),
    Council("Horsham District Council",          "HR",  "https://www.horsham.gov.uk/planning"),
    Council("Mid Sussex District Council",       "MS",  "https://www.midsussex.gov.uk/planning"),
    Council("Lewes District Council",            "LE",  "https://www.lewes-eastbourne.gov.uk/planning"),
    Council("Rother District Council",           "RO",  "https://www.rother.gov.uk/planning"),
    Council("Hastings Borough Council",          "HB",  "https://www.hastings.gov.uk/planning"),
    # Berkshire (unitary)
    Council("Reading Borough Council",           "RG",  "https://www.reading.gov.uk/planning"),
    Council("Wokingham Borough Council",         "WO2", "https://www.wokingham.gov.uk/planning"),
    Council("Bracknell Forest Council",          "BR",  "https://www.bracknell-forest.gov.uk/planning"),
    Council("Windsor & Maidenhead RBWM",         "WM",  "https://www.rbwm.gov.uk/planning"),
    Council("Slough Borough Council",            "SL",  "https://www.slough.gov.uk/planning"),
    Council("West Berkshire Council",            "WB2", "https://www.westberks.gov.uk/planning"),
    # Hampshire
    Council("Winchester City Council",           "WI",  "https://www.winchester.gov.uk/planning"),
    Council("Basingstoke & Deane Borough Council","BD", "https://www.basingstoke.gov.uk/planning"),
    Council("East Hampshire District Council",   "EH",  "https://www.easthants.gov.uk/planning"),
    Council("Fareham Borough Council",           "FA",  "https://www.fareham.gov.uk/planning"),
    Council("Eastleigh Borough Council",         "EL",  "https://www.eastleigh.gov.uk/planning"),
]


# ── Shortlist criteria ───────────────────────────────────────────────────────
@dataclass
class ShortlistCriteria:
    use_classes: list[str] = field(default_factory=lambda: [
        "C3",        # Residential
        "E(g)",      # Office / R&D / Light industrial
        "B2",        # General industrial
        "B8",        # Storage & distribution
        "C1",        # Hotels
        "Sui Generis",
    ])
    application_types: list[str] = field(default_factory=lambda: [
        "Full",
        "Outline",
        "Prior Approval",
        "Reserved Matters",
        "Change of Use",
    ])
    min_residential_units: int = 10
    min_floorspace_sqm: int = 500
    keywords: list[str] = field(default_factory=lambda: [
        "residential", "dwelling", "apartment", "flat", "unit",
        "warehouse", "logistics", "distribution",
        "office", "research", "data centre",
        "hotel", "aparthotel",
        "industrial", "manufacturing",
    ])
    exclude_keywords: list[str] = field(default_factory=lambda: [
        "householder", "listed building consent", "advertisement",
        "tree preservation", "prior notification telecoms",
    ])


# ── Notification settings ────────────────────────────────────────────────────
@dataclass
class NotificationSettings:
    email_enabled: bool = True
    email_recipients: list[str] = field(default_factory=lambda: ["alerts@yourcompany.com"])
    slack_enabled: bool = False
    slack_webhook_url: str = ""           # set via env var SLACK_WEBHOOK_URL
    smtp_host: str = "smtp.sendgrid.net"
    smtp_port: int = 587
    smtp_user: str = "apikey"
    smtp_password: str = ""               # set via env var SMTP_PASSWORD


# ── Schedule ─────────────────────────────────────────────────────────────────
SCRAPE_SCHEDULE_CRON = "0 7 * * *"       # 07:00 daily
STATUS_CHECK_CRON    = "0 */4 * * *"     # every 4 hours
LOOKBACK_DAYS        = 2                  # re-check last N days on each run
REQUEST_DELAY_SECS   = 2.0               # polite delay between requests


# ── Database ─────────────────────────────────────────────────────────────────
DATABASE_URL = "postgresql://planwatch:password@localhost:5432/planwatch"
# For SQLite during development:
# DATABASE_URL = "sqlite:///./planwatch.db"
