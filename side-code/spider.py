
# your_project/spiders/html_table_spider.py
from __future__ import annotations
import hashlib
import json
from typing import Iterable, List, Dict, Any, Optional

import scrapy
from scrapy import Request
from scrapy.utils.project import get_project_settings

# scrapy-playwright bits
from playwright.async_api import Page
from scrapy_playwright.page import PageCoroutine

class HtmlTableSpider(scrapy.Spider):
    name = "html_table_spider"
    custom_settings = {
        # context name shared across requests after login
        "PLAYWRIGHT_CONTEXTS": {
            "auth": {
                # optionally persist cookies/session across runs:
                # "storage_state": "auth_storage_state.json"
            }
        }
    }

    def __init__(self, config: Any = None, targets: Optional[List[str]] = None, *args, **kwargs):
        """
        config: your Config instance (already loaded) with:
          - config.login.url
          - config.login.username, config.login.password
          - config.selectors.*  (see examples below)
          - config.output_dir
        targets: list of URLs to visit (from query_generator)
        """
        super().__init__(*args, **kwargs)
        self.cfg = config
        self.targets = targets or []
        self.context_name = "auth"
        self.stats = {
            "expected_total": 0,
            "scraped_total": 0,
            "by_job": {},  # job_id -> {"expected":?, "scraped":?}
        }

    def start_requests(self) -> Iterable[Request]:
        # 1) Open login page in the "auth" context and perform login
        yield scrapy.Request(
            url=self.cfg.login.url,
            callback=self.login_and_dispatch,
            meta={
                "playwright": True,
                "playwright_include_page": True,
                "playwright_context": self.context_name,
            },
            dont_filter=True,
        )

    async def login_and_dispatch(self, response: scrapy.http.Response):
        page: Page = response.meta["playwright_page"]
        sel = self.cfg.selectors

        # Wait for login form to be ready
        await page.wait_for_load_state("networkidle")
        await page.wait_for_selector(sel.login.username)
        await page.fill(sel.login.username, self.cfg.login.username)
        await page.fill(sel.login.password, self.cfg.login.password)
        await page.click(sel.login.submit)

        # Wait for a reliable post-login signal
        await page.wait_for_selector(sel.login.ready_after)

        # Optional: persist auth to disk for speed across runs
        # await page.context.storage_state(path="auth_storage_state.json")

        await page.close()  # close login tab

        # 2) Dispatch all target URLs reusing the same authenticated context
        for u in self.targets:
            job_id = self._job_id(u)
            yield scrapy.Request(
                url=u,
                callback=self.parse_table,
                meta={
                    "playwright": True,
                    "playwright_include_page": True,
                    "playwright_context": self.context_name,
                },
                cb_kwargs={"job_id": job_id, "source_url": u},
                dont_filter=True,
            )

    async def parse_table(self, response: scrapy.http.Response, job_id: str, source_url: str):
        """
        - Switch view to HTML table via context menu
        - Read total records/pages
        - Extract header -> schema
        - Iterate pages until exhausted
        - Yield row dicts with job_id for pipeline grouping
        """
        page: Page = response.meta["playwright_page"]
        sel = self.cfg.selectors.table

        await page.wait_for_load_state("networkidle")
        await page.wait_for_selector(sel.container)

        # 1) Right-click table and choose "Switch to HTML table"
        await page.click(sel.container, button="right")
        await page.click(sel.ctx_menu.switch_to_html)
        await page.wait_for_selector(sel.html_ready)

        # 2) Expected totals (best-effort; if not available, we’ll compute later)
        expected_total = await self._read_int_safe(page, sel.meta.total_records)
        total_pages = await self._read_int_safe(page, sel.meta.total_pages)

        # Track stats
        self.stats["by_job"].setdefault(job_id, {"expected": 0, "scraped": 0})
        if expected_total:
            self.stats["by_job"][job_id]["expected"] = expected_total
            self.stats["expected_total"] += expected_total

        # 3) Read schema (column headers)
        headers = await page.eval_on_selector_all(
            sel.header_cells,
            "nodes => nodes.map(n => (n.innerText||'').trim())"
        )

        # 4) Paginate
        current_page = 1
        while True:
            await page.wait_for_selector(sel.row_selector)

            # Extract rows into list-of-lists (fast, single round-trip)
            rows: List[List[str]] = await page.eval_on_selector_all(
                sel.row_selector,
                """rows => rows.map(tr =>
                    Array.from(tr.querySelectorAll('td,th'))
                        .map(td => (td.innerText||'').trim())
                )"""
            )

            # Normalize to headers length
            for r in rows:
                item = {headers[i] if i < len(headers) else f"col_{i}": (r[i] if i < len(r) else None)
                        for i in range(max(len(headers), len(r)))}
                item.update({
                    "_job_id": job_id,
                    "_source_url": source_url,
                    "_page": current_page,
                })
                self.stats["scraped_total"] += 1
                self.stats["by_job"][job_id]["scraped"] += 1
                yield item

            # Stop condition: next disabled or last page reached
            if not await self._has_next(page, sel.pagination.next_btn, sel.pagination.next_disabled):
                break

            # Next page
            await page.click(sel.pagination.next_btn)
            # Wait for table to refresh (naive: wait rows; better: wait on a table version token)
            await page.wait_for_selector(sel.row_selector)
            current_page += 1

        # Best-effort final verification for this job
        scraped = self.stats["by_job"][job_id]["scraped"]
        if not expected_total and total_pages and scraped and scraped % current_page == 0:
            # We didn’t have a reliable total; leave as 0 (unknown)
            pass

        await page.close()

    # ---- Helpers ---------------------------------------------------------

    def _job_id(self, url: str) -> str:
        h = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
        return f"job_{h}"

    async def _read_int_safe(self, page: Page, selector: Optional[str]) -> int:
        if not selector:
            return 0
        try:
            await page.wait_for_selector(selector, timeout=3_000)
            txt = await page.inner_text(selector)
            digits = "".join(ch for ch in txt if ch.isdigit())
            return int(digits) if digits else 0
        except Exception:
            return 0

    async def _has_next(self, page: Page, next_btn_sel: str, disabled_sel: Optional[str]) -> bool:
        try:
            # If a specific "disabled" selector exists and is visible, stop.
            if disabled_sel:
                disabled_visible = await page.is_visible(disabled_sel)
                if disabled_visible:
                    return False
            # Else, rely on enabled/visible state of the next button
            visible = await page.is_visible(next_btn_sel)
            if not visible:
                return False
            return await page.is_enabled(next_btn_sel)
        except Exception:
            return False

    def closed(self, reason):
        # Emit summary at the end
        total_expected = self.stats["expected_total"]
        total_scraped = self.stats["scraped_total"]
        self.logger.info(
            f"RUN SUMMARY — Expected (sum): {total_expected} | Scraped: {total_scraped}"
        )
        mismatches = [
            (k, v["expected"], v["scraped"]) for k, v in self.stats["by_job"].items()
            if v["expected"] and v["expected"] != v["scraped"]
        ]
        if mismatches:
            self.logger.warning("Per-job mismatches: %s", mismatches)
