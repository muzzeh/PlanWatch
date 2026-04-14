"""
PlanWatch — REST API
FastAPI app serving the dashboard and external integrations.

Run with:  uvicorn api:app --reload
Docs at:   http://localhost:8000/docs
"""

from datetime import datetime
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from config import DATABASE_URL
from models import (
    ApplicationStatus, PlanningApplication, ScrapeRun, StatusChange,
)

DB_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://")
engine = create_async_engine(DB_URL, echo=False)
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

app = FastAPI(title="PlanWatch API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


# ── Response models ───────────────────────────────────────────────────────────
class ApplicationOut(BaseModel):
    id: int
    reference: str
    council_short: str
    council_name: Optional[str]
    address: Optional[str]
    postcode: Optional[str]
    description: Optional[str]
    app_type: Optional[str]
    use_class: Optional[str]
    residential_units: Optional[int]
    floorspace_sqm: Optional[float]
    applicant_name: Optional[str]
    agent_name: Optional[str]
    case_officer: Optional[str]
    date_validated: Optional[datetime]
    date_decision: Optional[datetime]
    target_date: Optional[datetime]
    status: Optional[str]
    shortlisted: bool
    priority: bool
    source_url: Optional[str]
    first_seen: Optional[datetime]
    last_checked: Optional[datetime]

    class Config:
        from_attributes = True


class StatusChangeOut(BaseModel):
    id: int
    old_status: Optional[str]
    new_status: str
    note: Optional[str]
    timestamp: datetime

    class Config:
        from_attributes = True


class StatsOut(BaseModel):
    total_applications: int
    shortlisted: int
    pending_decision: int
    approved_7d: int
    refused_7d: int
    councils_tracked: int


# ── Stats ─────────────────────────────────────────────────────────────────────
@app.get("/stats", response_model=StatsOut)
async def get_stats(db: AsyncSession = Depends(get_db)):
    from datetime import timedelta
    seven_days_ago = datetime.utcnow() - timedelta(days=7)

    total       = (await db.execute(select(func.count(PlanningApplication.id)))).scalar()
    shortlisted = (await db.execute(
        select(func.count()).where(PlanningApplication.shortlisted == True)
    )).scalar()
    pending     = (await db.execute(
        select(func.count()).where(PlanningApplication.status == ApplicationStatus.ASSESSMENT)
    )).scalar()
    approved_7d = (await db.execute(
        select(func.count()).where(
            PlanningApplication.status == ApplicationStatus.APPROVED,
            PlanningApplication.last_changed >= seven_days_ago,
        )
    )).scalar()
    refused_7d  = (await db.execute(
        select(func.count()).where(
            PlanningApplication.status == ApplicationStatus.REFUSED,
            PlanningApplication.last_changed >= seven_days_ago,
        )
    )).scalar()
    councils    = (await db.execute(
        select(func.count(func.distinct(PlanningApplication.council_short)))
    )).scalar()

    return StatsOut(
        total_applications=total or 0,
        shortlisted=shortlisted or 0,
        pending_decision=pending or 0,
        approved_7d=approved_7d or 0,
        refused_7d=refused_7d or 0,
        councils_tracked=councils or 0,
    )


# ── Applications ──────────────────────────────────────────────────────────────
@app.get("/applications", response_model=list[ApplicationOut])
async def list_applications(
    status:      Optional[str] = Query(None),
    use_class:   Optional[str] = Query(None),
    council:     Optional[str] = Query(None),
    shortlisted: Optional[bool] = Query(None),
    priority:    Optional[bool] = Query(None),
    search:      Optional[str] = Query(None),
    limit:  int = Query(50,  le=200),
    offset: int = Query(0),
    db: AsyncSession = Depends(get_db),
):
    q = select(PlanningApplication)

    if status:
        q = q.where(PlanningApplication.status == status)
    if use_class:
        q = q.where(PlanningApplication.use_class == use_class)
    if council:
        q = q.where(PlanningApplication.council_short == council)
    if shortlisted is not None:
        q = q.where(PlanningApplication.shortlisted == shortlisted)
    if priority is not None:
        q = q.where(PlanningApplication.priority == priority)
    if search:
        like = f"%{search}%"
        q = q.where(
            PlanningApplication.description.ilike(like)
            | PlanningApplication.address.ilike(like)
            | PlanningApplication.reference.ilike(like)
        )

    q = q.order_by(PlanningApplication.date_validated.desc()).limit(limit).offset(offset)
    result = await db.execute(q)
    return result.scalars().all()


@app.get("/applications/{app_id}", response_model=ApplicationOut)
async def get_application(app_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(PlanningApplication).where(PlanningApplication.id == app_id)
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    return app


@app.get("/applications/{app_id}/history", response_model=list[StatusChangeOut])
async def get_status_history(app_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(StatusChange)
        .where(StatusChange.application_id == app_id)
        .order_by(StatusChange.timestamp)
    )
    return result.scalars().all()


@app.patch("/applications/{app_id}/notes")
async def update_notes(
    app_id: int,
    notes: str,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PlanningApplication).where(PlanningApplication.id == app_id)
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    app.notes = notes
    await db.commit()
    return {"status": "ok"}


# ── Scrape runs ───────────────────────────────────────────────────────────────
@app.get("/scrape-runs")
async def list_scrape_runs(
    limit: int = Query(20, le=100),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ScrapeRun).order_by(ScrapeRun.started_at.desc()).limit(limit)
    )
    runs = result.scalars().all()
    return [
        {
            "id":               r.id,
            "council":          r.council_short,
            "started_at":       r.started_at,
            "finished_at":      r.finished_at,
            "apps_found":       r.apps_found,
            "apps_new":         r.apps_new,
            "apps_shortlisted": r.apps_shortlisted,
            "success":          r.success,
            "error":            r.error,
        }
        for r in runs
    ]


# ── Manual trigger (useful for testing) ──────────────────────────────────────
@app.post("/trigger-scrape")
async def trigger_scrape():
    from scheduler import daily_scrape
    import asyncio
    asyncio.create_task(daily_scrape())
    return {"status": "scrape started"}


@app.post("/trigger-status-check")
async def trigger_status_check():
    from scheduler import status_check
    import asyncio
    asyncio.create_task(status_check())
    return {"status": "status check started"}
