# Examination Management Portal (EMP)

An Examination Management Portal web application built for **Modern Application Development I (MAD-I)** that enables **Admin**, **Examiners**, and **Students** to manage examination schedules, examiner availability, rubric-based evaluation, slot booking, and result tracking based on their roles.

## Tech Stack

- **Backend:** Python, Flask, Flask-Login, Flask-SQLAlchemy
- **Frontend:** Jinja2 templates, HTML, CSS, Bootstrap
- **Database:** SQLite (created programmatically)

## Issues & fixes

- **M0:** Initialized repo had an empty `README.md` on `origin/main` from GitHub setup; overwrote it with the project overview and `.gitignore` rules so `venv/`, `__pycache__/`, `*.db`, and `instance/` are excluded cleanly.
- **M1:** Calling `db.create_all()` before importing `models.py` would skip table creation; imported `models` explicitly in `app.py` and checked `User.query.filter_by(role="admin").first()` before seeding so restarts never create duplicate admins.
- **M2:** Login originally sent every role to the same home page. Added protected dashboard routes for each role and redirected users to their own dashboard after login.
