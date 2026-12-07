from datetime import datetime, timedelta
from math import isfinite

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from decorators import role_required
from extensions import db
from models import Booking, BookingChange, Evaluation, EvaluationScore, Examination, ExaminationSlot

examiner_bp = Blueprint("examiner", __name__, url_prefix="/examiner")


@examiner_bp.route("/dashboard")
@role_required("examiner")
def dashboard():
    examiner_id = current_user.examiner_profile.id
    exams = sorted(
        current_user.examiner_profile.assigned_exams,
        key=lambda exam: (exam.course.code, exam.name),
    )
    bookings = Booking.query.join(Booking.slot).filter(ExaminationSlot.examiner_id == examiner_id)
    counts = {
        "My slots": ExaminationSlot.query.filter_by(examiner_id=examiner_id).count(),
        "Students booked": bookings.filter(
            Booking.status.in_(("Booked", "Completed"))
        ).with_entities(func.count(func.distinct(Booking.student_id))).scalar(),
        "Pending evaluations": bookings.filter(
            Booking.status == "Booked", ~Booking.evaluation.has()
        ).count(),
    }
    return render_template("examiner/dashboard.html", examinations=exams, counts=counts)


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
    now = datetime.now()
    editable_ids = {
        slot.id for slot in records
        if slot.examination.slot_booking_start and now < slot.examination.slot_booking_start
        and slot.examination.status not in ("Booking Open", "Completed")
        and not slot.bookings and slot.status == "Available"
    }
    return render_template("examiner/slots.html", slots=records, editable_ids=editable_ids)


def _slot_values(exam, profile, exclude_id=None):
    try:
        slot_date = datetime.strptime(request.form.get("date", ""), "%Y-%m-%d").date()
        start_time = datetime.strptime(request.form.get("start_time", ""), "%H:%M").time()
        end_time = datetime.strptime(request.form.get("end_time", ""), "%H:%M").time()
        capacity = int(request.form.get("max_capacity", ""))
    except ValueError:
        return None, "Enter a valid date, time, and capacity."
    starts_at = datetime.combine(slot_date, start_time)
    ends_at = datetime.combine(slot_date, end_time)
    if starts_at <= datetime.now() or ends_at <= starts_at:
        return None, "Choose a future slot with an end time after its start time."
    if ends_at - starts_at < timedelta(minutes=exam.duration):
        return None, "The slot must be at least as long as the examination duration."
    if capacity <= 0:
        return None, "Capacity must be greater than zero."
    overlapping = ExaminationSlot.query.filter(
        ExaminationSlot.examiner_id == profile.id,
        ExaminationSlot.date == slot_date,
        ExaminationSlot.start_time < end_time,
        ExaminationSlot.end_time > start_time,
        ExaminationSlot.status != "Cancelled",
    )
    if exclude_id is not None:
        overlapping = overlapping.filter(ExaminationSlot.id != exclude_id)
    if overlapping.first():
        return None, "You already have a slot during that time."
    return {
        "date": slot_date, "start_time": start_time, "end_time": end_time,
        "max_capacity": capacity,
    }, None


def _owned_slot(slot_id):
    slot = db.session.get(ExaminationSlot, slot_id)
    if slot is None or slot.examiner_id != current_user.examiner_profile.id:
        abort(403)
    return slot


def _owned_booking(booking_id):
    booking = db.session.get(Booking, booking_id)
    if booking is None or booking.slot.examiner_id != current_user.examiner_profile.id:
        abort(403)
    return booking


def _editable_slot(slot_id):
    slot = _owned_slot(slot_id)
    if slot.status != "Available":
        flash("This slot is no longer available for changes.", "warning")
        return None
    if (slot.examination.slot_booking_start is None
            or datetime.now() >= slot.examination.slot_booking_start
            or slot.examination.status in ("Booking Open", "Completed")):
        flash("This slot cannot be changed after booking starts.", "warning")
        return None
    if slot.bookings:
        flash("This slot already has bookings and cannot be changed.", "warning")
        return None
    return slot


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
        values, error = _slot_values(exam, profile)
        if error:
            flash(error, "danger")
        else:
            db.session.add(ExaminationSlot(
                examination=exam, examiner=profile, available_seats=values["max_capacity"],
                **values,
            ))
            db.session.commit()
            flash("Slot created.", "success")
            return redirect(url_for("examiner.slots"))
    return render_template("examiner/slot_form.html", exam=exam, slot=None)


