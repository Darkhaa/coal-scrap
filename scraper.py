"""Scrapes CCI Thermal: Ordos 5000: RMB from sxcoal.com and saves to DB."""

import re
from datetime import date, datetime

from playwright.sync_api import sync_playwright

from database import CCIPrice, SessionLocal, init_db

TARGET_NAME = "CCI Thermal: Ordos 5000: RMB"
URL = "https://www.sxcoal.com/en/hub/thermalcoal"


def _parse_num(text: str) -> float | None:
    if not text:
        return None
    text = text.strip().replace(",", "")
    # Remove leading + sign; lock/empty icons become empty after strip
    text = re.sub(r"[^\d.\-]", "", text)
    try:
        return float(text) if text else None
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

        # The CCI section has tabs: Port | Import | Production... | Wkly Avg | ...
        # Click the "Production" tab to show mine-mouth prices
        try:
            prod_tab = page.locator("button, span, li").filter(has_text=re.compile(r"Production", re.I)).first
            prod_tab.click(timeout=5_000)
            page.wait_for_timeout(1_500)
        except Exception:
            pass  # Already on correct tab or tab not needed

        # Wait for the target row
        page.wait_for_selector(f"text={TARGET_NAME}", timeout=20_000)

        row = page.locator(f"tr:has-text('{TARGET_NAME}')").first
        cells = row.locator("td").all_text_contents()

        # columns: Name | Date | Latest | DoD | WoW | MoM | YoY
        record_date = date.fromisoformat(cells[1].strip())
        result = {
            "name": cells[0].strip(),
            "date": record_date,
            "latest": _parse_num(cells[2]),
            "dod": _parse_num(cells[3]),
            "wow": _parse_num(cells[4]),
            "mom": _parse_num(cells[5]),
            "yoy": _parse_num(cells[6]),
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
            existing.scraped_at = datetime.utcnow()
        else:
            db.add(CCIPrice(**data, scraped_at=datetime.utcnow()))
        db.commit()
        print(f"[scraper] saved {data['date']} latest={data['latest']}")
    finally:
        db.close()


def run() -> None:
    init_db()
    data = scrape()
    save(data)
    return data


if __name__ == "__main__":
    print(run())
