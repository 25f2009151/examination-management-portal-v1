from datetime import datetime

from sqlalchemy import update

from extensions import db
from models import Examination


def close_expired_windows():
    now = datetime.now()
    slot_result = db.session.execute(update(Examination).where(
        Examination.status == "Slot Creation",
        Examination.slot_creation_end <= now,
    ).values(status="Closed"))
    booking_result = db.session.execute(update(Examination).where(
        Examination.status == "Booking Open",
        Examination.slot_booking_end <= now,
    ).values(status="Closed"))
    if slot_result.rowcount or booking_result.rowcount:
        db.session.commit()
