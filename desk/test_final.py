"""Tests for the final-year project extension."""

import csv
import io
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from upgrade import copy_previous

from . import services
from .models import Attendance, Holiday, Registration, Task, User


class BaseCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            "administrator", password="Sample!1#review"
        )
        cls.manager = User.objects.create_user(
            "lead", is_manager=True, manager=cls.admin
        )
        cls.employee = User.objects.create_user(
            "junior", first_name="Test", manager=cls.manager
        )
        cls.outsider = User.objects.create_user("different")
        cls.monday = date(2026, 3, 2)
        cls.morning = timezone.make_aware(datetime(2026, 3, 2, 9))
        cls.task = Task.objects.create(
            title="Deliver report",
            assignee=cls.employee,
            creator=cls.manager,
            due=cls.monday,
            status="doing",
        )

    def setUp(self):
        timer = patch("django.utils.timezone.now", return_value=self.morning)
        self.clock = timer.start()
        self.addCleanup(timer.stop)
        self.client.force_login(self.employee)

    def request_leave(self):
        return services.submit_leave(
            self.employee,
            kind="annual",
            start=self.monday,
            end=self.monday,
            reason="Private reason",
        )


class RevisionTests(BaseCase):
    def test_old_comment_cannot_reopen_completed_task(self):
        path = f"/tasks/{self.task.pk}/"
        self.client.force_login(self.manager)
        initial = self.client.get(path).context["form"].initial
        services.update_task(
            self.employee, self.task.pk, "done", "Ready", expected_revision=1
        )
        result = self.client.post(path, initial | {"comment": "Review notes"})
        self.task.refresh_from_db()
        self.assertContains(result, "Someone updated this task")
        self.assertEqual(self.task.status, "done")
        self.assertEqual(self.task.revision, 2)
        self.assertEqual(self.task.events.count(), 1)
        self.assertEqual(result.context["form"].initial["comment"], "Review notes")
        self.assertEqual(result.context["form"].initial["status"], "done")
        self.client.post(path, result.context["form"].initial)
        self.assertEqual(self.task.events.count(), 2)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "done")

    def test_missing_revision_cannot_overwrite(self):
        self.client.post(f"/tasks/{self.task.pk}/", {"status": "done"})
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "doing")

    def test_old_edit_cannot_overwrite_a_manager_change(self):
        self.client.force_login(self.manager)
        data = {
            "title": "Latest",
            "assignee": self.employee.pk,
            "priority": "low",
            "due": self.monday,
            "expected_revision": 1,
        }
        path = f"/tasks/{self.task.pk}/edit/"
        self.assertEqual(self.client.post(path, data).status_code, 302)
        self.assertContains(
            self.client.post(path, data | {"title": "Earlier"}), "This task changed"
        )
        self.task.refresh_from_db()
        self.assertEqual((self.task.title, self.task.revision), ("Latest", 2))

    def test_stale_status_rejected_inside_transaction(self):
        services.update_task(
            self.manager, self.task.pk, "doing", "Added notes", expected_revision=1
        )
        with self.assertRaises(services.StaleTask):
            services.update_task(
                self.employee, self.task.pk, "done", "New", expected_revision=1
            )


class RegistrationTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.client.logout()
        self.data = {
            "username": "new_person",
            "email": "example@example.org",
            "first_name": "New",
            "last_name": "Employee",
            "department": "Support",
            "title": "Agent",
            "password1": "Example-Acc!309",
            "password2": "Example-Acc!309",
        }

    def signup(self):
        self.assertEqual(
            self.client.post(
                "/register/",
                self.data | {"is_manager": "1", "is_superuser": "1", "is_staff": "1"},
            ).status_code,
            302,
        )
        return Registration.objects.get()

    def test_admin_approval_assigns_manager_and_enables_only_employee(self):
        entry = self.signup()
        self.assertFalse(entry.user.is_active)
        self.assertFalse(
            self.client.login(
                username=self.data["username"], password=self.data["password1"]
            )
        )
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/registrations/"), "New Employee")
        resp = self.client.post(
            f"/registrations/{entry.pk}/",
            {"manager": self.manager.pk, "action": "approve"},
        )
        self.assertRedirects(resp, "/registrations/")
        entry.refresh_from_db()
        self.assertEqual(entry.reviewer, self.admin)
        self.assertEqual(entry.user.manager, self.manager)
        self.assertFalse(entry.user.can_manage or entry.user.is_staff)
        self.client.logout()
        self.assertTrue(
            self.client.login(
                username=self.data["username"], password=self.data["password1"]
            )
        )

    def test_only_administrator_can_decide(self):
        entry = self.signup()
        for actor in (self.employee, self.manager):
            self.client.force_login(actor)
            self.assertEqual(self.client.get("/registrations/").status_code, 403)
            self.assertEqual(
                self.client.post(
                    f"/registrations/{entry.pk}/", {"action": "approve"}
                ).status_code,
                403,
            )
            with self.assertRaises(PermissionDenied):
                services.review_registration(
                    actor, entry.pk, "approve", self.manager, ""
                )

    def test_rejection_requires_note_and_prevents_late_approval(self):
        entry = self.signup()
        with self.assertRaises(ValidationError):
            services.review_registration(self.admin, entry.pk, "reject", None, " ")
        services.review_registration(
            self.admin, entry.pk, "reject", None, "Duplicate request"
        )
        with self.assertRaises(ValidationError):
            services.review_registration(
                self.admin, entry.pk, "approve", self.manager, ""
            )
        entry.refresh_from_db()
        self.assertFalse(entry.user.is_active)
        self.assertEqual(entry.status, "rejected")

    def test_inactive_manager_and_missing_manager_block_approval(self):
        entry = self.signup()
        self.manager.is_active = False
        self.manager.save()
        for manager in (self.manager, None, self.employee):
            with self.assertRaises(ValidationError):
                services.review_registration(
                    self.admin, entry.pk, "approve", manager, ""
                )

    def test_signup_rejects_duplicate_email(self):
        self.signup()
        result = self.client.post(
            "/register/",
            self.data | {"username": "another", "email": "EXAMPLE@example.org"},
        )
        self.assertContains(result, "already registered")
        self.assertEqual(Registration.objects.count(), 1)

    def test_admin_form_cannot_bypass_review(self):
        account = self.signup().user
        account.is_active = True
        with self.assertRaises(ValidationError):
            account.full_clean()


class AttendanceTests(BaseCase):
    def test_server_clock_used_for_own_shift(self):
        self.client.post(
            "/attendance/clock/",
            {"action": "in", "employee": self.outsider.pk, "day": "2025-10-10"},
        )
        record = Attendance.objects.get()
        self.assertEqual(
            (record.employee, record.day, record.check_in),
            (self.employee, self.monday, self.morning),
        )
        self.clock.return_value = self.morning + timedelta(hours=8, minutes=10)
        self.client.post("/attendance/clock/", {"action": "out"})
        record.refresh_from_db()
        self.assertEqual(record.duration, "8h 10m")

    def test_no_second_shift_or_unmatched_check_out(self):
        with self.assertRaises(ValidationError):
            services.record_attendance(self.employee, "out")
        services.record_attendance(self.employee, "in")
        with self.assertRaises(ValidationError):
            services.record_attendance(self.employee, "in")
        services.record_attendance(self.employee, "out")
        with self.assertRaises(ValidationError):
            services.record_attendance(self.employee, "in")

    def test_attendance_mutation_requires_post(self):
        self.assertEqual(self.client.get("/attendance/clock/").status_code, 405)

    def test_open_shift_across_midnight(self):
        services.record_attendance(self.employee, "in")
        self.clock.return_value = self.morning + timedelta(hours=16)
        with self.assertRaises(ValidationError):
            services.record_attendance(self.employee, "in")
        record = services.record_attendance(self.employee, "out")
        self.assertEqual((record.day, record.duration), (self.monday, "16h 00m"))
        self.assertEqual(
            services.record_attendance(self.employee, "in").day,
            self.monday + timedelta(days=1),
        )

    def test_database_rejects_duplicate_attendance(self):
        services.record_attendance(self.employee, "in")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attendance.objects.create(
                employee=self.employee, day=self.monday, check_in=self.morning
            )

    def test_approved_leave_blocks_clock_in(self):
        item = self.request_leave()
        services.decide_leave(self.manager, item.pk, "approve", "")
        with self.assertRaises(ValidationError):
            services.record_attendance(self.employee, "in")

    def test_recorded_check_in_blocks_approval(self):
        item = self.request_leave()
        services.record_attendance(self.employee, "in")
        with self.assertRaises(ValidationError):
            services.decide_leave(self.manager, item.pk, "approve", "")
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")


