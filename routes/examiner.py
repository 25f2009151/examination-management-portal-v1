from datetime import datetime, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from decorators import role_required
from extensions import db
from models import Examination, ExaminationSlot

examiner_bp = Blueprint("examiner", __name__, url_prefix="/examiner")


@examiner_bp.route("/dashboard")
@role_required("examiner")
def dashboard():
    exams = sorted(
        current_user.examiner_profile.assigned_exams,
        key=lambda exam: (exam.course.code, exam.name),
    )
    return render_template("examiner/dashboard.html", examinations=exams)


@examiner_bp.route("/profile", methods=["GET", "POST"])
@role_required("examiner")
def profile():
    examiner = current_user.examiner_profile
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone = request.form.get("phone", "").strip()
        department = request.form.get("department", "").strip()
        if not full_name or len(full_name) > 120 or len(phone) > 30 or len(department) > 100:
            flash("Enter a name and keep all fields within the allowed lengths.", "danger")
        else:
            current_user.full_name = full_name
            current_user.phone = phone or None
            current_user.department = department or None
            examiner.name = full_name
            examiner.contact_details = phone or current_user.email
            examiner.department = department or None
            db.session.commit()
            flash("Profile updated.", "success")
            return redirect(url_for("examiner.profile"))
    return render_template("examiner/profile.html", examiner=examiner)


@examiner_bp.route("/slots")
@role_required("examiner")
def slots():
    records = ExaminationSlot.query.filter_by(examiner_id=current_user.examiner_profile.id).order_by(
        ExaminationSlot.date, ExaminationSlot.start_time
    ).all()
    return render_template("examiner/slots.html", slots=records)


@examiner_bp.route("/examinations/<int:exam_id>/slots/new", methods=["GET", "POST"])
@role_required("examiner")
def create_slot(exam_id):
    exam = db.session.get(Examination, exam_id)
    profile = current_user.examiner_profile
    if exam is None or exam not in profile.assigned_exams:
        abort(403)
    now = datetime.now()
    if exam.status != "Slot Creation" or not exam.slot_creation_start or not exam.slot_creation_end or not (
        exam.slot_creation_start <= now < exam.slot_creation_end
    ):
        flash("Slot creation is closed for this examination.", "warning")
        return redirect(url_for("examiner.dashboard"))
    if request.method == "POST":
        try:
            slot_date = datetime.strptime(request.form.get("date", ""), "%Y-%m-%d").date()
            start_time = datetime.strptime(request.form.get("start_time", ""), "%H:%M").time()
            end_time = datetime.strptime(request.form.get("end_time", ""), "%H:%M").time()
            capacity = int(request.form.get("max_capacity", ""))
        except ValueError:
            flash("Enter a valid date, time, and capacity.", "danger")
            return render_template("examiner/slot_form.html", exam=exam, slot=None)
        starts_at = datetime.combine(slot_date, start_time)
        ends_at = datetime.combine(slot_date, end_time)
        if starts_at <= now or ends_at <= starts_at:
            flash("Choose a future slot with an end time after its start time.", "danger")
        elif ends_at - starts_at < timedelta(minutes=exam.duration):
            flash("The slot must be at least as long as the examination duration.", "danger")
        elif capacity <= 0:
            flash("Capacity must be greater than zero.", "danger")
        elif ExaminationSlot.query.filter(
            ExaminationSlot.examiner_id == profile.id,
            ExaminationSlot.date == slot_date,
            ExaminationSlot.start_time < end_time,
            ExaminationSlot.end_time > start_time,
            ExaminationSlot.status != "Cancelled",
        ).first():
            flash("You already have a slot during that time.", "danger")
        else:
            db.session.add(ExaminationSlot(
                examination=exam, examiner=profile, date=slot_date,
                start_time=start_time, end_time=end_time,
                max_capacity=capacity, available_seats=capacity,
            ))
            db.session.commit()
            flash("Slot created.", "success")
            return redirect(url_for("examiner.slots"))
    return render_template("examiner/slot_form.html", exam=exam, slot=None)
