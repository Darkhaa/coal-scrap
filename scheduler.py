"""Standalone scheduler: runs both scrapers immediately then daily at 18:00 CST."""

from apscheduler.schedulers.blocking import BlockingScheduler

from scraper import run, run_coking


def job():
    try:
        run()
    except Exception as e:
        print(f"[scheduler] thermal error: {e}")
    try:
        run_coking()
    except Exception as e:
        print(f"[scheduler] coking error: {e}")


if __name__ == "__main__":
    scheduler = BlockingScheduler(timezone="UTC")
    # 10:00 UTC = 18:00 CST
    scheduler.add_job(job, "cron", hour=10, minute=0, id="daily_scrape")
    print("[scheduler] running immediately then daily at 18:00 CST…")
    job()
    scheduler.start()
