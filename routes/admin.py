from flask import Blueprint, render_template

from decorators import role_required
from models import Booking, Course, Examination, ExaminationSlot, User

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@role_required("admin")
def dashboard():
    counts = {
        "Courses": Course.query.count(),
        "Examinations": Examination.query.count(),
        "Examiners": User.query.filter_by(role="examiner").count(),
        "Students": User.query.filter_by(role="student").count(),
        "Slots": ExaminationSlot.query.count(),
        "Bookings": Booking.query.count(),
    }
    return render_template("admin/dashboard.html", counts=counts)
