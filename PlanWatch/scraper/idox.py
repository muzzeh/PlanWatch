"""
PlanWatch — Idox Planning Portal Scraper
Covers ~60% of English LPAs (all use the same Idox platform with consistent HTML).

Usage:
    scraper = IdoxScraper(council)
    apps = await scraper.fetch_recent(days=2)
    detail = await scraper.fetch_detail(app_url)
"""

import asyncio
import logging
import re
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import urljoin, urlencode

import httpx
from bs4 import BeautifulSoup

from config import Council, REQUEST_DELAY_SECS

log = logging.getLogger(__name__)


# ── Data transfer object returned by the scraper ─────────────────────────────
class ScrapedApplication:
    def __init__(self):
        self.reference: str = ""
        self.address: str = ""
        self.postcode: str = ""
        self.description: str = ""
        self.app_type: str = ""
        self.status: str = ""
        self.date_received: Optional[datetime] = None
        self.date_validated: Optional[datetime] = None
        self.date_decision: Optional[datetime] = None
        self.target_date: Optional[datetime] = None
        self.applicant_name: str = ""
        self.agent_name: str = ""
        self.case_officer: str = ""
        self.source_url: str = ""
        self.document_urls: list[dict] = []


# ── Idox search URL builder ───────────────────────────────────────────────────
def build_search_url(base_url: str, date_from: datetime, date_to: datetime) -> str:
    """
    Idox portals share a common search endpoint and query string structure.
    Most are at /online-applications/search.do?action=advanced
    """
    params = {
        "action": "advanced",
        "searchType": "Application",
        "dateType": "DC_Validated",
        "dateFrom": date_from.strftime("%d/%m/%Y"),
        "dateTo": date_to.strftime("%d/%m/%Y"),
        "searchCriteria.page": "1",
        "searchCriteria.resultsPerPage": "100",
    }
    endpoint = base_url.rstrip("/") + "/online-applications/search.do"
    return f"{endpoint}?{urlencode(params)}"


