from functools import wraps
from flask import abort, flash, redirect, url_for
from flask_login import current_user, login_required, logout_user


def role_required(*roles):
    def decorator(func):
        @wraps(func)
        @login_required
        def wrapper(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            if current_user.role == "examiner":
                profile = current_user.examiner_profile
                if profile is None or profile.status != "approved":
                    logout_user()
                    flash("Your examiner account is waiting for approval or deactivated.", "warning")
                    return redirect(url_for("auth.login"))
            return func(*args, **kwargs)

        return wrapper

    return decorator
