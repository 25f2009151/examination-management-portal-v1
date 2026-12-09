from datetime import datetime
from math import isfinite

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import case, func, or_, update

from decorators import role_required
from extensions import db
from models import Booking, BookingChange, Course, EvaluationScore, Examination, ExaminationRubric, ExaminationSlot, ExaminerProfile, SlotAssignmentChange, User

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
EXAM_TYPES = ("Viva", "Practical", "Project Demo", "Assessment")
EXAM_STATUSES = ("Draft", "Slot Creation", "Booking Open", "Closed", "Completed")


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


@admin_bp.route("/courses")
@role_required("admin")
def courses():
    return render_template("admin/courses.html", courses=Course.query.order_by(Course.code).all())


@admin_bp.route("/courses/new", methods=["GET", "POST"])
@role_required("admin")
def create_course():
    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        if not code or not name or len(code) > 30 or len(name) > 150:
            flash("Enter a course code and name within the allowed lengths.", "danger")
        elif Course.query.filter(func.lower(Course.code) == code.lower()).first():
            flash("That course code already exists.", "danger")
        else:
            db.session.add(Course(code=code, name=name, description=description))
            db.session.commit()
            flash("Course created.", "success")
            return redirect(url_for("admin.courses"))
    return render_template("admin/course_form.html", course=None)


