"""Runs the scraper once immediately, then daily at 18:30 China time (10:30 UTC)."""

from apscheduler.schedulers.blocking import BlockingScheduler

from scraper import run


def job():
    try:
        run()
    except Exception as e:
        print(f"[scheduler] error: {e}")


if __name__ == "__main__":
    scheduler = BlockingScheduler(timezone="UTC")
    # 10:30 UTC = 18:30 CST — after sxcoal publishes the daily price
    scheduler.add_job(job, "cron", hour=10, minute=30, id="daily_scrape")
    print("[scheduler] running immediately then daily at 18:30 CST…")
    job()
    scheduler.start()
