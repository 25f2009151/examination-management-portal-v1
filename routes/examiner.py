from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user

from decorators import role_required
from extensions import db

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