class ReportTests(BaseCase):
    def test_deadline_alert_before_and_after_approval(self):
        leave = self.request_leave()
        self.client.force_login(self.manager)
        self.assertContains(
            self.client.get(f"/approvals/{leave.pk}/"), "Deliver report"
        )
        services.decide_leave(self.manager, leave.pk, "approve", "")
        response = self.client.get("/analytics/?scope=team")
        self.assertEqual(response.context["totals"]["conflicts"], 1)
        self.assertEqual(response.context["totals"]["leave"], 1)
        self.assertNotContains(response, "Private reason")
        services.update_task(
            self.employee, self.task.pk, "done", "", expected_revision=1
        )
        stats = self.client.get("/analytics/?scope=team").context
        self.assertEqual(stats["coverage"], [])
        self.assertEqual(stats["percent"], 100)

    def test_csv_scope_manager_employee_and_administrator(self):
        for user in (self.employee, self.outsider):
            services.record_attendance(user, "in")
        for view in ("attendance", "analytics"):
            for actor in (self.employee, self.manager, self.admin):
                self.client.force_login(actor)
                resp = self.client.get(f"/{view}/?scope=team&export=csv")
                rows = list(csv.reader(io.StringIO(resp.content.decode("utf-8-sig"))))
                self.assertIn("junior", str(rows))
                self.assertEqual("different" in str(rows), actor == self.admin)
                self.assertNotIn("Private reason", str(rows))
                self.assertTrue(resp["Content-Disposition"].endswith('.csv"'))

    def test_csv_escapes_formula_prefix(self):
        self.employee.first_name = "=1+1"
        self.employee.save()
        output = self.client.get("/analytics/?export=csv")
        self.assertContains(output, "'=1+1")

    def test_analytics_handles_first_and_last_day_and_closed_shifts(self):
        services.record_attendance(self.employee, "in")
        self.assertEqual(self.client.get("/analytics/").context["work_time"], "0h 00m")
        self.clock.return_value = self.morning + timedelta(hours=3)
        services.record_attendance(self.employee, "out")
        self.assertEqual(self.client.get("/analytics/").context["work_time"], "3h 00m")
        resp = self.client.get("/analytics/?month=2026-04")
        self.assertEqual(resp.context["work_time"], "0h 00m")
        self.assertEqual(resp.context["percent"], 0)
        self.assertEqual(self.client.get("/analytics/?month=wrong").status_code, 200)

    def test_month_boundary_and_holiday_excluded(self):
        start = date(2026, 3, 31)
        end = date(2026, 4, 2)
        Holiday.objects.create(name="Office closed", date=date(2026, 4, 1))
        item = services.submit_leave(
            self.employee, kind="annual", start=start, end=end, reason="Travel"
        )
        services.decide_leave(self.manager, item.pk, "approve", "")
        self.assertEqual(item.days, 2)
        for month in ("2026-03", "2026-04"):
            self.assertEqual(
                self.client.get(f"/analytics/?month={month}").context["totals"][
                    "leave"
                ],
                1,
            )


class UpgradeTests(SimpleTestCase):
    def test_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            destination = Path(tmp) / "db.sqlite3"
            destination.write_bytes(b"Existing database")
            with self.assertRaises(ValueError):
                copy_previous(destination, destination)
            self.assertEqual(destination.read_bytes(), b"Existing database")

    def test_unrelated_database_refused(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "other.db"
            with closing(sqlite3.connect(source)) as db:
                db.execute("CREATE TABLE unrelated (id integer)")
            destination = Path(tmp) / "db.sqlite3"
            with self.assertRaises(ValueError):
                copy_previous(source, destination)
            self.assertFalse(destination.exists())