# ── Main scraper class ────────────────────────────────────────────────────────
class IdoxScraper:
    SEARCH_PATH   = "/online-applications/search.do"
    DETAIL_PATH   = "/online-applications/applicationDetails.do"

    def __init__(self, council: Council, client: Optional[httpx.AsyncClient] = None):
        self.council = council
        self.base_url = council.base_url.rstrip("/")
        self.client = client  # inject for testing / connection pooling

    def _get_client(self) -> httpx.AsyncClient:
        return self.client or httpx.AsyncClient(
            headers={
                "User-Agent": (
                    "PlanWatch/1.0 Planning Application Monitor "
                    "(https://planwatch.example.com; contact@planwatch.example.com)"
                ),
                "Accept": "text/html,application/xhtml+xml",
            },
            timeout=30.0,
            follow_redirects=True,
        )

    # ── Public API ─────────────────────────────────────────────────────────────
    async def fetch_recent(self, days: int = 2) -> list[ScrapedApplication]:
        """Return applications validated in the last N days."""
        date_to   = datetime.today()
        date_from = date_to - timedelta(days=days)
        search_url = build_search_url(self.base_url, date_from, date_to)

        log.info("[%s] Fetching: %s", self.council.short_name, search_url)

        async with self._get_client() as client:
            # Step 1: POST search form (Idox requires a POST to initiate a session)
            try:
                resp = await client.post(
                    self.base_url + self.SEARCH_PATH,
                    data=self._build_search_payload(date_from, date_to),
                )
                resp.raise_for_status()
            except httpx.HTTPError as e:
                log.error("[%s] Search POST failed: %s", self.council.short_name, e)
                return []

            rows = self._parse_result_rows(resp.text)
            log.info("[%s] Found %d applications", self.council.short_name, len(rows))

            # Step 2: Fetch detail pages
            apps = []
            for row in rows:
                await asyncio.sleep(REQUEST_DELAY_SECS)
                detail_url = urljoin(self.base_url, row["detail_path"])
                app = await self._fetch_detail_page(client, detail_url, row)
                if app:
                    apps.append(app)

            return apps

    async def fetch_status(self, source_url: str) -> Optional[str]:
        """Re-check the status of a single tracked application."""
        async with self._get_client() as client:
            try:
                resp = await client.get(source_url)
                resp.raise_for_status()
                soup = BeautifulSoup(resp.text, "html.parser")
                return self._extract_status(soup)
            except httpx.HTTPError as e:
                log.error("Status check failed for %s: %s", source_url, e)
                return None

    # ── Private helpers ───────────────────────────────────────────────────────
    def _build_search_payload(self, date_from: datetime, date_to: datetime) -> dict:
        return {
            "searchType": "Application",
            "searchCriteria.dateType": "DC_Validated",
            "searchCriteria.dateFrom": date_from.strftime("%d/%m/%Y"),
            "searchCriteria.dateTo": date_to.strftime("%d/%m/%Y"),
            "searchCriteria.resultsPerPage": "100",
            "action": "Search",
        }

    def _parse_result_rows(self, html: str) -> list[dict]:
        """
        Idox search results are in a <ul id="searchresults"> list.
        Each <li> contains ref, address, description, status, and a detail link.
        """
        soup = BeautifulSoup(html, "html.parser")
        results = []

        # Primary container (most Idox versions)
        container = soup.find("ul", id="searchresults")
        if not container:
            # Fallback: some councils use a <table id="resultTable">
            container = soup.find("table", id="resultTable")
            if container:
                return self._parse_result_table(container)
            log.warning("[%s] Could not find results container", self.council.short_name)
            return []

        for li in container.find_all("li", class_="searchresult"):
            try:
                ref_tag  = li.find("a", class_="applicationReference")
                addr_tag = li.find("p", class_="address")
                desc_tag = li.find("p", class_="description")
                stat_tag = li.find("span", class_="status")
                results.append({
                    "reference":   ref_tag.get_text(strip=True) if ref_tag else "",
                    "address":     addr_tag.get_text(strip=True) if addr_tag else "",
                    "description": desc_tag.get_text(strip=True) if desc_tag else "",
                    "status":      stat_tag.get_text(strip=True) if stat_tag else "",
                    "detail_path": ref_tag["href"] if ref_tag else "",
                })
            except Exception as e:
                log.debug("Row parse error: %s", e)

        return results

    def _parse_result_table(self, table) -> list[dict]:
        """Fallback parser for councils that render results as a <table>."""
        results = []
        for row in table.find_all("tr")[1:]:  # skip header
            cells = row.find_all("td")
            if len(cells) < 3:
                continue
            link = cells[0].find("a")
            results.append({
                "reference":   cells[0].get_text(strip=True),
                "address":     cells[1].get_text(strip=True),
                "description": cells[2].get_text(strip=True),
                "status":      cells[3].get_text(strip=True) if len(cells) > 3 else "",
                "detail_path": link["href"] if link else "",
            })
        return results

    async def _fetch_detail_page(
        self, client: httpx.AsyncClient, url: str, row: dict
    ) -> Optional[ScrapedApplication]:
        try:
            resp = await client.get(url)
            resp.raise_for_status()
        except httpx.HTTPError as e:
            log.error("Detail fetch failed %s: %s", url, e)
            return None

        soup = BeautifulSoup(resp.text, "html.parser")
        app = ScrapedApplication()
        app.reference    = row["reference"]
        app.address      = row["address"]
        app.description  = row["description"]
        app.status       = row["status"]
        app.source_url   = url

        # Parse the key facts table (consistent across Idox versions)
        app.app_type      = self._detail_field(soup, ["Application Type", "App Type"])
        app.case_officer  = self._detail_field(soup, ["Case Officer", "Case Officer Name"])
        app.applicant_name= self._detail_field(soup, ["Applicant Name", "Applicant"])
        app.agent_name    = self._detail_field(soup, ["Agent Name", "Agent"])

        app.date_received  = self._parse_date(self._detail_field(soup, ["Date Received", "Received"]))
        app.date_validated = self._parse_date(self._detail_field(soup, ["Date Validated", "Validated"]))
        app.date_decision  = self._parse_date(self._detail_field(soup, ["Decision Date", "Decision"]))
        app.target_date    = self._parse_date(self._detail_field(soup, ["Target Date", "Target Decision Date"]))

        # Extract postcode from address
        app.postcode = self._extract_postcode(app.address)

        # Documents tab
        app.document_urls = self._extract_documents(soup, url)

        return app

    def _detail_field(self, soup: BeautifulSoup, labels: list[str]) -> str:
        """
        Idox detail pages use <th>Label</th><td>Value</td> pairs.
        Try each label variant until one matches.
        """
        for label in labels:
            th = soup.find("th", string=re.compile(label, re.I))
            if th:
                td = th.find_next_sibling("td")
                if td:
                    return td.get_text(strip=True)
        return ""

    def _extract_status(self, soup: BeautifulSoup) -> str:
        tag = soup.find("span", class_=re.compile("status", re.I))
        if tag:
            return tag.get_text(strip=True)
        # Fallback: look for status in key facts
        return self._detail_field(soup, ["Status", "Application Status"])

    def _extract_documents(self, soup: BeautifulSoup, base_url: str) -> list[dict]:
        docs = []
        doc_table = soup.find("table", id=re.compile("Documents|docs", re.I))
        if not doc_table:
            return docs
        for row in doc_table.find_all("tr")[1:]:
            cells = row.find_all("td")
            link  = row.find("a", href=True)
            if link and len(cells) >= 2:
                docs.append({
                    "name": cells[0].get_text(strip=True),
                    "type": cells[1].get_text(strip=True) if len(cells) > 1 else "",
                    "url":  urljoin(base_url, link["href"]),
                })
        return docs

    @staticmethod
    def _extract_postcode(address: str) -> str:
        match = re.search(
            r"\b([A-Z]{1,2}\d{1,2}[A-Z]?\s*\d[A-Z]{2})\b", address, re.I
        )
        return match.group(1).upper() if match else ""

    @staticmethod
    def _parse_date(date_str: str) -> Optional[datetime]:
        if not date_str:
            return None
        for fmt in ("%d/%m/%Y", "%d %B %Y", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        return None


# ── Factory: pick the right scraper for a council ────────────────────────────
def get_scraper(council: Council) -> IdoxScraper:
    """
    Extend this to return NorthgateScraper etc. as you add more platforms.
    Currently all councils default to IdoxScraper.
    """
    if council.platform == "idox":
        return IdoxScraper(council)
    raise NotImplementedError(f"No scraper for platform: {council.platform}")
