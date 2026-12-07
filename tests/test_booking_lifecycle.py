import os
import tempfile
import unittest
from datetime import datetime, timedelta


class BookingLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(cls.directory.name, "test.db").replace("\\", "/")
        from app import app
        from extensions import db
        from models import Booking, Course, Examination, ExaminationSlot, ExaminerProfile, User

        cls.app, cls.db = app, db
        cls.Booking, cls.ExaminationSlot = Booking, ExaminationSlot
        with app.app_context():
            student = User(username="student", email="student@example.com", full_name="Student", role="student")
            student.set_password("example")
            examiner = User(username="examiner", email="examiner@example.com", full_name="Examiner", role="examiner")
            examiner.set_password("example")
            examiner.examiner_profile = ExaminerProfile(name="Examiner", status="approved")
            now = datetime.now()
            course = Course(code="TEST", name="Test Course")
            exam = Examination(
                course=course, name="Viva", exam_type="Viva", duration=30,
                max_marks=100, status="Booking Open",
                slot_creation_start=now - timedelta(days=3),
                slot_creation_end=now - timedelta(days=2),
                slot_booking_start=now - timedelta(days=1),
                slot_booking_end=now + timedelta(hours=1),
            )
            start = now + timedelta(days=3)
            slot = ExaminationSlot(
                examination=exam, examiner=examiner.examiner_profile,
                date=start.date(), start_time=start.time().replace(second=0, microsecond=0),
                end_time=(start + timedelta(hours=1)).time().replace(second=0, microsecond=0),
                max_capacity=1, available_seats=1,
            )
            db.session.add_all([student, examiner, slot])
            db.session.commit()
            cls.student_id, cls.slot_id = student.id, slot.id

    @classmethod
    def tearDownClass(cls):
        with cls.app.app_context():
            cls.db.session.remove()
            cls.db.engine.dispose()
        cls.directory.cleanup()

    def test_full_slot_reopens_on_cancellation(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(self.student_id)
            session["_fresh"] = True

        self.assertEqual(client.post(f"/student/slots/{self.slot_id}/book").status_code, 302)
        with self.app.app_context():
            slot = self.db.session.get(self.ExaminationSlot, self.slot_id)
            booking = self.Booking.query.filter_by(student_id=self.student_id).one()
            self.assertEqual((slot.available_seats, slot.status, booking.status), (0, "Full", "Booked"))
            booking_id = booking.id

        self.assertEqual(client.post(f"/student/bookings/{booking_id}/cancel").status_code, 302)
        with self.app.app_context():
            slot = self.db.session.get(self.ExaminationSlot, self.slot_id)
            booking = self.db.session.get(self.Booking, booking_id)
            self.assertEqual((slot.available_seats, slot.status, booking.status), (1, "Available", "Cancelled"))


if __name__ == "__main__":
    unittest.main()