@admin_bp.route("/courses/<int:course_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def edit_course(course_id):
    course = db.session.get(Course, course_id)
    if course is None:
        abort(404)
    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        status = request.form.get("status", "")
        existing = Course.query.filter(func.lower(Course.code) == code.lower(), Course.id != course_id).first()
        if not code or not name or len(code) > 30 or len(name) > 150:
            flash("Enter a course code and name within the allowed lengths.", "danger")
        elif existing:
            flash("That course code already exists.", "danger")
        elif status not in ("Active", "Inactive"):
            flash("Choose a valid course status.", "danger")
        else:
            course.code = code
            course.name = name
            course.description = description
            course.status = status
            db.session.commit()
            flash("Course updated.", "success")
            return redirect(url_for("admin.courses"))
    return render_template("admin/course_form.html", course=course)


@admin_bp.route("/courses/<int:course_id>/delete", methods=["POST"])
@role_required("admin")
def delete_course(course_id):
    course = db.session.get(Course, course_id)
    if course is None:
        abort(404)
    if course.examinations:
        flash("This course has examinations and cannot be removed. Set it to Inactive instead.", "danger")
    else:
        db.session.delete(course)
        db.session.commit()
        flash("Course removed.", "success")
    return redirect(url_for("admin.courses"))


@admin_bp.route("/examinations")
@role_required("admin")
def examinations():
    exams = Examination.query.join(Course).order_by(Course.code, Examination.name).all()
    return render_template("admin/examinations.html", examinations=exams)


@admin_bp.route("/examinations/new", methods=["GET", "POST"])
@role_required("admin")
def create_examination():
    courses = Course.query.filter_by(status="Active").order_by(Course.code).all()
    if request.method == "POST":
        course_id = request.form.get("course_id", type=int)
        course = db.session.get(Course, course_id) if course_id else None
        name = request.form.get("name", "").strip()
        exam_type = request.form.get("exam_type", "")
        duration = request.form.get("duration", type=int)
        max_marks = request.form.get("max_marks", type=int)
        if course is None or course.status != "Active":
            flash("Choose an active course.", "danger")
        elif not name or len(name) > 150 or exam_type not in EXAM_TYPES:
            flash("Enter a valid examination name and type.", "danger")
        elif duration is None or duration <= 0 or max_marks is None or max_marks <= 0:
            flash("Duration and maximum marks must be positive whole numbers.", "danger")
        else:
            exam = Examination(
                course=course, name=name, exam_type=exam_type,
                duration=duration, max_marks=max_marks,
            )
            db.session.add(exam)
            db.session.commit()
            flash("Examination created.", "success")
            return redirect(url_for("admin.examinations"))
    return render_template("admin/examination_form.html", courses=courses, exam_types=EXAM_TYPES, exam=None)


@admin_bp.route("/examinations/<int:exam_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def edit_examination(exam_id):
    exam = db.session.get(Examination, exam_id)
    if exam is None:
        abort(404)
    courses = Course.query.order_by(Course.code).all()
    approved_examiners = ExaminerProfile.query.filter_by(status="approved").join(User).order_by(User.full_name).all()
    if request.method == "POST":
        course_id = request.form.get("course_id", type=int)
        course = db.session.get(Course, course_id) if course_id else None
        name = request.form.get("name", "").strip()
        exam_type = request.form.get("exam_type", "")
        duration = request.form.get("duration", type=int)
        max_marks = request.form.get("max_marks", type=int)
        examiner_ids = request.form.getlist("examiner_ids")
        selected_examiners = ExaminerProfile.query.filter(
            ExaminerProfile.id.in_(examiner_ids), ExaminerProfile.status == "approved"
        ).all() if examiner_ids else []
        if course is None or (course.status != "Active" and course.id != exam.course_id):
            flash("Choose an active course.", "danger")
        elif not name or len(name) > 150 or exam_type not in EXAM_TYPES:
            flash("Enter a valid examination name and type.", "danger")
        elif duration is None or duration <= 0 or max_marks is None or max_marks <= 0:
            flash("Duration and maximum marks must be positive whole numbers.", "danger")
        elif sum(rubric.max_marks for rubric in exam.rubrics) > max_marks:
            flash("Maximum marks cannot be less than the total rubric marks.", "danger")
        elif len(selected_examiners) != len(set(examiner_ids)):
            flash("Choose only approved examiners.", "danger")
        else:
            exam.course = course
            exam.name = name
            exam.exam_type = exam_type
            exam.duration = duration
            exam.max_marks = max_marks
            exam.assigned_examiners = selected_examiners
            db.session.commit()
            flash("Examination updated.", "success")
            return redirect(url_for("admin.examinations"))
    return render_template(
        "admin/examination_form.html", courses=courses, exam_types=EXAM_TYPES,
        exam=exam, approved_examiners=approved_examiners,
    )


@admin_bp.route("/examinations/<int:exam_id>/delete", methods=["POST"])
@role_required("admin")
def delete_examination(exam_id):
    exam = db.session.get(Examination, exam_id)
    if exam is None:
        abort(404)
    if exam.slots:
        flash("This examination has slots and cannot be removed.", "danger")
    else:
        db.session.delete(exam)
        db.session.commit()
        flash("Examination removed.", "success")
    return redirect(url_for("admin.examinations"))


def _get_examination(exam_id):
    exam = db.session.get(Examination, exam_id)
    if exam is None:
        abort(404)
    return exam


def _rubric_error(exam, rubric, name, marks, weightage):
    if not name or len(name) > 120:
        return "Enter a criterion name within 120 characters."
    if marks is None or weightage is None or not isfinite(marks) or not isfinite(weightage):
        return "Enter valid marks and weightage."
    if marks <= 0 or weightage <= 0:
        return "Marks and weightage must be greater than zero."
    others = [item for item in exam.rubrics if item.id != (rubric.id if rubric else None)]
    if any(item.criterion_name.casefold() == name.casefold() for item in others):
        return "That criterion already exists for this examination."
    if sum(item.max_marks for item in others) + marks > exam.max_marks + 1e-9:
        return "Total rubric marks cannot exceed the examination maximum."
    if sum(item.weightage for item in others) + weightage > 100 + 1e-9:
        return "Total rubric weightage cannot exceed 100%."
    return None


@admin_bp.route("/examinations/<int:exam_id>/rubrics")
@role_required("admin")
def rubrics(exam_id):
    exam = _get_examination(exam_id)
    total_marks = sum(item.max_marks for item in exam.rubrics)
    total_weightage = sum(item.weightage for item in exam.rubrics)
    return render_template(
        "admin/rubrics.html", exam=exam,
        total_marks=total_marks, total_weightage=total_weightage,
    )


@admin_bp.route("/examinations/<int:exam_id>/rubrics/new", methods=["GET", "POST"])
@role_required("admin")
def create_rubric(exam_id):
    exam = _get_examination(exam_id)
    if request.method == "POST":
        name = request.form.get("criterion_name", "").strip()
        marks = request.form.get("max_marks", type=float)
        weightage = request.form.get("weightage", type=float)
        error = _rubric_error(exam, None, name, marks, weightage)
        if error:
            flash(error, "danger")
        else:
            db.session.add(ExaminationRubric(
                examination=exam, criterion_name=name, max_marks=marks,
                weightage=weightage, description=request.form.get("description", "").strip(),
            ))
            db.session.commit()
            flash("Rubric criterion added.", "success")
            return redirect(url_for("admin.rubrics", exam_id=exam_id))
    return render_template("admin/rubric_form.html", exam=exam, rubric=None)


@admin_bp.route("/examinations/<int:exam_id>/rubrics/<int:rubric_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def edit_rubric(exam_id, rubric_id):
    exam = _get_examination(exam_id)
    rubric = db.session.get(ExaminationRubric, rubric_id)
    if rubric is None or rubric.examination_id != exam_id:
        abort(404)
    if request.method == "POST":
        name = request.form.get("criterion_name", "").strip()
        marks = request.form.get("max_marks", type=float)
        weightage = request.form.get("weightage", type=float)
        error = _rubric_error(exam, rubric, name, marks, weightage)
        if error:
            flash(error, "danger")
        elif EvaluationScore.query.filter_by(rubric_id=rubric_id).first():
            flash("A criterion with submitted scores cannot be changed.", "danger")
        else:
            rubric.criterion_name = name
            rubric.max_marks = marks
            rubric.weightage = weightage
            rubric.description = request.form.get("description", "").strip()
            db.session.commit()
            flash("Rubric criterion updated.", "success")
            return redirect(url_for("admin.rubrics", exam_id=exam_id))
    return render_template("admin/rubric_form.html", exam=exam, rubric=rubric)


@admin_bp.route("/examinations/<int:exam_id>/rubrics/<int:rubric_id>/delete", methods=["POST"])
@role_required("admin")
def delete_rubric(exam_id, rubric_id):
    _get_examination(exam_id)
    rubric = db.session.get(ExaminationRubric, rubric_id)
    if rubric is None or rubric.examination_id != exam_id:
        abort(404)
    if EvaluationScore.query.filter_by(rubric_id=rubric_id).first():
        flash("A criterion with submitted scores cannot be removed.", "danger")
    else:
        db.session.delete(rubric)
        db.session.commit()
        flash("Rubric criterion removed.", "success")
    return redirect(url_for("admin.rubrics", exam_id=exam_id))


@admin_bp.route("/examinations/<int:exam_id>/timeline", methods=["GET", "POST"])
@role_required("admin")
def edit_timeline(exam_id):
    exam = _get_examination(exam_id)
    fields = (
        "slot_creation_start", "slot_creation_end",
        "slot_booking_start", "slot_booking_end",
    )
    if request.method == "POST":
        status = request.form.get("status", "")
        dates = {}
        invalid_date = False
        for field in fields:
            value = request.form.get(field, "").strip()
            try:
                dates[field] = datetime.strptime(value, "%Y-%m-%dT%H:%M") if value else None
            except ValueError:
                invalid_date = True
        if status not in EXAM_STATUSES:
            flash("Choose a valid examination status.", "danger")
        elif invalid_date:
            flash("Enter valid dates and times.", "danger")
        elif status == "Draft" and exam.slots:
            flash("An examination with slots cannot return to Draft.", "danger")
        elif exam.status == "Completed" and status != "Completed":
            flash("A completed examination cannot be reopened.", "danger")
        elif status != "Draft" and any(value is None for value in dates.values()):
            flash("Set all four window dates before advancing beyond Draft.", "danger")
        elif any(dates.values()) and not all(dates.values()):
            flash("Set all four window dates or leave them all blank.", "danger")
        elif all(dates.values()) and not (
            dates["slot_creation_start"] < dates["slot_creation_end"]
            <= dates["slot_booking_start"] < dates["slot_booking_end"]
        ):
            flash("Set the slot creation window before the booking window, with each start before its end.", "danger")
        elif status == "Slot Creation" and not (
            dates["slot_creation_start"] <= datetime.now() < dates["slot_creation_end"]
        ):
            flash("Slot Creation status requires an active slot creation window.", "danger")
        elif status == "Booking Open" and not (
            dates["slot_booking_start"] <= datetime.now() < dates["slot_booking_end"]
        ):
            flash("Booking Open status requires an active booking window.", "danger")
        elif status == "Completed" and dates["slot_booking_end"] > datetime.now():
            flash("The booking window must end before completing an examination.", "danger")
        elif status == "Completed" and any(
            booking.status == "Booked" for slot in exam.slots for booking in slot.bookings
        ):
            flash("Evaluate or cancel all active bookings before completing an examination.", "danger")
        elif status == "Completed" and any(
            datetime.combine(slot.date, slot.end_time) > datetime.now() for slot in exam.slots
        ):
            flash("All examination slots must finish before results can be published.", "danger")
        else:
            for field, value in dates.items():
                setattr(exam, field, value)
            exam.status = status
            db.session.commit()
            flash("Examination timeline and status updated.", "success")
            return redirect(url_for("admin.examinations"))
    return render_template("admin/timeline_form.html", exam=exam, statuses=EXAM_STATUSES, fields=fields)


@admin_bp.route("/examinations/<int:exam_id>/window/<action>", methods=["POST"])
@role_required("admin")
def change_exam_window(exam_id, action):
    exam = _get_examination(exam_id)
    now = datetime.now()
    if action == "open_slots" and exam.status in ("Draft", "Closed"):
        if not exam.slot_creation_start or not exam.slot_creation_end or not (exam.slot_creation_start <= now < exam.slot_creation_end):
            flash("Slot creation can open only during its configured window.", "danger")
        else:
            exam.status = "Slot Creation"
    elif action == "close_slots" and exam.status == "Slot Creation":
        exam.status = "Closed"
    elif action == "open_booking" and exam.status in ("Slot Creation", "Closed"):
        if not exam.slot_booking_start or not exam.slot_booking_end or not (exam.slot_booking_start <= now < exam.slot_booking_end):
            flash("Booking can open only during its configured window.", "danger")
        else:
            exam.status = "Booking Open"
    elif action == "close_booking" and exam.status == "Booking Open":
        exam.status = "Closed"
    else:
        abort(400)
    db.session.commit()
    return redirect(url_for("admin.examinations"))


@admin_bp.route("/students")
@role_required("admin")
def students():
    records = User.query.filter_by(role="student").order_by(User.full_name).all()
    return render_template("admin/students.html", students=records)


@admin_bp.route("/slots")
@role_required("admin")
def slots():
    records = ExaminationSlot.query.order_by(ExaminationSlot.date, ExaminationSlot.start_time).all()
    return render_template("admin/slots.html", slots=records)


@admin_bp.route("/slots/<int:slot_id>/reassign", methods=["GET", "POST"])
@role_required("admin")
def reassign_slot(slot_id):
    slot = db.session.get(ExaminationSlot, slot_id)
    if slot is None:
        abort(404)
    if (slot.status in ("Cancelled", "Completed")
            or datetime.combine(slot.date, slot.start_time) <= datetime.now()
            or any(booking.status == "Completed" for booking in slot.bookings)):
        flash("This slot can no longer be reassigned.", "danger")
        return redirect(url_for("admin.slots"))
    examiners = [profile for profile in slot.examination.assigned_examiners
                 if profile.status == "approved" and profile.id != slot.examiner_id]
    examiners.sort(key=lambda profile: profile.user.full_name)
    if request.method == "POST":
        replacement = next((profile for profile in examiners
                            if profile.id == request.form.get("examiner_id", type=int)), None)
        if replacement is None:
            flash("Choose an approved examiner assigned to this examination.", "danger")
        elif ExaminationSlot.query.filter(
            ExaminationSlot.examiner_id == replacement.id,
            ExaminationSlot.date == slot.date,
            ExaminationSlot.start_time < slot.end_time,
            ExaminationSlot.end_time > slot.start_time,
            ExaminationSlot.status != "Cancelled",
        ).first():
            flash("That examiner already has a slot at this time.", "danger")
        else:
            slot.assignment_changes.append(SlotAssignmentChange(
                previous_examiner_id=slot.examiner_id, new_examiner_id=replacement.id,
            ))
            slot.examiner_id = replacement.id
            db.session.commit()
            flash("Examiner reassigned.", "success")
            return redirect(url_for("admin.slots"))
    return render_template("admin/reassign_slot.html", slot=slot, examiners=examiners)


@admin_bp.route("/bookings")
@role_required("admin")
def bookings():
    records = Booking.query.order_by(Booking.booking_date.desc()).all()
    return render_template("admin/bookings.html", bookings=records)


@admin_bp.route("/examinations/<int:exam_id>/history")
@role_required("admin")
def examination_history(exam_id):
    exam = _get_examination(exam_id)
    slots = sorted(exam.slots, key=lambda slot: (slot.date, slot.start_time))
    bookings = Booking.query.join(Booking.slot).filter(
        ExaminationSlot.examination_id == exam_id,
    ).order_by(Booking.booking_date.desc()).all()
    return render_template("admin/examination_history.html", exam=exam, slots=slots, bookings=bookings)


@admin_bp.route("/bookings/<int:booking_id>/reschedule", methods=["GET", "POST"])
@role_required("admin")
def reschedule_booking(booking_id):
    booking = db.session.get(Booking, booking_id)
    if booking is None:
        abort(404)
    if booking.status != "Booked" or booking.evaluation is not None:
        flash("Only unevaluated active bookings can be rescheduled.", "danger")
        return redirect(url_for("admin.bookings"))
    now = datetime.now()
    slots = ExaminationSlot.query.filter(
        ExaminationSlot.examination_id == booking.slot.examination_id,
        ExaminationSlot.id != booking.slot_id,
        ExaminationSlot.status == "Available",
        ExaminationSlot.available_seats > 0,
        ExaminationSlot.date >= now.date(),
    ).order_by(ExaminationSlot.date, ExaminationSlot.start_time).all()
    slots = [slot for slot in slots if datetime.combine(slot.date, slot.start_time) > now]
    if request.method == "POST":
        target = next((slot for slot in slots if slot.id == request.form.get("slot_id", type=int)), None)
        duplicate = Booking.query.join(Booking.slot).filter(
            Booking.student_id == booking.student_id,
            Booking.id != booking.id,
            Booking.status.in_(("Booked", "Completed")),
            ExaminationSlot.examination_id == booking.slot.examination_id,
        ).first()
        if duplicate:
            flash("The student already has another active booking for this examination.", "danger")
        elif target is None:
            flash("Choose an available future slot for the same examination.", "danger")
        else:
            seats = ExaminationSlot.available_seats
            taken = db.session.execute(update(ExaminationSlot).where(
                ExaminationSlot.id == target.id,
                ExaminationSlot.status == "Available",
                seats > 0,
            ).values(
                available_seats=seats - 1,
                status=case((seats == 1, "Full"), else_="Available"),
            ))
            restored = db.session.execute(update(ExaminationSlot).where(
                ExaminationSlot.id == booking.slot_id,
                ExaminationSlot.status.in_(("Available", "Full")),
                seats < ExaminationSlot.max_capacity,
            ).values(available_seats=seats + 1, status="Available")) if taken.rowcount else None
            if not taken.rowcount or not restored.rowcount:
                db.session.rollback()
                flash("The slot availability changed. Please try again.", "danger")
            else:
                booking.changes.append(BookingChange(
                    previous_slot_id=booking.slot_id, new_slot_id=target.id,
                ))
                booking.slot_id = target.id
                db.session.commit()
                flash("Booking rescheduled.", "success")
                return redirect(url_for("admin.bookings"))
    return render_template("admin/reschedule_booking.html", booking=booking, slots=slots)


@admin_bp.route("/search")
@role_required("admin")
def search():
    term = request.args.get("q", "").strip()[:100]
    results = {"students": [], "examiners": [], "examinations": [], "bookings": []}
    if term:
        match_id = int(term) if term.isdecimal() else None
        name_match = f"%{term}%"
        results["students"] = User.query.filter(
            User.role == "student",
            or_(User.full_name.ilike(name_match), User.id == match_id),
        ).order_by(User.full_name).all()
        results["examiners"] = ExaminerProfile.query.join(User).filter(
            or_(User.full_name.ilike(name_match), User.id == match_id, ExaminerProfile.id == match_id),
        ).order_by(User.full_name).all()
        results["examinations"] = Examination.query.filter(
            or_(Examination.name.ilike(name_match), Examination.id == match_id),
        ).order_by(Examination.name).all()
        results["bookings"] = Booking.query.join(Booking.student).join(Booking.slot).join(ExaminationSlot.examination).filter(
            or_(Booking.id == match_id, User.full_name.ilike(name_match), Examination.name.ilike(name_match)),
        ).order_by(Booking.booking_date.desc()).all()
    return render_template("admin/search.html", term=term, results=results)


@admin_bp.route("/examiners")
@role_required("admin")
def examiners():
    profiles = ExaminerProfile.query.join(User).order_by(User.full_name).all()
    return render_template("admin/examiners.html", examiners=profiles)


@admin_bp.route("/examiners/new", methods=["GET", "POST"])
@role_required("admin")
def create_examiner():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        full_name = request.form.get("full_name", "").strip()
        phone = request.form.get("phone", "").strip()
        department = request.form.get("department", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        if not all((username, email, full_name, password)):
            flash("Fill in all required fields.", "danger")
        elif any((len(username) > 80, len(email) > 120, len(full_name) > 120)):
            flash("One or more fields are too long.", "danger")
        elif password != confirm_password:
            flash("Passwords do not match.", "danger")
        elif User.query.filter((User.username == username) | (User.email == email)).first():
            flash("Username or email is already registered.", "danger")
        else:
            examiner = User(
                username=username, email=email, full_name=full_name,
                role="examiner", phone=phone or None, department=department or None,
            )
            examiner.set_password(password)
            examiner.examiner_profile = ExaminerProfile(
                name=full_name, contact_details=phone or email,
                department=department or None, status="approved",
            )
            db.session.add(examiner)
            db.session.commit()
            flash("Examiner added and approved.", "success")
            return redirect(url_for("admin.examiners"))
    return render_template("admin/examiner_form.html")


@admin_bp.route("/examiners/<int:examiner_id>/approve", methods=["POST"])
@role_required("admin")
def approve_examiner(examiner_id):
    profile = db.session.get(ExaminerProfile, examiner_id)
    if profile is None:
        abort(404)
    profile.status = "approved"
    db.session.commit()
    flash("Examiner approved.", "success")
    return redirect(url_for("admin.examiners"))


@admin_bp.route("/examiners/<int:examiner_id>/deactivate", methods=["POST"])
@role_required("admin")
def deactivate_examiner(examiner_id):
    profile = db.session.get(ExaminerProfile, examiner_id)
    if profile is None:
        abort(404)
    profile.status = "deactivated"
    db.session.commit()
    flash("Examiner deactivated.", "success")
    return redirect(url_for("admin.examiners"))
