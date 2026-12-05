from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user

from decorators import role_required
from extensions import db
from models import User

student_bp = Blueprint("student", __name__, url_prefix="/student")


@student_bp.route("/dashboard")
@role_required("student")
def dashboard():
    return render_template("student/dashboard.html")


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
