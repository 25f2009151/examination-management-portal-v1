from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="student")  # admin, examiner, student
    phone = db.Column(db.String(30))
    department = db.Column(db.String(100))
    roll_number = db.Column(db.String(50))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    examiner_profile = db.relationship(
        "ExaminerProfile", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    bookings = db.relationship("Booking", back_populates="student", cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class ExaminerProfile(db.Model):
    __tablename__ = "examiner_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    contact_details = db.Column(db.String(150))
    department = db.Column(db.String(100))
    status = db.Column(db.String(20), nullable=False, default="pending")  # pending, approved, deactivated
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    user = db.relationship("User", back_populates="examiner_profile")
    assigned_exams = db.relationship(
        "Examination", secondary="examination_examiners", back_populates="assigned_examiners"
    )
    slots = db.relationship("ExaminationSlot", back_populates="examiner")


examination_examiners = db.Table(
    "examination_examiners",
    db.Column("examination_id", db.Integer, db.ForeignKey("examinations.id"), primary_key=True),
    db.Column("examiner_id", db.Integer, db.ForeignKey("examiner_profiles.id"), primary_key=True),
)


class Course(db.Model):
    __tablename__ = "courses"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False, default="Active")  # Active, Inactive
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    examinations = db.relationship("Examination", back_populates="course")


class Examination(db.Model):
    __tablename__ = "examinations"

    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey("courses.id"), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    exam_type = db.Column(db.String(40), nullable=False)  # Viva, Practical, Project Demo, Assessment
    duration = db.Column(db.Integer, nullable=False)  # duration in minutes
    max_marks = db.Column(db.Integer, nullable=False, default=100)
    slot_creation_start = db.Column(db.DateTime)
    slot_creation_end = db.Column(db.DateTime)
    slot_booking_start = db.Column(db.DateTime)
    slot_booking_end = db.Column(db.DateTime)
    status = db.Column(db.String(30), nullable=False, default="Draft")  # Draft, Slot Creation, Booking Open, Closed, Completed
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    course = db.relationship("Course", back_populates="examinations")
    assigned_examiners = db.relationship(
        "ExaminerProfile", secondary="examination_examiners", back_populates="assigned_exams"
    )
    rubrics = db.relationship(
        "ExaminationRubric", back_populates="examination", cascade="all, delete-orphan"
    )
    slots = db.relationship(
        "ExaminationSlot", back_populates="examination", cascade="all, delete-orphan"
    )


class ExaminationRubric(db.Model):
    __tablename__ = "examination_rubrics"

    id = db.Column(db.Integer, primary_key=True)
    examination_id = db.Column(db.Integer, db.ForeignKey("examinations.id"), nullable=False)
    criterion_name = db.Column(db.String(120), nullable=False)
    max_marks = db.Column(db.Float, nullable=False)
    weightage = db.Column(db.Float, nullable=False)  # percentage weightage
    description = db.Column(db.Text)

    examination = db.relationship("Examination", back_populates="rubrics")


class ExaminationSlot(db.Model):
    __tablename__ = "examination_slots"

    id = db.Column(db.Integer, primary_key=True)
    examination_id = db.Column(db.Integer, db.ForeignKey("examinations.id"), nullable=False)
    examiner_id = db.Column(db.Integer, db.ForeignKey("examiner_profiles.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    max_capacity = db.Column(db.Integer, nullable=False)
    available_seats = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="Available")  # Available, Full, Cancelled, Completed
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    examination = db.relationship("Examination", back_populates="slots")
    examiner = db.relationship("ExaminerProfile", back_populates="slots")
    bookings = db.relationship("Booking", back_populates="slot", cascade="all, delete-orphan")
    assignment_changes = db.relationship(
        "SlotAssignmentChange", back_populates="slot", cascade="all, delete-orphan",
        order_by="SlotAssignmentChange.changed_at.desc()",
    )


class SlotAssignmentChange(db.Model):
    __tablename__ = "slot_assignment_changes"

    id = db.Column(db.Integer, primary_key=True)
    slot_id = db.Column(db.Integer, db.ForeignKey("examination_slots.id"), nullable=False)
    previous_examiner_id = db.Column(db.Integer, db.ForeignKey("examiner_profiles.id"), nullable=False)
    new_examiner_id = db.Column(db.Integer, db.ForeignKey("examiner_profiles.id"), nullable=False)
    changed_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    slot = db.relationship("ExaminationSlot", back_populates="assignment_changes")
    previous_examiner = db.relationship("ExaminerProfile", foreign_keys=[previous_examiner_id])
    new_examiner = db.relationship("ExaminerProfile", foreign_keys=[new_examiner_id])


class Booking(db.Model):
    __tablename__ = "bookings"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    slot_id = db.Column(db.Integer, db.ForeignKey("examination_slots.id"), nullable=False)
    booking_date = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="Booked")  # Booked, Cancelled, Completed

    student = db.relationship("User", back_populates="bookings")
    slot = db.relationship("ExaminationSlot", back_populates="bookings")
    evaluation = db.relationship(
        "Evaluation", back_populates="booking", uselist=False, cascade="all, delete-orphan"
    )
    changes = db.relationship(
        "BookingChange", back_populates="booking", cascade="all, delete-orphan",
        order_by="BookingChange.changed_at.desc()",
    )


class BookingChange(db.Model):
    __tablename__ = "booking_changes"

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id"), nullable=False)
    previous_slot_id = db.Column(db.Integer, db.ForeignKey("examination_slots.id"), nullable=False)
    new_slot_id = db.Column(db.Integer, db.ForeignKey("examination_slots.id"), nullable=False)
    changed_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    booking = db.relationship("Booking", back_populates="changes")
    previous_slot = db.relationship("ExaminationSlot", foreign_keys=[previous_slot_id])
    new_slot = db.relationship("ExaminationSlot", foreign_keys=[new_slot_id])


class Evaluation(db.Model):
    __tablename__ = "evaluations"

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id"), unique=True, nullable=False)
    examiner_id = db.Column(db.Integer, db.ForeignKey("examiner_profiles.id"), nullable=False)
    total_marks = db.Column(db.Float, nullable=False, default=0.0)
    remarks = db.Column(db.Text)
    evaluated_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    booking = db.relationship("Booking", back_populates="evaluation")
    examiner = db.relationship("ExaminerProfile")
    criterion_scores = db.relationship(
        "EvaluationScore", back_populates="evaluation", cascade="all, delete-orphan"
    )


class EvaluationScore(db.Model):
    __tablename__ = "evaluation_scores"

    id = db.Column(db.Integer, primary_key=True)
    evaluation_id = db.Column(db.Integer, db.ForeignKey("evaluations.id"), nullable=False)
    rubric_id = db.Column(db.Integer, db.ForeignKey("examination_rubrics.id"), nullable=False)
    marks_awarded = db.Column(db.Float, nullable=False)

    evaluation = db.relationship("Evaluation", back_populates="criterion_scores")
    rubric = db.relationship("ExaminationRubric")
