"""FastAPI app: dashboard UI + JSON API + manual scrape trigger."""

from contextlib import asynccontextmanager
from datetime import date, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from database import CCIPrice, CokingCCIPrice, SessionLocal, init_db


def _scrape_all():
    from scraper import run, run_coking
    try:
        run()
    except Exception as e:
        print(f"[scheduler] thermal error: {e}")
    try:
        run_coking()
    except Exception as e:
        print(f"[scheduler] coking error: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    scheduler = BackgroundScheduler(timezone="UTC")
    # 10:00 UTC = 18:00 CST
    scheduler.add_job(_scrape_all, "cron", hour=10, minute=0, id="daily_scrape")
    scheduler.start()
    print("[scheduler] started — daily scrape at 18:00 CST")
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(title="CCI Coal Dashboard", lifespan=lifespan)
templates = Jinja2Templates(directory="templates")


def _filter_price_dates(query, model, days: int, start_date: date | None, end_date: date | None):
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date")
    if start_date is None and end_date is None:
        try:
            start_date = date.today() - timedelta(days=days)
        except OverflowError:
            raise HTTPException(status_code=422, detail="days is too large")
    if start_date is not None:
        query = query.filter(model.date >= start_date)
    if end_date is not None:
        query = query.filter(model.date <= end_date)
    return query


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    import json

    db = SessionLocal()
    try:
        today = date.today()
        cutoff = today - timedelta(days=90)

        # Thermal
        t_rows = (
            db.query(CCIPrice)
            .filter(CCIPrice.date >= cutoff, CCIPrice.date <= today)
            .order_by(CCIPrice.date)
            .all()
        )
        t_prices = [
            {"date": str(r.date), "latest": r.latest, "dod": r.dod,
             "wow": r.wow, "mom": r.mom, "yoy": r.yoy}
            for r in t_rows
        ]
        t_latest = t_prices[-1] if t_prices else None

        # Coking
        c_rows = (
            db.query(CokingCCIPrice)
            .filter(CokingCCIPrice.date >= cutoff, CokingCCIPrice.date <= today)
            .order_by(CokingCCIPrice.date, CokingCCIPrice.name)
            .all()
        )
        c_by_date: dict = {}
        for r in c_rows:
            d = str(r.date)
            if d not in c_by_date:
                c_by_date[d] = {"date": d}
            key = "low_s" if "Low S" in r.name else "high_s"
            c_by_date[d][key] = r.latest
            c_by_date[d][f"{key}_dod"] = r.dod
            c_by_date[d][f"{key}_wow"] = r.wow
            c_by_date[d][f"{key}_mom"] = r.mom
            c_by_date[d][f"{key}_yoy"] = r.yoy
        c_prices = list(c_by_date.values())
        c_latest = c_prices[-1] if c_prices else None
    finally:
        db.close()

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "initial_data": json.dumps({
            "range": {"start_date": str(cutoff), "end_date": str(today)},
            "thermal": {"latest": t_latest, "prices": t_prices},
            "coking":  {"latest": c_latest, "prices": c_prices},
        }),
    })


@app.get("/api/prices")
def get_prices(
    days: int = Query(default=90, ge=0),
    start_date: date | None = None,
    end_date: date | None = None,
):
    db = SessionLocal()
    try:
        rows = (
            _filter_price_dates(db.query(CCIPrice), CCIPrice, days, start_date, end_date)
            .order_by(CCIPrice.date)
            .all()
        )
        return [
            {
                "date": str(r.date),
                "latest": r.latest,
                "dod": r.dod,
                "wow": r.wow,
                "mom": r.mom,
                "yoy": r.yoy,
            }
            for r in rows
        ]
    finally:
        db.close()


@app.get("/api/latest")
def get_latest():
    db = SessionLocal()
    try:
        row = db.query(CCIPrice).order_by(CCIPrice.date.desc()).first()
        if not row:
            raise HTTPException(status_code=404, detail="No data yet")
        return {
            "date": str(row.date),
            "latest": row.latest,
            "dod": row.dod,
            "wow": row.wow,
            "mom": row.mom,
            "yoy": row.yoy,
        }
    finally:
        db.close()


@app.get("/api/coking/prices")
def get_coking_prices(
    days: int = Query(default=90, ge=0),
    start_date: date | None = None,
    end_date: date | None = None,
):
    db = SessionLocal()
    try:
        rows = (
            _filter_price_dates(db.query(CokingCCIPrice), CokingCCIPrice, days, start_date, end_date)
            .order_by(CokingCCIPrice.date, CokingCCIPrice.name)
            .all()
        )
        # Group by date, return {date, low_s, high_s, ...} rows
        by_date: dict = {}
        for r in rows:
            d = str(r.date)
            if d not in by_date:
                by_date[d] = {"date": d}
            key = "low_s" if "Low S" in r.name else "high_s"
            by_date[d][key] = r.latest
            by_date[d][f"{key}_dod"] = r.dod
            by_date[d][f"{key}_wow"] = r.wow
            by_date[d][f"{key}_mom"] = r.mom
            by_date[d][f"{key}_yoy"] = r.yoy
        return list(by_date.values())
    finally:
        db.close()


@app.get("/api/coking/latest")
def get_coking_latest():
    db = SessionLocal()
    try:
        rows = (
            db.query(CokingCCIPrice)
            .order_by(CokingCCIPrice.date.desc())
            .limit(2)
            .all()
        )
        if not rows:
            raise HTTPException(status_code=404, detail="No coking data yet")
        result = {"date": str(rows[0].date)}
        for r in rows:
            key = "low_s" if "Low S" in r.name else "high_s"
            result[key] = r.latest
            result[f"{key}_dod"] = r.dod
            result[f"{key}_wow"] = r.wow
            result[f"{key}_mom"] = r.mom
            result[f"{key}_yoy"] = r.yoy
        return result
    finally:
        db.close()


@app.post("/api/scrape")
def trigger_scrape():
    from scraper import run
    try:
        data = run()
        return {"status": "ok", "data": {**data, "date": str(data["date"])}}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/scrape/coking")
def trigger_coking_scrape():
    from scraper import run_coking
    try:
        data_list = run_coking()
        return {
            "status": "ok",
            "data": [{**d, "date": str(d["date"])} for d in data_list],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
