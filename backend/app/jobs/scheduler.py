"""Joburile programate (APScheduler), intr-un proces separat de API.

Ruleaza ca serviciu separat in docker-compose (`scheduler`), ca sa nu fie pornit de fiecare
proces uvicorn (WEB_CONCURRENCY) si sa nu trimita acelasi email de doua ori.

    python -m app.jobs.scheduler
"""

import logging

from apscheduler.schedulers.blocking import BlockingScheduler

from app.db.session import SessionLocal
from app.jobs.booking_reminders import create_reminders
from app.jobs.lobby_reminders import notify_underfilled_lobbies
from app.jobs.send_notifications import send_pending

log = logging.getLogger("campus.scheduler")


def run_once() -> None:
    """Un ciclu: creeaza notificarile programate, apoi trimite tot ce e netrimis."""
    with SessionLocal() as db:
        reminders = create_reminders(db)
        lobbies = notify_underfilled_lobbies(db)
        sent = send_pending(db)
    if reminders or lobbies or sent:
        log.info("remindere=%s echipe_incomplete=%s emailuri=%s", reminders, lobbies, sent)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    scheduler = BlockingScheduler(timezone="Europe/Bucharest")
    # max_instances=1: un ciclu nou nu porneste cat timp cel vechi inca trimite
    scheduler.add_job(run_once, "interval", minutes=1, max_instances=1, coalesce=True)
    log.info("Scheduler pornit: notificari la fiecare minut")
    run_once()
    scheduler.start()


if __name__ == "__main__":
    main()
