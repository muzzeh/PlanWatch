"""
PlanWatch — Scheduler
Runs two recurring jobs:
  1. daily_scrape     — scrapes all active councils for new applications
  2. status_check     — re-polls tracked applications for status changes

Run with:  python -m planwatch.scheduler
Or via Docker: the Dockerfile CMD invokes this directly.
"""

import asyncio
import logging
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from config import (
    COUNCILS, DATABASE_URL, LOOKBACK_DAYS,
    SCRAPE_SCHEDULE_CRON, STATUS_CHECK_CRON,
    ShortlistCriteria, NotificationSettings,
)
from filters import filter_applications
from models import (
    ApplicationStatus, PlanningApplication, ScrapeRun, StatusChange,
)
from notifications import Notifier
from scraper.idox import get_scraper

log = logging.getLogger(__name__)

# Async DB engine (use asyncpg driver for PostgreSQL)
DB_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://")
engine = create_async_engine(DB_URL, echo=False)
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

criteria = ShortlistCriteria()
notifier = Notifier(NotificationSettings())


# ── Scrape job ────────────────────────────────────────────────────────────────
async def daily_scrape():
    """Scrape all active councils and persist new / updated applications."""
    log.info("=== Daily scrape started at %s ===", datetime.utcnow().isoformat())

    active_councils = [c for c in COUNCILS if c.active]
    log.info("Scraping %d councils", len(active_councils))

    for council in active_councils:
        run = ScrapeRun(council_short=council.short_name, started_at=datetime.utcnow())
        try:
            scraper = get_scraper(council)
            raw_apps = await scraper.fetch_recent(days=LOOKBACK_DAYS)
            run.apps_found = len(raw_apps)

            shortlisted, _ = filter_applications(raw_apps, criteria)
            run.apps_shortlisted = len(shortlisted)

            async with AsyncSessionLocal() as db:
                new_count = updated_count = 0

                for scraped in raw_apps:
                    existing = await _get_existing(db, scraped.reference, council.short_name)

                    if existing is None:
                        app = _create_app(scraped, council)
                        db.add(app)
                        new_count += 1

                        if app.shortlisted:
                            await notifier.send_new_application(app)
                    else:
                        changed = _update_app(existing, scraped)
                        if changed:
                            updated_count += 1
                            await notifier.send_status_change(existing)

                run.apps_new     = new_count
                run.apps_updated = updated_count
                run.finished_at  = datetime.utcnow()
                run.success      = True
                db.add(run)
                await db.commit()

        except Exception as e:
            log.exception("[%s] Scrape failed: %s", council.short_name, e)
            run.error      = str(e)
            run.finished_at = datetime.utcnow()
            async with AsyncSessionLocal() as db:
                db.add(run)
                await db.commit()

    log.info("=== Daily scrape complete ===")


# ── Status check job ──────────────────────────────────────────────────────────
async def status_check():
    """Re-poll all tracked (shortlisted, non-decided) applications for updates."""
    log.info("Status check started at %s", datetime.utcnow().isoformat())

    terminal = {ApplicationStatus.APPROVED, ApplicationStatus.REFUSED,
                ApplicationStatus.WITHDRAWN, ApplicationStatus.DISMISSED}

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(PlanningApplication).where(
                PlanningApplication.shortlisted == True,
                PlanningApplication.status.not_in(terminal),
                PlanningApplication.source_url.is_not(None),
            )
        )
        apps = result.scalars().all()

    log.info("Checking status for %d tracked applications", len(apps))

    for app in apps:
        try:
            council = next((c for c in COUNCILS if c.short_name == app.council_short), None)
            if not council:
                continue

            scraper   = get_scraper(council)
            new_status = await scraper.fetch_status(app.source_url)

            if new_status and new_status != app.status.value:
                old_status = app.status
                app.status  = _map_status(new_status)
                app.last_changed = datetime.utcnow()
                app.last_checked = datetime.utcnow()

                async with AsyncSessionLocal() as db:
                    db.add(StatusChange(
                        application_id=app.id,
                        old_status=old_status,
                        new_status=app.status,
                    ))
                    db.add(app)
                    await db.commit()

                await notifier.send_status_change(app)
            else:
                async with AsyncSessionLocal() as db:
                    app.last_checked = datetime.utcnow()
                    db.add(app)
                    await db.commit()

        except Exception as e:
            log.error("Status check failed for %s: %s", app.reference, e)

    log.info("Status check complete")


