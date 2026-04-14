"""
PlanWatch — Shortlist & Classification Engine

Applies your criteria to a scraped application and decides:
  1. Should this be shortlisted?
  2. What use class is it (if not explicit)?
  3. What application type is it?
  4. Is it high priority?

Scoring is additive — each matching rule adds to a score.
Applications above SHORTLIST_THRESHOLD are shortlisted.
"""

import re
from dataclasses import dataclass
from typing import Optional

from config import ShortlistCriteria


SHORTLIST_THRESHOLD = 2   # minimum score to be shortlisted


# ── Use class keyword patterns ────────────────────────────────────────────────
USE_CLASS_PATTERNS: dict[str, list[str]] = {
    "C3": [
        r"\b(dwelling|residential|apartment|flat|house|housing|unit|home|c3)\b",
        r"\b(build to rent|btr|co-living|coliving|pbsa|student accommodation)\b",
    ],
    "E(g)": [
        r"\b(office|e\(g\)|r&d|research.{0,20}development|light industrial|business park)\b",
        r"\b(data centre|data center|life sciences|tech hub)\b",
    ],
    "B2": [
        r"\b(b2|industrial|manufacturing|factory|production|workshop)\b",
    ],
    "B8": [
        r"\b(b8|warehouse|storage|distribution|logistics|fulfilment|last.?mile)\b",
    ],
    "C1": [
        r"\b(c1|hotel|aparthotel|apart.hotel|serviced apartment|hostel|guest house)\b",
    ],
    "E(a)": [
        r"\b(e\(a\)|retail|shop|supermarket|foodstore|convenience store)\b",
    ],
    "C2": [
        r"\b(c2|care home|nursing home|residential care|extra care|retirement)\b",
    ],
    "F1": [
        r"\b(f1|school|academy|college|university|education|learning)\b",
    ],
    "Sui Generis": [
        r"\b(sui generis|petrol station|nightclub|cinema|theatre|stadium|casino)\b",
        r"\b(scrap yard|waste|anaerobic|energy recovery|solar farm|wind turbine)\b",
    ],
}

# ── Application type patterns ─────────────────────────────────────────────────
APP_TYPE_PATTERNS: dict[str, list[str]] = {
    "prior_approval": [r"\b(prior approval|prior notification|class ma|gpdo)\b"],
    "outline":        [r"\b(outline|outline planning)\b"],
    "reserved_matters": [r"\b(reserved matters|approval of reserved)\b"],
    "change_of_use":  [r"\b(change of use|conversion)\b"],
    "full":           [r"\b(full planning|full application)\b"],
    "householder":    [r"\b(householder|single dwelling|extension|loft conversion|porch)\b"],
    "listed_building": [r"\b(listed building|lbc|heritage)\b"],
}

# ── Priority signals (high-value applications) ────────────────────────────────
PRIORITY_PATTERNS = [
    r"\b(\d{3,})\s*(unit|dwelling|apartment|flat|home|house)",   # 100+ units
    r"\b(\d{2,}[,\d]*)\s*(sq\.?\s*m|sqm|m²|m2)",                # large floorspace
    r"\b(strategic|major|eia|environmental impact)\b",
    r"\b(key worker|affordable|social housing|affordable rent)\b",
    r"\b(mixed.?use|regeneration|masterplan|urban extension)\b",
]


# ── Scoring result ────────────────────────────────────────────────────────────
@dataclass
class FilterResult:
    shortlisted: bool
    score: int
    use_class: Optional[str]
    app_type: Optional[str]
    priority: bool
    matched_rules: list[str]


# ── Main filter function ──────────────────────────────────────────────────────
def evaluate_application(
    description: str,
    app_type_raw: str = "",
    criteria: Optional[ShortlistCriteria] = None,
) -> FilterResult:
    """
    Score an application against the shortlist criteria.
    Returns a FilterResult with shortlisted=True if score >= threshold.
    """
    if criteria is None:
        criteria = ShortlistCriteria()

    text = f"{description} {app_type_raw}".lower()
    score = 0
    matched_rules: list[str] = []

    # ── 1. Hard exclusion — skip householder / minor apps ────────────────────
    for kw in criteria.exclude_keywords:
        if kw.lower() in text:
            return FilterResult(
                shortlisted=False, score=0,
                use_class=None, app_type=None,
                priority=False,
                matched_rules=[f"Excluded: '{kw}'"],
            )

    # ── 2. Detect use class ──────────────────────────────────────────────────
    detected_use_class: Optional[str] = None
    for uc, patterns in USE_CLASS_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, text, re.I):
                detected_use_class = uc
                if uc in criteria.use_classes:
                    score += 3
                    matched_rules.append(f"Use class match: {uc}")
                break
        if detected_use_class:
            break

    # ── 3. Application type ──────────────────────────────────────────────────
    detected_app_type: Optional[str] = None
    for at, patterns in APP_TYPE_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, text, re.I):
                detected_app_type = at
                if at in [t.lower().replace(" ", "_") for t in criteria.application_types]:
                    score += 1
                    matched_rules.append(f"App type match: {at}")
                break
        if detected_app_type:
            break

    # ── 4. Scale — residential units ─────────────────────────────────────────
    unit_match = re.search(
        r"(\d[\d,]*)\s*(dwelling|unit|apartment|flat|house|home)", text, re.I
    )
    if unit_match:
        units = int(unit_match.group(1).replace(",", ""))
        if units >= criteria.min_residential_units:
            score += 2
            matched_rules.append(f"Scale: {units} units")

    # ── 5. Scale — floorspace ────────────────────────────────────────────────
    area_match = re.search(
        r"(\d[\d,]*)\s*(sq\.?\s*m|sqm|m²|m2)", text, re.I
    )
    if area_match:
        sqm = int(area_match.group(1).replace(",", ""))
        if sqm >= criteria.min_floorspace_sqm:
            score += 2
            matched_rules.append(f"Scale: {sqm}m²")

    # ── 6. Keyword bonus ─────────────────────────────────────────────────────
    for kw in criteria.keywords:
        if kw.lower() in text:
            score += 1
            matched_rules.append(f"Keyword: '{kw}'")
            break  # one bonus per keyword group

    # ── 7. Priority signals ──────────────────────────────────────────────────
    is_priority = False
    for pattern in PRIORITY_PATTERNS:
        if re.search(pattern, text, re.I):
            is_priority = True
            matched_rules.append("Priority signal")
            break

    return FilterResult(
        shortlisted=score >= SHORTLIST_THRESHOLD,
        score=score,
        use_class=detected_use_class,
        app_type=detected_app_type,
        priority=is_priority,
        matched_rules=matched_rules,
    )


# ── Bulk filter ───────────────────────────────────────────────────────────────
def filter_applications(
    apps: list,  # list[ScrapedApplication]
    criteria: Optional[ShortlistCriteria] = None,
) -> tuple[list, list]:
    """
    Returns (shortlisted, rejected) tuples.
    Mutates each app to set .use_class, .app_type, .priority based on filter result.
    """
    shortlisted = []
    rejected    = []

    for app in apps:
        result = evaluate_application(app.description, app.app_type, criteria)

        # Write detected values back
        if not app.use_class and result.use_class:
            app.use_class = result.use_class
        if result.app_type:
            app.app_type = result.app_type

        if result.shortlisted:
            app.shortlisted = True
            app.priority    = result.priority
            shortlisted.append(app)
        else:
            rejected.append(app)

    return shortlisted, rejected
