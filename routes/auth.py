from flask import Blueprint, flash, redirect, render_template, request, url_for

from extensions import db
from models import User

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    return render_template("index.html")


@auth_bp.route("/register/student", methods=["GET", "POST"])
def register_student():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        full_name = request.form.get("full_name", "").strip()
        roll_number = request.form.get("roll_number", "").strip()
        phone = request.form.get("phone", "").strip()
        department = request.form.get("department", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not username or not email or not full_name or not password:
            flash("Please fill in all required fields.", "danger")
            return render_template("auth/register_student.html")

        if confirm_password and password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("auth/register_student.html")

        existing = User.query.filter(
            (User.username == username) | (User.email == email)
        ).first()
        if existing:
            flash("Username or email is already registered.", "danger")
            return render_template("auth/register_student.html")

        student = User(
            username=username,
            email=email,
            full_name=full_name,
            role="student",
            roll_number=roll_number or None,
            phone=phone or None,
            department=department or None,
        )
        student.set_password(password)
        db.session.add(student)
        db.session.commit()

        flash("Student registration successful. Please log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register_student.html")
