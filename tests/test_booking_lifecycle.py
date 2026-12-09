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
            conflict = ExaminationSlot(examination=exam, examiner=other.examiner_profile,
                                       date=slot.date, start_time=slot.start_time, end_time=slot.end_time,
                                       max_capacity=1, available_seats=1)
            self.db.session.add_all([other, slot, conflict])
            self.db.session.commit()
            slot_id, conflict_id, first_id, other_id = slot.id, conflict.id, first.id, other.examiner_profile.id
            admin_id = User.query.filter_by(role="admin").one().id

        client = self.app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(admin_id)
            session["_fresh"] = True
        blocked = client.post(f"/admin/slots/{slot_id}/reassign", data={"examiner_id": other_id})
        self.assertEqual(blocked.status_code, 200)
        with self.app.app_context():
            slot = self.db.session.get(ExaminationSlot, slot_id)
            self.assertEqual(slot.examiner_id, first_id)
            self.db.session.delete(self.db.session.get(ExaminationSlot, conflict_id))
            self.db.session.commit()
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

    def test_full_admin_examiner_student_result_flow(self):
        from models import Booking, Course, Examination, ExaminationRubric, ExaminationSlot, User

        client = self.app.test_client()

        def act_as(user_id):
            with client.session_transaction() as session:
                session["_user_id"] = str(user_id)
                session["_fresh"] = True

        with self.app.app_context():
            admin_id = User.query.filter_by(role="admin").one().id
            examiner_profile_id = self.db.session.get(User, self.examiner_id).examiner_profile.id
        act_as(admin_id)
        self.assertEqual(client.post("/admin/courses/new", data={"code": "FLOW", "name": "Flow Course"}).status_code, 302)
        with self.app.app_context():
            course_id = Course.query.filter_by(code="FLOW").one().id
        self.assertEqual(client.post("/admin/examinations/new", data={
            "course_id": course_id, "name": "Flow Viva", "exam_type": "Viva",
            "duration": 30, "max_marks": 100,
        }).status_code, 302)
        with self.app.app_context():
            exam_id = Examination.query.filter_by(name="Flow Viva").one().id
        self.assertEqual(client.post(f"/admin/examinations/{exam_id}/edit", data={
            "course_id": course_id, "name": "Flow Viva", "exam_type": "Viva",
            "duration": 30, "max_marks": 100, "examiner_ids": examiner_profile_id,
        }).status_code, 302)
        self.assertEqual(client.post(f"/admin/examinations/{exam_id}/rubrics/new", data={
            "criterion_name": "Viva answers", "max_marks": 100, "weightage": 100,
        }).status_code, 302)
        now = datetime.now()

        def timeline(status, creation_start, creation_end, booking_start, booking_end):
            return client.post(f"/admin/examinations/{exam_id}/timeline", data={
                "status": status,
                "slot_creation_start": creation_start.strftime("%Y-%m-%dT%H:%M"),
                "slot_creation_end": creation_end.strftime("%Y-%m-%dT%H:%M"),
                "slot_booking_start": booking_start.strftime("%Y-%m-%dT%H:%M"),
                "slot_booking_end": booking_end.strftime("%Y-%m-%dT%H:%M"),
            })

        self.assertEqual(timeline("Slot Creation", now - timedelta(hours=1), now + timedelta(hours=1),
                                  now + timedelta(hours=2), now + timedelta(hours=3)).status_code, 302)
        act_as(self.examiner_id)
        slot_date = (now + timedelta(days=2)).date()
        self.assertEqual(client.post(f"/examiner/examinations/{exam_id}/slots/new", data={
            "date": slot_date.isoformat(), "start_time": "10:00", "end_time": "11:00", "max_capacity": 1,
        }).status_code, 302)
        with self.app.app_context():
            slot_id = ExaminationSlot.query.filter_by(examination_id=exam_id).one().id
            rubric_id = ExaminationRubric.query.filter_by(examination_id=exam_id).one().id
        act_as(admin_id)
        self.assertEqual(client.post(f"/admin/examinations/{exam_id}/rubrics/{rubric_id}/edit", data={
            "criterion_name": "Viva answers", "max_marks": 100,
            "weightage": 100, "description": "Updated rubric",
        }).status_code, 302)
        self.assertEqual(timeline("Draft", now - timedelta(hours=1), now + timedelta(hours=1),
                                  now + timedelta(hours=2), now + timedelta(hours=3)).status_code, 200)
        self.assertEqual(timeline("Booking Open", now - timedelta(hours=3), now - timedelta(hours=2),
                                  now - timedelta(hours=1), now + timedelta(hours=1)).status_code, 302)
        act_as(self.student_id)
        self.assertEqual(client.post(f"/student/slots/{slot_id}/book").status_code, 302)
        with self.app.app_context():
            booking = Booking.query.filter_by(slot_id=slot_id, student_id=self.student_id).one()
            self.assertEqual(booking.status, "Booked")
            booking_id = booking.id
        act_as(self.examiner_id)
        self.assertEqual(client.post(f"/examiner/bookings/{booking_id}/evaluate", data={
            f"score_{rubric_id}": "91", "remarks": "Clear answers",
        }).status_code, 302)
        act_as(self.student_id)
        self.assertNotIn(b"Clear answers", client.get("/student/history").data)
        act_as(admin_id)
        self.assertEqual(timeline("Completed", now - timedelta(hours=4), now - timedelta(hours=3),
                                  now - timedelta(hours=2), now - timedelta(hours=1)).status_code, 200)
        with self.app.app_context():
            slot = self.db.session.get(ExaminationSlot, slot_id)
            slot.date = (now - timedelta(days=1)).date()
            self.db.session.commit()
        self.assertEqual(timeline("Completed", now - timedelta(hours=4), now - timedelta(hours=3),
                                  now - timedelta(hours=2), now - timedelta(hours=1)).status_code, 302)
        self.assertEqual(timeline("Closed", now - timedelta(hours=4), now - timedelta(hours=3),
                                  now - timedelta(hours=2), now - timedelta(hours=1)).status_code, 200)
        with self.app.app_context():
            self.assertEqual(self.db.session.get(Examination, exam_id).status, "Completed")
        act_as(self.student_id)
        result = client.get(f"/student/bookings/{booking_id}")
        self.assertEqual(result.status_code, 200)
        self.assertIn(b"Clear answers", result.data)
        self.assertIn(b"91", result.data)

    def test_auth_rejects_missing_confirmation_and_invalid_session_id(self):
        from models import User

        self.assertNotEqual(self.app.secret_key, "emp-dev-secret-key")
        self.assertTrue(os.path.isfile(os.path.join(self.app.instance_path, "secret_key")))
        client = self.app.test_client()
        response = client.post("/register/student", data={
            "username": "unconfirmed", "email": "unconfirmed@example.com",
            "full_name": "Unconfirmed", "password": "example", "confirm_password": "",
        })
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(username="unconfirmed").first())
        for role in ("student", "examiner"):
            response = client.post(f"/register/{role}", data={
                "username": f"new{role}", "email": f"new{role}@example.com",
                "full_name": f"New {role}", "password": "example",
                "confirm_password": "example", "roll_number": "R123",
            })
            self.assertEqual(response.status_code, 302)
            with self.app.app_context():
                user = User.query.filter_by(username=f"new{role}").one()
                self.assertEqual(user.role, role)
                if role == "examiner":
                    self.assertEqual(user.examiner_profile.status, "pending")
                    self.assertIsNone(user.roll_number)
                else:
                    self.assertEqual(user.roll_number, "R123")
        with client.session_transaction() as session:
            session["_user_id"] = "invalid"
            session["_fresh"] = True
        self.assertEqual(client.get("/student/dashboard").status_code, 302)

    def test_course_edit_keeps_existing_routes(self):
        from models import Course, User

        with self.app.app_context():
            course = Course(code="EDIT", name="Before")
            self.db.session.add(course)
            self.db.session.commit()
            course_id = course.id
            admin_id = User.query.filter_by(role="admin").one().id
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(admin_id)
            session["_fresh"] = True
        self.assertEqual(client.get("/admin/courses/new").status_code, 200)
        self.assertEqual(client.post(f"/admin/courses/{course_id}/edit", data={
            "code": "EDIT", "name": "After", "description": "", "status": "Inactive",
        }).status_code, 302)
        with self.app.app_context():
            course = self.db.session.get(Course, course_id)
            self.assertEqual((course.name, course.status), ("After", "Inactive"))


if __name__ == "__main__":
    unittest.main()
