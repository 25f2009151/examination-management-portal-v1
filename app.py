import os
from flask import Flask, render_template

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
    db.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    with app.app_context():
        db.create_all()
        seed_admin()

    from routes.auth import auth_bp
    from routes.admin import admin_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)

    @app.route("/")
    def index():
        return render_template("index.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
