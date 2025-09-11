import datetime as dt
from django.contrib.auth import get_user_model
from django.test import TestCase
from .models import School, AcademicYear, Term


class AcademicCoreTests(TestCase):
	def setUp(self):
		User = get_user_model()
		self.user = User.objects.create_user(username="tester", password="pass1234")
		self.school = School.objects.create(name="Test High School", created_by=self.user)

	def test_academic_year_validation_and_activation(self):
		ay1 = AcademicYear.objects.create(
			school=self.school,
			name="2025",
			start_date=dt.date(2025, 1, 15),
			end_date=dt.date(2025, 12, 1),
			is_active=True,
			created_by=self.user,
		)
		# Second year active should deactivate first
		ay2 = AcademicYear.objects.create(
			school=self.school,
			name="2026",
			start_date=dt.date(2026, 1, 10),
			end_date=dt.date(2026, 12, 1),
			is_active=True,
			created_by=self.user,
		)
		ay1.refresh_from_db(); ay2.refresh_from_db()
		self.assertFalse(ay1.is_active)
		self.assertTrue(ay2.is_active)

	def test_term_activation_sets_year_active_and_deactivates_others(self):
		ay = AcademicYear.objects.create(
			school=self.school,
			name="2027",
			start_date=dt.date(2027, 1, 10),
			end_date=dt.date(2027, 12, 1),
			is_active=False,
			created_by=self.user,
		)
		t1 = Term.objects.create(
			school=self.school,
			academic_year=ay,
			name="Term 1",
			start_date=dt.date(2027, 2, 1),
			end_date=dt.date(2027, 4, 30),
			is_active=True,
			created_by=self.user,
		)
		ay.refresh_from_db(); self.assertTrue(ay.is_active)
		t2 = Term.objects.create(
			school=self.school,
			academic_year=ay,
			name="Term 2",
			start_date=dt.date(2027, 5, 10),
			end_date=dt.date(2027, 8, 10),
			is_active=True,
			created_by=self.user,
		)
		t1.refresh_from_db(); t2.refresh_from_db()
		self.assertFalse(t1.is_active)
		self.assertTrue(t2.is_active)
