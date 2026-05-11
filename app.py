"""FastAPI app: dashboard UI + JSON API + manual scrape trigger."""

from contextlib import asynccontextmanager
from datetime import date, timedelta

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from database import CCIPrice, SessionLocal, init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="CCI Coal Dashboard", lifespan=lifespan)
templates = Jinja2Templates(directory="templates")


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    return templates.TemplateResponse("dashboard.html", {"request": request})


@app.get("/api/prices")
def get_prices(days: int = 90):
    db = SessionLocal()
    try:
        cutoff = date.today() - timedelta(days=days)
        rows = (
            db.query(CCIPrice)
            .filter(CCIPrice.date >= cutoff)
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


@app.post("/api/scrape")
def trigger_scrape():
    """Manually trigger a scrape (runs synchronously)."""
    from scraper import run
    try:
        data = run()
        return {"status": "ok", "data": {**data, "date": str(data["date"])}}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
