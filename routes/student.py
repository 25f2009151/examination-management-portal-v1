from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import case, or_, update

from decorators import role_required
from extensions import db
from models import Booking, Course, Examination, ExaminationSlot, User

student_bp = Blueprint("student", __name__, url_prefix="/student")
EXAM_TYPES = ("Viva", "Practical", "Project Demo", "Assessment")


@student_bp.route("/dashboard")
@role_required("student")
def dashboard():
    now = datetime.now()
    records = Booking.query.filter_by(student_id=current_user.id).all()
    upcoming = sorted(
        (
            booking for booking in records
            if booking.status == "Booked"
            and datetime.combine(booking.slot.date, booking.slot.start_time) > now
        ),
        key=lambda booking: (booking.slot.date, booking.slot.start_time),
    )
    counts = {
        "Available examinations": Examination.query.join(Course).filter(
            Course.status == "Active",
            Examination.status == "Booking Open",
            Examination.slot_booking_start <= now,
            Examination.slot_booking_end > now,
        ).count(),
        "Active bookings": sum(booking.status == "Booked" for booking in records),
        "Upcoming exams": len(upcoming),
        "Published results": sum(
            booking.status == "Completed" and booking.evaluation is not None
            and booking.slot.examination.status == "Completed"
            for booking in records
        ),
    }
    return render_template(
        "student/dashboard.html", counts=counts,
        next_booking=upcoming[0] if upcoming else None,
    )


@student_bp.route("/profile", methods=["GET", "POST"])
@role_required("student")
def profile():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        roll_number = request.form.get("roll_number", "").strip()
        phone = request.form.get("phone", "").strip()
        department = request.form.get("department", "").strip()
        if not full_name or len(full_name) > 120 or not email or len(email) > 120 or "@" not in email:
            flash("Enter a valid name and email address.", "danger")
        elif len(roll_number) > 50 or len(phone) > 30 or len(department) > 100:
            flash("One or more profile fields are too long.", "danger")
        elif User.query.filter(User.email == email, User.id != current_user.id).first():
            flash("That email address is already registered.", "danger")
        else:
            current_user.full_name = full_name
            current_user.email = email
            current_user.roll_number = roll_number or None
            current_user.phone = phone or None
            current_user.department = department or None
            db.session.commit()
            flash("Profile updated.", "success")
            return redirect(url_for("student.profile"))
    return render_template("student/profile.html")


@student_bp.route("/examinations")
@role_required("student")
def examinations():
    now = datetime.now()
    search = request.args.get("q", "").strip()[:100]
    exam_type = request.args.get("type", "").strip()
    query = Examination.query.join(Course).filter(
        Course.status == "Active",
        Examination.status == "Booking Open",
        Examination.slot_booking_start <= now,
        Examination.slot_booking_end > now,
    )
    if search:
        match = f"%{search}%"
        query = query.filter(or_(
            Examination.name.ilike(match), Course.name.ilike(match), Course.code.ilike(match)
        ))
    if exam_type in EXAM_TYPES:
        query = query.filter(Examination.exam_type == exam_type)
    exams = query.order_by(Course.code, Examination.name).all()
    return render_template(
        "student/examinations.html", examinations=exams,
        search=search, selected_type=exam_type, exam_types=EXAM_TYPES,
    )


@student_bp.route("/examinations/<int:exam_id>/slots")
@role_required("student")
def available_slots(exam_id):
    exam = db.session.get(Examination, exam_id)
    if exam is None:
        abort(404)
    now = datetime.now()
    if (exam.course.status != "Active" or exam.status != "Booking Open"
            or not exam.slot_booking_start or not exam.slot_booking_end
            or not exam.slot_booking_start <= now < exam.slot_booking_end):
        flash("Booking is not open for this examination.", "warning")
        return redirect(url_for("student.examinations"))
    candidates = ExaminationSlot.query.filter(
        ExaminationSlot.examination_id == exam_id,
        ExaminationSlot.status == "Available",
        ExaminationSlot.available_seats > 0,
        ExaminationSlot.date >= now.date(),
    ).order_by(ExaminationSlot.date, ExaminationSlot.start_time).all()
    slots = [
        slot for slot in candidates
        if datetime.combine(slot.date, slot.start_time) > now
    ]
    return render_template("student/available_slots.html", exam=exam, slots=slots)


