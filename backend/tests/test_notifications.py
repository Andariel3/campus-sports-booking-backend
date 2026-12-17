"""IP-18 / IP-62: notificari pe email (outbox in tabela notifications)."""

import logging
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.clock import now
from app.core.config import Settings
from app.jobs import send_notifications
from app.jobs.booking_reminders import create_reminders
from app.models import Notification, NotificationType, Reservation, UserRole
from app.services import email_service
from app.services.notification_templates import render
from tests.conftest import local_slot


def reserve(client, headers, resource_id, days=2, hour=18):
    start, end = local_slot(days, hour)
    response = client.post(
        "/api/v1/reservations",
        json={"resourceId": resource_id, "start": start.isoformat(), "end": end.isoformat()},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def types_for(db, user_id):
    db.expire_all()
    return [n.type for n in db.query(Notification).filter_by(user_id=user_id).order_by("id")]


def test_new_reservation_queues_confirmation(client: TestClient, make_user, court, db) -> None:
    user, headers = make_user(UserRole.STUDENT)

    reserve(client, headers, court.id)

    assert types_for(db, user.id) == [NotificationType.BOOKING_CONFIRMATION]


def test_admin_cancellation_notifies_owner(client: TestClient, make_user, court, db) -> None:
    owner, owner_headers = make_user(UserRole.STUDENT)
    _, admin = make_user(UserRole.ADMINISTRATOR)
    own_id = reserve(client, owner_headers, court.id, hour=10)
    other_id = reserve(client, owner_headers, court.id, hour=12)

    client.delete(f"/api/v1/reservations/{own_id}", headers=owner_headers)
    client.delete(f"/api/v1/reservations/{other_id}", headers=admin)

    # anularea proprie nu trimite email; cea facuta de admin da
    assert types_for(db, owner.id).count(NotificationType.BOOKING_CANCELLATION) == 1


def test_no_show_is_notified(client: TestClient, make_user, court, db) -> None:
    student, _ = make_user(UserRole.STUDENT)
    _, admin = make_user(UserRole.ADMINISTRATOR)
    reservation = Reservation(
        user_id=student.id,
        resource_id=court.id,
        start_time=now() - timedelta(hours=1),
        end_time=now(),
        amount=Decimal("40"),
    )
    db.add(reservation)
    db.commit()

    response = client.post(f"/api/v1/reservations/{reservation.id}/no-show", headers=admin)

    assert response.status_code == 200, response.text
    assert NotificationType.NO_SHOW_RECORDED in types_for(db, student.id)


def test_reminder_two_hours_before_only_once(make_user, court, db) -> None:
    student, _ = make_user(UserRole.STUDENT)
    soon = Reservation(
        user_id=student.id,
        resource_id=court.id,
        start_time=now() + timedelta(minutes=90),
        end_time=now() + timedelta(minutes=150),
        amount=Decimal("40"),
    )
    later = Reservation(
        user_id=student.id,
        resource_id=court.id,
        start_time=now() + timedelta(hours=5),
        end_time=now() + timedelta(hours=6),
        amount=Decimal("40"),
    )
    db.add_all([soon, later])
    db.commit()

    assert create_reminders(db) == 1
    assert create_reminders(db) == 0
    reminder = db.query(Notification).filter_by(type=NotificationType.BOOKING_REMINDER).one()
    assert reminder.booking_id == soon.id


def test_send_pending_marks_sent_and_retries_failures(
    client: TestClient, make_user, court, db, monkeypatch
) -> None:
    ok_user, ok_headers = make_user(UserRole.STUDENT)
    bad_user, bad_headers = make_user(UserRole.STUDENT)
    reserve(client, ok_headers, court.id, hour=10)
    reserve(client, bad_headers, court.id, hour=12)
    outbox = []

    def fake_send(to, subject, body, settings=None):
        if to == bad_user.email:
            raise OSError("SMTP indisponibil")
        outbox.append((to, subject, body))

    monkeypatch.setattr(send_notifications, "send_email", fake_send)

    assert send_notifications.send_pending(db) == 1
    assert [to for to, _, _ in outbox] == [ok_user.email]
    assert outbox[0][1].startswith("Rezervare confirmata: Teren tenis 1")
    db.expire_all()
    sent = {n.user_id: n.is_sent for n in db.query(Notification)}
    assert sent == {ok_user.id: True, bad_user.id: False}


def test_notifications_for_finished_bookings_are_not_emailed(
    make_user, court, db, monkeypatch
) -> None:
    user, _ = make_user(UserRole.STUDENT)
    past = Reservation(
        user_id=user.id,
        resource_id=court.id,
        start_time=now() - timedelta(days=2, hours=1),
        end_time=now() - timedelta(days=2),
        amount=Decimal("40"),
    )
    db.add(past)
    db.flush()
    db.add(
        Notification(
            user_id=user.id, booking_id=past.id, type=NotificationType.BOOKING_CONFIRMATION
        )
    )
    db.commit()
    monkeypatch.setattr(send_notifications, "send_email", pytest.fail)

    assert send_notifications.send_pending(db) == 0
    db.expire_all()
    assert db.query(Notification).one().is_sent is True


@pytest.mark.parametrize("kind", list(NotificationType))
def test_every_notification_type_has_a_template(make_user, court, db, kind) -> None:
    user, _ = make_user(UserRole.STUDENT)
    start, end = local_slot(2, 18)
    reservation = Reservation(
        user_id=user.id, resource_id=court.id, start_time=start, end_time=end, amount=Decimal("40")
    )
    db.add(reservation)
    db.commit()

    subject, body = render(
        Notification(user_id=user.id, booking_id=reservation.id, type=kind),
        user,
        reservation,
        "http://localhost:8080/",
    )

    assert "Teren tenis 1" in subject
    assert body.startswith("Salut, Test!")
    assert "http://localhost:8080/rezervarile-mele" in body


def test_without_smtp_host_email_is_only_logged(caplog, monkeypatch) -> None:
    monkeypatch.setattr(email_service.smtplib, "SMTP", pytest.fail)

    with caplog.at_level(logging.INFO, logger="campus.email"):
        email_service.send_email("a@student.usv.ro", "Subiect", "Text", Settings(smtp_host=""))

    assert "Subiect" in caplog.text


def test_with_smtp_host_email_goes_through_smtp(monkeypatch) -> None:
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            calls.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            calls.append(("starttls",))

        def login(self, user, password):
            calls.append(("login", user))

        def send_message(self, message):
            calls.append(("send", message["To"], message["Subject"]))

    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)
    settings = Settings(smtp_host="mailpit", smtp_port=1025, smtp_starttls=False, smtp_user="")

    email_service.send_email("a@student.usv.ro", "Subiect", "Text", settings)

    assert calls == [("connect", "mailpit", 1025), ("send", "a@student.usv.ro", "Subiect")]
