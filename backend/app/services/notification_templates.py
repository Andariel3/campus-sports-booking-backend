"""Sabloanele emailurilor de notificare (IP-18), in romana."""

from app.core.clock import LOCAL_TZ, as_utc
from app.models.lobby import Notification, NotificationType
from app.models.reservation import Reservation
from app.models.user import User

SIGNATURE = "\n\nEchipa Campus Sports USV\n{app_url}/rezervarile-mele"


def _when(reservation: Reservation) -> str:
    start = as_utc(reservation.start_time).astimezone(LOCAL_TZ)
    end = as_utc(reservation.end_time).astimezone(LOCAL_TZ)
    return f"{start:%d.%m.%Y}, {start:%H:%M} - {end:%H:%M}"


def render(
    notification: Notification, user: User, reservation: Reservation | None, app_url: str
) -> tuple[str, str]:
    """Subiectul si textul emailului pentru o notificare."""
    name = reservation.resource.name if reservation else "facilitatea rezervata"
    when = _when(reservation) if reservation else ""
    hello = f"Salut, {user.first_name}!\n\n"
    texts = {
        NotificationType.BOOKING_CONFIRMATION: (
            f"Rezervare confirmata: {name}, {when}",
            f"Rezervarea ta la {name} pe {when} este confirmata.\n"
            "O poti anula din aplicatie cu cel putin 2 ore inainte.",
        ),
        NotificationType.BOOKING_CANCELLATION: (
            f"Rezervare anulata: {name}, {when}",
            f"Rezervarea la {name} pe {when} a fost anulata.",
        ),
        NotificationType.BOOKING_REMINDER: (
            f"Reminder: {name} incepe la {when.split(', ')[-1][:5]}",
            f"Iti amintim ca ai rezervare la {name} pe {when}.\n"
            "Daca nu mai poti ajunge, anuleaz-o cat mai repede ca locul sa ajunga la altcineva.",
        ),
        NotificationType.WAITLIST_SLOT_FREE: (
            f"S-a eliberat un loc: {name}, {when}",
            f"Erai pe lista de asteptare pentru {name} pe {when}. "
            "Intervalul s-a eliberat si rezervarea a trecut pe numele tau.",
        ),
        NotificationType.LOBBY_UNDERFILLED: (
            f"Echipa incompleta: {name}, {when}",
            f"Rezervarea deschisa la {name} pe {when} nu are inca toti coechipierii.\n"
            "O poti anula fara penalizare pana la ora de inceput.",
        ),
        NotificationType.MAINTENANCE_CANCELLATION: (
            f"Rezervare anulata pentru mentenanta: {name}, {when}",
            f"{name} este inchis pentru mentenanta in intervalul {when}, asa ca rezervarea "
            "ta a fost anulata. Poti alege alt interval din aplicatie.",
        ),
        NotificationType.NO_SHOW_RECORDED: (
            f"Neprezentare inregistrata: {name}, {when}",
            f"Administratorul a marcat neprezentarea ta la {name} pe {when}.\n"
            "La a doua neprezentare din aceeasi luna contul se blocheaza.",
        ),
    }
    subject, text = texts[notification.type]
    return subject, hello + text + SIGNATURE.format(app_url=app_url.rstrip("/"))
