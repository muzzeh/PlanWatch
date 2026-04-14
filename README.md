# PlanWatch

Automated planning application tracker for South East England (and beyond).
Scrapes Idox-based council portals daily, shortlists applications against
your criteria, and tracks each one through to decision.

---

## Features

- Scrapes **39 South East England councils** (all on Idox)
- Configurable **shortlist criteria** — use class, app type, scale, keywords
- **Status tracking** every 4 hours until decision
- **Email & Slack notifications** on new shortlist hits and status changes
- **REST API** for dashboard / integrations
- **PostgreSQL** persistence with full status history

---

## Quick start

### 1. Prerequisites
- Python 3.12+
- PostgreSQL (or use Docker)
- Git

### 2. Clone & install

```bash
git clone https://github.com/yourorg/planwatch.git
cd planwatch
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Configure

Edit `config.py` to set:
- Which councils to scrape (`COUNCILS` list — flip `active=False` to skip any)
- Shortlist criteria (`ShortlistCriteria`)
- Notification settings

Create a `.env` file for secrets:
```
DATABASE_URL=postgresql://planwatch:password@localhost:5432/planwatch
SMTP_PASSWORD=your_sendgrid_api_key
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/xxx/yyy/zzz
```

### 4. Set up the database

```bash
# Create the database
createdb planwatch

# Run migrations
alembic upgrade head
```

### 5. Run

**API server**
```bash
uvicorn api:app --reload
# Docs → http://localhost:8000/docs
```

**Scheduler** (scraping + status checks)
```bash
python scheduler.py
```

### 6. Docker (all-in-one)

```bash
docker-compose up -d
```
This starts PostgreSQL, the API, and the scheduler together.

---

## Project structure

```
planwatch/
├── config.py           — councils list, shortlist criteria, schedule
├── models.py           — SQLAlchemy DB models
├── filters.py          — shortlisting / use class detection engine
├── notifications.py    — email & Slack alerts
├── scheduler.py        — APScheduler jobs (scrape + status check)
├── api.py              — FastAPI REST API
├── scraper/
│   └── idox.py         — Idox portal scraper (covers ~60% of English LPAs)
├── requirements.txt
├── Dockerfile
└── docker-compose.yml
```

---

## Adding more councils

In `config.py`, add a new `Council` entry to `COUNCILS`:

```python
Council(
    name="Sevenoaks District Council",
    short_name="SE",
    base_url="https://pa.sevenoaks.gov.uk",
    platform="idox",
    region="South East",
)
```

If a council uses Northgate or a bespoke system, set `platform="northgate"`
and add a corresponding scraper class in `scraper/`.

---

## Extending the shortlist criteria

Edit `ShortlistCriteria` in `config.py`:

```python
ShortlistCriteria(
    use_classes=["C3", "E(g)", "B2", "B8"],
    min_residential_units=10,
    min_floorspace_sqm=500,
    keywords=["residential", "warehouse", "data centre"],
    exclude_keywords=["householder", "advertisement"],
)
```

---

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/stats` | Dashboard summary stats |
| GET | `/applications` | List applications (filterable) |
| GET | `/applications/{id}` | Single application detail |
| GET | `/applications/{id}/history` | Status change timeline |
| PATCH | `/applications/{id}/notes` | Add internal notes |
| GET | `/scrape-runs` | Scrape run log |
| POST | `/trigger-scrape` | Trigger a manual scrape |
| POST | `/trigger-status-check` | Trigger a status check |

Full interactive docs at `http://localhost:8000/docs`

---

## Notifications

**Email** — configure an SMTP server (SendGrid recommended).
Set `SMTP_PASSWORD` in `.env`.

**Slack** — create an Incoming Webhook in your Slack workspace.
Set `SLACK_WEBHOOK_URL` in `.env` and set `slack_enabled=True` in `config.py`.

---

## Notes on scraping

- The scraper uses a polite **2-second delay** between requests by default (`REQUEST_DELAY_SECS` in `config.py`)
- All planning registers are **public information** — scraping them is standard practice
- Include a real contact email in the `User-Agent` string (already configured) as good practice
- If a council changes its Idox version, you may need to update the CSS selectors in `scraper/idox.py`

---

## Roadmap ideas

- [ ] Planning Inspectorate API integration (appeal tracking)
- [ ] PDF parsing of decision notices (extract conditions)
- [ ] Postcode → geography mapping (plot on map)
- [ ] Weekly digest email
- [ ] Midlands / South West council packs
- [ ] Webhook outbound (push to Airtable, Notion, etc.)
