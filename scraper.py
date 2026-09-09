"""Scrapes CCI thermal and coking coal prices from sxcoal.com and saves to DB."""

import re
from datetime import date, datetime, timezone

from playwright.sync_api import sync_playwright

from database import CCIPrice, CokingCCIPrice, SessionLocal, init_db

ROW_SEL = ".Table_table-row__sUrnr"
CELL_SEL = ".Table_table-cell__5fpLy"

# Thermal coal
THERMAL_URL = "https://www.sxcoal.com/en/hub/thermalcoal"
THERMAL_SECTION_TITLE = "CCI"
THERMAL_TAB_LABEL = "Production Area"
THERMAL_TARGET = "Ordos 5000"

# Coking coal
COKING_URL = "https://www.sxcoal.com/en/hub/cokingcoal"
COKING_SECTION_TITLE = "CCI"
COKING_TAB_LABEL = "Production Area"
COKING_TARGETS = ["Shanxi Low S", "Shanxi High S"]

# Keep old name for backward compat
URL = THERMAL_URL


def _parse_num(text: str):
    if not text:
        return None
    clean = re.sub(r"[^\d.\-]", "", text.strip())
    try:
        return float(clean) if clean else None
    except ValueError:
        return None


def _make_browser_ctx(p):
    return p.chromium.launch(headless=True).new_context(
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )
    )


def _dismiss_overlays(page) -> None:
    """Remove cookie banner, loading overlay, and sticky nav that block clicks."""
    page.evaluate("""() => {
        document.querySelectorAll('.CookieAgreement_privacyCookie__0uuG7').forEach(e => e.remove());
        document.querySelectorAll('.hub_globalLoading__I070m').forEach(e => e.remove());
        var nav = document.getElementById('navigationBar');
        if (nav) nav.style.display = 'none';
    }""")


def _click_section_tab(page, section_title: str, tab_label: str) -> None:
    """Click a tab by finding the section with the given title, then clicking
    the matching tab using dispatchEvent so React picks up the event."""
    page.evaluate("""([sectionTitle, tabLabel]) => {
        const sections = document.querySelectorAll('.hub_section-item__LCVjO');
        for (const section of sections) {
            const title = section.querySelector('.hub_section-part-title___VHzw');
            if (title && title.textContent.includes(sectionTitle)) {
                const tabBar = section.querySelector('.CategoryTab_categoryTab__cs4G6');
                if (tabBar) {
                    const tabs = tabBar.querySelectorAll('.CategoryTab_tabItem__wuuvx');
                    for (const tab of tabs) {
                        if (tab.textContent.trim() === tabLabel) {
                            tab.dispatchEvent(new MouseEvent('click',
                                {bubbles: true, cancelable: true}));
                            return;
                        }
                    }
                }
            }
        }
        throw new Error('Tab "' + tabLabel + '" not found in section "' + sectionTitle + '"');
    }""", [section_title, tab_label])


def _extract_row(page, target_text: str) -> dict:
    row = page.locator(f"{ROW_SEL}:has-text('{target_text}')").first
    cells = row.locator(f"> {CELL_SEL}").all_text_contents()
    # cells: [Name, Date, Latest, DoD, WoW, MoM, YoY]
    return {
        "name":   cells[0].strip(),
        "date":   date.fromisoformat(cells[1].strip()),
        "latest": _parse_num(cells[2]),
        "dod":    _parse_num(cells[3]),
        "wow":    _parse_num(cells[4]),
        "mom":    _parse_num(cells[5]),
        "yoy":    _parse_num(cells[6]),
    }


def scrape() -> dict:
    with sync_playwright() as p:
        ctx = _make_browser_ctx(p)
        page = ctx.new_page()
        page.goto(THERMAL_URL, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_selector(ROW_SEL, timeout=30_000)
        page.wait_for_timeout(2_000)
        _dismiss_overlays(page)
        _click_section_tab(page, THERMAL_SECTION_TITLE, THERMAL_TAB_LABEL)
        page.wait_for_selector(
            f"{ROW_SEL}:has-text('{THERMAL_TARGET}')", timeout=10_000)
        result = _extract_row(page, THERMAL_TARGET)
        ctx.browser.close()
        return result


def scrape_coking() -> list[dict]:
    with sync_playwright() as p:
        ctx = _make_browser_ctx(p)
        page = ctx.new_page()
        page.goto(COKING_URL, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_selector(ROW_SEL, timeout=30_000)
        page.wait_for_timeout(2_000)
        _dismiss_overlays(page)
        _click_section_tab(page, COKING_SECTION_TITLE, COKING_TAB_LABEL)
        page.wait_for_selector(
            f"{ROW_SEL}:has-text('{COKING_TARGETS[0]}')", timeout=10_000)
        results = [_extract_row(page, t) for t in COKING_TARGETS]
        ctx.browser.close()
        return results


def save(data: dict) -> None:
    if data.get("latest") is None:
        print(f"[scraper] thermal skipped {data['date']} — latest is null")
        return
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
        print(f"[scraper] thermal saved {data['date']} latest={data['latest']}")
    finally:
        db.close()


def save_coking(data_list: list[dict]) -> None:
    valid = [d for d in data_list if d.get("latest") is not None]
    skipped = [d for d in data_list if d.get("latest") is None]
    for d in skipped:
        print(f"[scraper] coking skipped {d['date']} {d['name']} — latest is null")
    if not valid:
        return
    db = SessionLocal()
    try:
        for data in valid:
            existing = (
                db.query(CokingCCIPrice)
                .filter(CokingCCIPrice.date == data["date"], CokingCCIPrice.name == data["name"])
                .first()
            )
            if existing:
                for k, v in data.items():
                    setattr(existing, k, v)
                existing.scraped_at = datetime.now(timezone.utc)
            else:
                db.add(CokingCCIPrice(**data, scraped_at=datetime.now(timezone.utc)))
        db.commit()
        for data in valid:
            print(f"[scraper] coking saved {data['date']} {data['name']} latest={data['latest']}")
    finally:
        db.close()


def run() -> dict:
    init_db()
    data = scrape()
    save(data)
    return data


def run_coking() -> list[dict]:
    init_db()
    data_list = scrape_coking()
    save_coking(data_list)
    return data_list


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "coking":
        print(run_coking())
    else:
        print(run())
