from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func

from decorators import role_required
from extensions import db
from models import Booking, Course, Examination, ExaminationSlot, User

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
EXAM_TYPES = ("Viva", "Practical", "Project Demo", "Assessment")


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
    if request.method == "POST":
        course_id = request.form.get("course_id", type=int)
        course = db.session.get(Course, course_id) if course_id else None
        name = request.form.get("name", "").strip()
        exam_type = request.form.get("exam_type", "")
        duration = request.form.get("duration", type=int)
        max_marks = request.form.get("max_marks", type=int)
        if course is None or (course.status != "Active" and course.id != exam.course_id):
            flash("Choose an active course.", "danger")
        elif not name or len(name) > 150 or exam_type not in EXAM_TYPES:
            flash("Enter a valid examination name and type.", "danger")
        elif duration is None or duration <= 0 or max_marks is None or max_marks <= 0:
            flash("Duration and maximum marks must be positive whole numbers.", "danger")
        elif sum(rubric.max_marks for rubric in exam.rubrics) > max_marks:
            flash("Maximum marks cannot be less than the total rubric marks.", "danger")
        else:
            exam.course = course
            exam.name = name
            exam.exam_type = exam_type
            exam.duration = duration
            exam.max_marks = max_marks
            db.session.commit()
            flash("Examination updated.", "success")
            return redirect(url_for("admin.examinations"))
    return render_template("admin/examination_form.html", courses=courses, exam_types=EXAM_TYPES, exam=exam)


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
