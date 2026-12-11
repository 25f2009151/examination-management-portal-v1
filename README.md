# Examination Management Portal (EMP)

An Examination Management Portal web application built for **Modern Application Development I (MAD-I)** that enables **Admin**, **Examiners**, and **Students** to manage examination schedules, examiner availability, rubric-based evaluation, slot booking, and result tracking based on their roles.

## Tech Stack

- **Backend:** Python, Flask, Flask-Login, Flask-SQLAlchemy
- **Frontend:** Jinja2 templates, HTML, CSS, Bootstrap
- **Database:** SQLite (created programmatically)

## Setup and run

Use Python 3.12. From the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000`. On the first run, the app creates `instance/emp.db` and an admin account. Log in with username `admin` and password `admin123`. Students and examiners can register from the home page; an admin must approve an examiner before they can use examiner pages.

To run the automated tests from the project folder:

```powershell
python -m unittest discover -s tests -v
```

## Issues & fixes

- **M0:** Initialized repo had an empty `README.md` on `origin/main` from GitHub setup; overwrote it with the project overview and `.gitignore` rules so `venv/`, `__pycache__/`, `*.db`, and `instance/` are excluded cleanly.
- **M1:** Calling `db.create_all()` before importing `models.py` would skip table creation; imported `models` explicitly in `app.py` and checked `User.query.filter_by(role="admin").first()` before seeding so restarts never create duplicate admins.
- **M2:** Login originally sent every role to the same home page. Added protected dashboard routes for each role and redirected users to their own dashboard after login.
- **M3:** Deleting a course or examination with dependent records could remove exam history. Admin removal now blocks courses with examinations and examinations with slots; courses can be set to Inactive instead.
- **M4:** Direct slot and booking URLs needed the same examiner ownership checks as the dashboard. Shared ownership helpers now reject another examiner's IDs before showing or changing records.
- **M5:** Booking and cancellation could leave seat counts inconsistent. Booking now checks the window, duplicate records, and capacity before reducing seats; cancellation restores a seat before the deadline.
- **M6:** An examination could be marked Completed before a scheduled slot had finished. Completion now waits until every slot has ended and every active booking has been evaluated or cancelled.