# ── Helpers ───────────────────────────────────────────────────────────────────
async def _get_existing(
    db: AsyncSession, reference: str, council_short: str
) -> Optional[PlanningApplication]:
    result = await db.execute(
        select(PlanningApplication).where(
            PlanningApplication.reference == reference,
            PlanningApplication.council_short == council_short,
        )
    )
    return result.scalar_one_or_none()


def _create_app(scraped, council) -> PlanningApplication:
    from filters import evaluate_application
    fr = evaluate_application(scraped.description, scraped.app_type)
    return PlanningApplication(
        reference       = scraped.reference,
        council_short   = council.short_name,
        council_name    = council.name,
        address         = scraped.address,
        postcode        = scraped.postcode,
        description     = scraped.description,
        app_type        = fr.app_type or "other",
        use_class       = fr.use_class or "",
        applicant_name  = scraped.applicant_name,
        agent_name      = scraped.agent_name,
        case_officer    = scraped.case_officer,
        date_received   = scraped.date_received,
        date_validated  = scraped.date_validated,
        target_date     = scraped.target_date,
        status          = _map_status(scraped.status),
        source_url      = scraped.source_url,
        shortlisted     = True,
        priority        = fr.priority,
        first_seen      = datetime.utcnow(),
        last_checked    = datetime.utcnow(),
    )


def _update_app(app: PlanningApplication, scraped) -> bool:
    """Update mutable fields. Return True if status changed."""
    new_status = _map_status(scraped.status)
    changed    = new_status != app.status
    app.status       = new_status
    app.case_officer = scraped.case_officer or app.case_officer
    app.target_date  = scraped.target_date  or app.target_date
    app.date_decision= scraped.date_decision or app.date_decision
    app.last_checked = datetime.utcnow()
    if changed:
        app.last_changed = datetime.utcnow()
    return changed


STATUS_MAP = {
    "pending consideration": ApplicationStatus.ASSESSMENT,
    "pending decision":      ApplicationStatus.ASSESSMENT,
    "under consideration":   ApplicationStatus.ASSESSMENT,
    "awaiting decision":     ApplicationStatus.ASSESSMENT,
    "consultation":          ApplicationStatus.CONSULTING,
    "validated":             ApplicationStatus.VALIDATED,
    "received":              ApplicationStatus.RECEIVED,
    "decided":               ApplicationStatus.APPROVED,   # refined below
    "approved":              ApplicationStatus.APPROVED,
    "granted":               ApplicationStatus.APPROVED,
    "refused":               ApplicationStatus.REFUSED,
    "withdrawn":             ApplicationStatus.WITHDRAWN,
    "appeal":                ApplicationStatus.APPEALING,
    "committee":             ApplicationStatus.COMMITTEE,
}

def _map_status(raw: str) -> ApplicationStatus:
    if not raw:
        return ApplicationStatus.RECEIVED
    lower = raw.lower().strip()
    for key, val in STATUS_MAP.items():
        if key in lower:
            return val
    return ApplicationStatus.RECEIVED


# ── Entry point ───────────────────────────────────────────────────────────────
async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    )

    scheduler = AsyncIOScheduler()
    scheduler.add_job(daily_scrape,  CronTrigger.from_crontab(SCRAPE_SCHEDULE_CRON))
    scheduler.add_job(status_check,  CronTrigger.from_crontab(STATUS_CHECK_CRON))
    scheduler.start()

    log.info("PlanWatch scheduler started.")
    log.info("Scrape:       %s", SCRAPE_SCHEDULE_CRON)
    log.info("Status check: %s", STATUS_CHECK_CRON)

    # Run immediately on startup
    await daily_scrape()

    try:
        await asyncio.Event().wait()   # run forever
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown()
        log.info("Scheduler stopped.")


if __name__ == "__main__":
    asyncio.run(main())
