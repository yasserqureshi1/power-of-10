from apscheduler.schedulers.background import BackgroundScheduler
from app.scraper import populate_database

def start_scheduler():
    scheduler = BackgroundScheduler()
    # Every Wednesday and Sunday at 02:00
    scheduler.add_job(populate_database, 'cron', day_of_week='wed,sun', hour=2)
    scheduler.start()
