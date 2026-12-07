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
            cls.student_id, cls.examiner_id, cls.slot_id = student.id, examiner.id, slot.id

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
            booking = self.Booking.query.filter_by(student_id=self.student_id, slot_id=self.slot_id).one()
            self.assertEqual((slot.available_seats, slot.status, booking.status), (0, "Full", "Booked"))
            booking_id = booking.id

        self.assertEqual(client.post(f"/student/bookings/{booking_id}/cancel").status_code, 302)
        with self.app.app_context():
            slot = self.db.session.get(self.ExaminationSlot, self.slot_id)
            booking = self.db.session.get(self.Booking, booking_id)
            self.assertEqual((slot.available_seats, slot.status, booking.status), (1, "Available", "Cancelled"))

    def test_evaluation_completes_booking(self):
        from models import Course, Examination, ExaminationRubric, ExaminationSlot, User

        with self.app.app_context():
            now = datetime.now()
            course = Course(code="EVAL", name="Evaluation Course")
            exam = Examination(course=course, name="Assessment", exam_type="Assessment", duration=30,
                               max_marks=100, status="Booking Open",
                               slot_creation_start=now - timedelta(days=3),
                               slot_creation_end=now - timedelta(days=2),
                               slot_booking_start=now - timedelta(days=1),
                               slot_booking_end=now + timedelta(hours=1))
            rubric = ExaminationRubric(examination=exam, criterion_name="Work", max_marks=100, weightage=100)
            start = now + timedelta(days=2)
            examiner = self.db.session.get(User, self.examiner_id)
            slot = ExaminationSlot(examination=exam, examiner=examiner.examiner_profile,
                                   date=start.date(), start_time=start.time().replace(second=0, microsecond=0),
                                   end_time=(start + timedelta(hours=1)).time().replace(second=0, microsecond=0),
                                   max_capacity=1, available_seats=1)
            self.db.session.add_all([rubric, slot])
            self.db.session.commit()
            slot_id, rubric_id = slot.id, rubric.id

        client = self.app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(self.student_id)
            session["_fresh"] = True
        client.post(f"/student/slots/{slot_id}/book")
        with self.app.app_context():
            booking = self.Booking.query.filter_by(student_id=self.student_id, slot_id=slot_id).one()
            self.assertEqual(booking.status, "Booked")
            booking_id = booking.id

        with client.session_transaction() as session:
            session["_user_id"] = str(self.examiner_id)
        response = client.post(f"/examiner/bookings/{booking_id}/evaluate",
                               data={f"score_{rubric_id}": "84", "remarks": "Good work"})
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            booking = self.db.session.get(self.Booking, booking_id)
            self.assertEqual(booking.status, "Completed")
            self.assertEqual(booking.evaluation.total_marks, 84)
            self.assertEqual(booking.evaluation.remarks, "Good work")

    def test_expired_booking_window_closes_examination(self):
        from models import Course, Examination

        with self.app.app_context():
            now = datetime.now()
            exam = Examination(
                course=Course(code="OLD", name="Old Course"), name="Old Viva",
                exam_type="Viva", duration=30, max_marks=100, status="Booking Open",
                slot_creation_start=now - timedelta(days=4),
                slot_creation_end=now - timedelta(days=3),
                slot_booking_start=now - timedelta(days=2),
                slot_booking_end=now - timedelta(days=1),
            )
            self.db.session.add(exam)
            self.db.session.commit()
            exam_id = exam.id

        self.app.test_client().get("/")
        with self.app.app_context():
            self.assertEqual(self.db.session.get(Examination, exam_id).status, "Closed")

    def test_admin_reschedule_updates_both_slots(self):
        from models import Booking, Course, Examination, ExaminationSlot, User

        with self.app.app_context():
            examiner = self.db.session.get(User, self.examiner_id).examiner_profile
            exam = Examination(course=Course(code="MOVE", name="Move Course"), name="Move Viva",
                               exam_type="Viva", duration=30, max_marks=100)
            day = (datetime.now() + timedelta(days=4)).date()
            old = ExaminationSlot(examination=exam, examiner=examiner, date=day,
                                  start_time=datetime.strptime("10:00", "%H:%M").time(),
                                  end_time=datetime.strptime("11:00", "%H:%M").time(),
                                  max_capacity=1, available_seats=0, status="Full")
            new = ExaminationSlot(examination=exam, examiner=examiner, date=day,
                                  start_time=datetime.strptime("12:00", "%H:%M").time(),
                                  end_time=datetime.strptime("13:00", "%H:%M").time(),
                                  max_capacity=1, available_seats=1)
            booking = Booking(student_id=self.student_id, slot=old)
            self.db.session.add_all([old, new, booking])
            self.db.session.commit()
            booking_id, old_id, new_id, exam_id = booking.id, old.id, new.id, exam.id
            admin_id = User.query.filter_by(role="admin").one().id

        client = self.app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(admin_id)
            session["_fresh"] = True
        response = client.post(f"/admin/bookings/{booking_id}/reschedule", data={"slot_id": new_id})
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            booking = self.db.session.get(Booking, booking_id)
            old = self.db.session.get(ExaminationSlot, old_id)
            new = self.db.session.get(ExaminationSlot, new_id)
            self.assertEqual(booking.slot_id, new_id)
            self.assertEqual((old.available_seats, old.status), (1, "Available"))
            self.assertEqual((new.available_seats, new.status), (0, "Full"))
            self.assertEqual(len(booking.changes), 1)
            self.assertEqual(booking.changes[0].previous_slot_id, old_id)
        history = client.get(f"/admin/examinations/{exam_id}/history")
        self.assertEqual(history.status_code, 200)
        self.assertIn(b"Reschedules", history.data)
        self.assertIn(f"Booking #{booking_id}".encode(), history.data)

    def test_admin_reassigns_approved_examiner(self):
        from models import Course, Examination, ExaminationSlot, ExaminerProfile, User

        with self.app.app_context():
            first = self.db.session.get(User, self.examiner_id).examiner_profile
            other = User(username="otherexaminer", email="other@example.com",
                         full_name="Other Examiner", role="examiner")
            other.set_password("example")
            other.examiner_profile = ExaminerProfile(name="Other Examiner", status="approved")
            exam = Examination(course=Course(code="ASSIGN", name="Assign Course"),
                               name="Assign Viva", exam_type="Viva", duration=30, max_marks=100)
            exam.assigned_examiners = [first, other.examiner_profile]
            slot = ExaminationSlot(examination=exam, examiner=first,
                                   date=(datetime.now() + timedelta(days=5)).date(),
                                   start_time=datetime.strptime("10:00", "%H:%M").time(),
                                   end_time=datetime.strptime("11:00", "%H:%M").time(),
                                   max_capacity=1, available_seats=1)
            self.db.session.add_all([other, slot])
            self.db.session.commit()
            slot_id, first_id, other_id = slot.id, first.id, other.examiner_profile.id
            admin_id = User.query.filter_by(role="admin").one().id

        client = self.app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(admin_id)
            session["_fresh"] = True
        self.assertEqual(client.post(f"/admin/slots/{slot_id}/reassign",
                                     data={"examiner_id": other_id}).status_code, 302)
        with self.app.app_context():
            slot = self.db.session.get(ExaminationSlot, slot_id)
            self.assertEqual(slot.examiner_id, other_id)
            self.assertEqual(len(slot.assignment_changes), 1)
            self.assertEqual(slot.assignment_changes[0].previous_examiner_id, first_id)

    def test_student_cannot_open_another_students_result(self):
        from models import Booking, Evaluation, User

        with self.app.app_context():
            other = User(username="otherstudent", email="otherstudent@example.com",
                         full_name="Other Student", role="student")
            other.set_password("example")
            booking = Booking(student=other, slot_id=self.slot_id, status="Completed")
            booking.evaluation = Evaluation(examiner_id=self.db.session.get(User, self.examiner_id).examiner_profile.id,
                                            total_marks=79, remarks="Private feedback")
            self.db.session.add(booking)
            self.db.session.commit()
            booking.slot.examination.status = "Completed"
            self.db.session.commit()
            booking_id, other_id = booking.id, other.id

        client = self.app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(self.student_id)
            session["_fresh"] = True
        self.assertEqual(client.get(f"/student/bookings/{booking_id}").status_code, 404)
        self.assertEqual(client.post(f"/student/bookings/{booking_id}/cancel").status_code, 404)
        self.assertNotIn(b"Private feedback", client.get("/student/history").data)

        with client.session_transaction() as session:
            session["_user_id"] = str(other_id)
        own_result = client.get(f"/student/bookings/{booking_id}")
        self.assertEqual(own_result.status_code, 200)
        self.assertIn(b"Private feedback", own_result.data)


if __name__ == "__main__":
    unittest.main()