@examiner_bp.route("/slots/<int:slot_id>/edit", methods=["GET", "POST"])
@role_required("examiner")
def edit_slot(slot_id):
    slot = _editable_slot(slot_id)
    if slot is None:
        return redirect(url_for("examiner.slots"))
    if request.method == "POST":
        values, error = _slot_values(slot.examination, current_user.examiner_profile, exclude_id=slot_id)
        if error:
            flash(error, "danger")
        else:
            for field, value in values.items():
                setattr(slot, field, value)
            slot.available_seats = values["max_capacity"]
            db.session.commit()
            flash("Slot updated.", "success")
            return redirect(url_for("examiner.slots"))
    return render_template("examiner/slot_form.html", exam=slot.examination, slot=slot)


@examiner_bp.route("/slots/<int:slot_id>/delete", methods=["POST"])
@role_required("examiner")
def delete_slot(slot_id):
    slot = _editable_slot(slot_id)
    if slot is not None:
        if BookingChange.query.filter(
            (BookingChange.previous_slot_id == slot_id) | (BookingChange.new_slot_id == slot_id)
        ).first() or slot.assignment_changes:
            flash("This slot is part of booking history and cannot be removed.", "warning")
        else:
            db.session.delete(slot)
            db.session.commit()
            flash("Slot removed.", "success")
    return redirect(url_for("examiner.slots"))


@examiner_bp.route("/slots/<int:slot_id>/students")
@role_required("examiner")
def slot_students(slot_id):
    slot = _owned_slot(slot_id)
    bookings = Booking.query.filter(
        Booking.slot_id == slot_id, Booking.status.in_(("Booked", "Completed"))
    ).order_by(Booking.booking_date).all()
    return render_template("examiner/slot_students.html", slot=slot, bookings=bookings)


@examiner_bp.route("/bookings/<int:booking_id>/evaluate", methods=["GET", "POST"])
@role_required("examiner")
def evaluate_booking(booking_id):
    booking = _owned_booking(booking_id)
    if booking.status != "Booked" or booking.evaluation is not None:
        flash("This booking cannot be evaluated again.", "warning")
        return redirect(url_for("examiner.slot_students", slot_id=booking.slot_id))
    exam = booking.slot.examination
    rubrics = sorted(exam.rubrics, key=lambda rubric: rubric.id)
    if not rubrics or abs(sum(r.max_marks for r in rubrics) - exam.max_marks) > 1e-6 or abs(
        sum(r.weightage for r in rubrics) - 100
    ) > 1e-6:
        flash("The examination rubric must total its maximum marks and 100% weightage before evaluation.", "danger")
        return redirect(url_for("examiner.slot_students", slot_id=booking.slot_id))
    if request.method == "POST":
        scores = []
        for rubric in rubrics:
            marks = request.form.get(f"score_{rubric.id}", type=float)
            if marks is None or not isfinite(marks) or marks < 0 or marks > rubric.max_marks:
                flash(f"Enter marks from 0 to {rubric.max_marks:g} for {rubric.criterion_name}.", "danger")
                return render_template("examiner/evaluate.html", booking=booking, rubrics=rubrics)
            scores.append((rubric, marks))
        evaluation = Evaluation(
            booking=booking, examiner_id=current_user.examiner_profile.id,
            total_marks=sum(marks for _, marks in scores),
            remarks=request.form.get("remarks", "").strip(),
        )
        evaluation.criterion_scores = [
            EvaluationScore(rubric=rubric, marks_awarded=marks) for rubric, marks in scores
        ]
        booking.status = "Completed"
        db.session.add(evaluation)
        db.session.commit()
        flash("Evaluation submitted.", "success")
        return redirect(url_for("examiner.slot_students", slot_id=booking.slot_id))
    return render_template("examiner/evaluate.html", booking=booking, rubrics=rubrics)