@student_bp.route("/slots/<int:slot_id>/book", methods=["POST"])
@role_required("student")
def book_slot(slot_id):
    slot = db.session.get(ExaminationSlot, slot_id)
    if slot is None:
        abort(404)
    exam = slot.examination
    now = datetime.now()
    if (exam.course.status != "Active" or exam.status != "Booking Open"
            or not exam.slot_booking_start or not exam.slot_booking_end
            or not exam.slot_booking_start <= now < exam.slot_booking_end):
        flash("Booking is closed for this examination.", "danger")
    elif Booking.query.join(Booking.slot).filter(
        Booking.student_id == current_user.id,
        ExaminationSlot.examination_id == exam.id,
        Booking.status.in_(("Booked", "Completed")),
    ).first():
        flash("You already have a booking for this examination.", "danger")
    elif slot.status != "Available" or slot.available_seats <= 0:
        flash("This slot is full or unavailable.", "danger")
    elif datetime.combine(slot.date, slot.start_time) <= now:
        flash("This slot has already started.", "danger")
    else:
        seats = ExaminationSlot.available_seats
        result = db.session.execute(
            update(ExaminationSlot).where(
                ExaminationSlot.id == slot_id,
                ExaminationSlot.status == "Available",
                seats > 0,
            ).values(
                available_seats=seats - 1,
                status=case((seats == 1, "Full"), else_="Available"),
            )
        )
        if result.rowcount == 0:
            db.session.rollback()
            flash("This slot is full or unavailable.", "danger")
        else:
            db.session.add(Booking(student_id=current_user.id, slot_id=slot_id))
            db.session.commit()
            flash("Slot booked successfully.", "success")
            return redirect(url_for("student.dashboard"))
    return redirect(url_for("student.examinations"))


@student_bp.route("/bookings")
@role_required("student")
def bookings():
    records = Booking.query.filter_by(student_id=current_user.id).order_by(Booking.booking_date.desc()).all()
    now = datetime.now()
    cancellable_ids = {
        booking.id for booking in records
        if booking.status == "Booked" and booking.slot.examination.slot_booking_end
        and now < booking.slot.examination.slot_booking_end
        and now < datetime.combine(booking.slot.date, booking.slot.start_time)
    }
    return render_template("student/bookings.html", bookings=records, cancellable_ids=cancellable_ids)


@student_bp.route("/schedule")
@role_required("student")
def schedule():
    now = datetime.now()
    candidates = Booking.query.join(Booking.slot).filter(
        Booking.student_id == current_user.id,
        Booking.status == "Booked",
        ExaminationSlot.date >= now.date(),
    ).order_by(ExaminationSlot.date, ExaminationSlot.start_time).all()
    upcoming = [
        booking for booking in candidates
        if datetime.combine(booking.slot.date, booking.slot.start_time) > now
    ]
    return render_template("student/schedule.html", upcoming=upcoming)


@student_bp.route("/history")
@role_required("student")
def history():
    now = datetime.now()
    records = Booking.query.filter_by(student_id=current_user.id).order_by(Booking.booking_date.desc()).all()
    past = [
        booking for booking in records
        if booking.status in ("Cancelled", "Completed")
        or datetime.combine(booking.slot.date, booking.slot.start_time) <= now
    ]
    return render_template("student/history.html", bookings=past)


@student_bp.route("/bookings/<int:booking_id>")
@role_required("student")
def booking_detail(booking_id):
    booking = Booking.query.filter_by(id=booking_id, student_id=current_user.id).first()
    if booking is None:
        abort(404)
    published = (booking.status == "Completed" and booking.evaluation is not None
                 and booking.slot.examination.status == "Completed")
    return render_template("student/booking_detail.html", booking=booking, published=published)


@student_bp.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
@role_required("student")
def cancel_booking(booking_id):
    booking = Booking.query.filter_by(id=booking_id, student_id=current_user.id).first()
    if booking is None:
        abort(404)
    now = datetime.now()
    if booking.status != "Booked":
        flash("Only an active booking can be cancelled.", "danger")
    elif (not booking.slot.examination.slot_booking_end
            or now >= booking.slot.examination.slot_booking_end
            or now >= datetime.combine(booking.slot.date, booking.slot.start_time)):
        flash("The cancellation deadline has passed.", "danger")
    else:
        seats = ExaminationSlot.available_seats
        restored = db.session.execute(update(ExaminationSlot).where(
            ExaminationSlot.id == booking.slot_id,
            ExaminationSlot.status.in_(("Available", "Full")),
            seats < ExaminationSlot.max_capacity,
        ).values(available_seats=seats + 1, status="Available"))
        if restored.rowcount == 0:
            db.session.rollback()
            flash("This booking could not be cancelled. Please contact an admin.", "danger")
        else:
            booking.status = "Cancelled"
            db.session.commit()
            flash("Booking cancelled. The seat is available again.", "success")
    return redirect(url_for("student.bookings"))
