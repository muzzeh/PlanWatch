"""
Database models for PlanWatch.
Run migrations with:  alembic upgrade head
"""

from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import (
    Boolean, Column, DateTime, Enum, ForeignKey,
    Integer, String, Text, Float, UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class ApplicationStatus(str, PyEnum):
    RECEIVED   = "received"
    VALIDATED  = "validated"
    CONSULTING = "consulting"
    ASSESSMENT = "assessment"
    COMMITTEE  = "committee"
    APPROVED   = "approved"
    REFUSED    = "refused"
    WITHDRAWN  = "withdrawn"
    APPEALING  = "appealing"
    ALLOWED    = "allowed"       # appeal allowed
    DISMISSED  = "dismissed"     # appeal dismissed


class ApplicationType(str, PyEnum):
    FULL              = "full"
    OUTLINE           = "outline"
    RESERVED_MATTERS  = "reserved_matters"
    PRIOR_APPROVAL    = "prior_approval"
    CHANGE_OF_USE     = "change_of_use"
    HOUSEHOLDER       = "householder"
    LISTED_BUILDING   = "listed_building"
    OTHER             = "other"


# ── Core application record ──────────────────────────────────────────────────
class PlanningApplication(Base):
    __tablename__ = "planning_applications"

    id              = Column(Integer, primary_key=True)
    reference       = Column(String(40), nullable=False)
    council_short   = Column(String(10), nullable=False)   # e.g. "GU"
    council_name    = Column(String(100))

    # Location
    address         = Column(Text)
    postcode        = Column(String(10))
    easting         = Column(Float, nullable=True)
    northing        = Column(Float, nullable=True)
    latitude        = Column(Float, nullable=True)
    longitude       = Column(Float, nullable=True)

    # Application details
    description     = Column(Text)
    app_type        = Column(Enum(ApplicationType), default=ApplicationType.OTHER)
    use_class       = Column(String(30))            # e.g. "C3", "E(g)", "B2"
    residential_units = Column(Integer, nullable=True)
    floorspace_sqm  = Column(Float, nullable=True)
    site_area_ha    = Column(Float, nullable=True)

    # People
    applicant_name  = Column(String(200))
    agent_name      = Column(String(200))
    case_officer    = Column(String(200))

    # Dates
    date_received   = Column(DateTime, nullable=True)
    date_validated  = Column(DateTime, nullable=True)
    target_date     = Column(DateTime, nullable=True)
    date_decision   = Column(DateTime, nullable=True)

    # Status
    status          = Column(Enum(ApplicationStatus), default=ApplicationStatus.RECEIVED)
    decision        = Column(String(50), nullable=True)    # "Approved", "Refused", etc.
    decision_conditions = Column(Text, nullable=True)      # parsed from decision notice

    # Tracking
    shortlisted     = Column(Boolean, default=False)
    priority        = Column(Boolean, default=False)
    notes           = Column(Text, nullable=True)
    source_url      = Column(Text)
    first_seen      = Column(DateTime, default=datetime.utcnow)
    last_checked    = Column(DateTime, default=datetime.utcnow)
    last_changed    = Column(DateTime, nullable=True)

    # Relationships
    status_history  = relationship("StatusChange", back_populates="application",
                                   order_by="StatusChange.timestamp", cascade="all, delete-orphan")
    documents       = relationship("ApplicationDocument", back_populates="application",
                                   cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("reference", "council_short", name="uq_ref_council"),
    )

    def __repr__(self) -> str:
        return f"<PlanningApplication {self.council_short}/{self.reference} [{self.status}]>"


# ── Status history ───────────────────────────────────────────────────────────
class StatusChange(Base):
    __tablename__ = "status_changes"

    id              = Column(Integer, primary_key=True)
    application_id  = Column(Integer, ForeignKey("planning_applications.id"), nullable=False)
    old_status      = Column(Enum(ApplicationStatus), nullable=True)
    new_status      = Column(Enum(ApplicationStatus), nullable=False)
    note            = Column(Text, nullable=True)
    timestamp       = Column(DateTime, default=datetime.utcnow)

    application     = relationship("PlanningApplication", back_populates="status_history")


# ── Documents ────────────────────────────────────────────────────────────────
class ApplicationDocument(Base):
    __tablename__ = "application_documents"

    id              = Column(Integer, primary_key=True)
    application_id  = Column(Integer, ForeignKey("planning_applications.id"), nullable=False)
    name            = Column(String(300))
    doc_type        = Column(String(100))   # "Decision Notice", "Officer Report", etc.
    url             = Column(Text)
    date_published  = Column(DateTime, nullable=True)
    downloaded      = Column(Boolean, default=False)
    local_path      = Column(Text, nullable=True)

    application     = relationship("PlanningApplication", back_populates="documents")


# ── Scrape run log ───────────────────────────────────────────────────────────
class ScrapeRun(Base):
    __tablename__ = "scrape_runs"

    id              = Column(Integer, primary_key=True)
    council_short   = Column(String(10))
    started_at      = Column(DateTime, default=datetime.utcnow)
    finished_at     = Column(DateTime, nullable=True)
    apps_found      = Column(Integer, default=0)
    apps_new        = Column(Integer, default=0)
    apps_updated    = Column(Integer, default=0)
    apps_shortlisted= Column(Integer, default=0)
    error           = Column(Text, nullable=True)
    success         = Column(Boolean, default=False)
