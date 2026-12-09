import os
import secrets
from flask import Flask, redirect, render_template, url_for
from flask_login import current_user

from config import Config
from extensions import db, login_manager
import models
from models import User


def seed_admin():
    # create default admin only if none exists
    existing_admin = User.query.filter_by(role="admin").first()
    if existing_admin is None:
        admin = User(
            username="admin",
            email="admin@emp.local",
            full_name="Portal Admin",
            role="admin",
        )
        admin.set_password("admin123")
        db.session.add(admin)
        db.session.commit()


def create_app(config_class=Config):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    os.makedirs(app.instance_path, exist_ok=True)
    if not app.secret_key:
        key_path = os.path.join(app.instance_path, "secret_key")
        try:
            with open(key_path, "x", encoding="utf-8") as key_file:
                key_file.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        with open(key_path, encoding="utf-8") as key_file:
            app.secret_key = key_file.read().strip()
    db.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    with app.app_context():
        db.create_all()
        seed_admin()

    from routes.auth import auth_bp
    from routes.admin import admin_bp
    from routes.examiner import examiner_bp
    from routes.student import student_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(examiner_bp)
    app.register_blueprint(student_bp)

    from exam_status import close_expired_windows
    app.before_request(close_expired_windows)

    @app.route("/")
    def index():
        if current_user.is_authenticated:
            return redirect(url_for(f"{current_user.role}.dashboard"))
        return render_template("index.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
