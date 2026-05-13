"""Scrapes CCI Thermal: Ordos 5000: RMB from sxcoal.com and saves to DB."""

import re
from datetime import date, datetime, timezone

from playwright.sync_api import sync_playwright

from database import CCIPrice, SessionLocal, init_db

URL = "https://www.sxcoal.com/en/hub/thermalcoal"
PRODUCTION_TAB_INDEX = 2          # 0=Port 1=Import 2=Production Area
TARGET_ROW_TEXT = "Ordos 5000"
ROW_SEL = ".Table_table-row__sUrnr"
CELL_SEL = ".Table_table-cell__5fpLy"
TAB_SEL = ".CategoryTab_tabItem__wuuvx"


def _parse_num(text: str):
    if not text:
        return None
    clean = re.sub(r"[^\d.\-]", "", text.strip())
    try:
        return float(clean) if clean else None
    except ValueError:
        return None


def scrape() -> dict:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            )
        )
        page = ctx.new_page()
        page.goto(URL, wait_until="networkidle", timeout=60_000)
        page.wait_for_timeout(2_000)

        # Click the "Production Area" tab in the CCI table
        page.locator(TAB_SEL).nth(PRODUCTION_TAB_INDEX).click()
        page.wait_for_timeout(2_000)

        # Find the Ordos 5000 row
        row = page.locator(f"{ROW_SEL}:has-text('{TARGET_ROW_TEXT}')").first
        cells = row.locator(f"> {CELL_SEL}").all_text_contents()
        # cells: [Name, Date, Latest, DoD, WoW, MoM, YoY]

        result = {
            "name": cells[0].strip(),
            "date": date.fromisoformat(cells[1].strip()),
            "latest": _parse_num(cells[2]),
            "dod":    _parse_num(cells[3]),
            "wow":    _parse_num(cells[4]),
            "mom":    _parse_num(cells[5]),
            "yoy":    _parse_num(cells[6]),
        }
        browser.close()
        return result


def save(data: dict) -> None:
    db = SessionLocal()
    try:
        existing = db.query(CCIPrice).filter(CCIPrice.date == data["date"]).first()
        if existing:
            for k, v in data.items():
                setattr(existing, k, v)
            existing.scraped_at = datetime.now(timezone.utc)
        else:
            db.add(CCIPrice(**data, scraped_at=datetime.now(timezone.utc)))
        db.commit()
        print(f"[scraper] saved {data['date']} latest={data['latest']}")
    finally:
        db.close()


def run() -> dict:
    init_db()
    data = scrape()
    save(data)
    return data


if __name__ == "__main__":
    print(run())
