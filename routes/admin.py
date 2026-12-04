from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func

from decorators import role_required
from extensions import db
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
