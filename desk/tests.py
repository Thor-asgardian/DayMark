"""Regression tests for resource visibility, workflow changes and working days."""

from datetime import date
from io import StringIO
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.http import Http404
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from . import services
from .models import Holiday, Leave, Task, User, business_days


class WorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", password="Demo-Test#1")
        cls.manager = User.objects.create_user(
            "manager", is_manager=True, manager=cls.admin
        )
        cls.employee = User.objects.create_user(
            "employee", first_name="Taylor", manager=cls.manager
        )
        cls.colleague = User.objects.create_user("sibling", manager=cls.manager)
        cls.other = User.objects.create_user("elsewhere", is_manager=True)
        cls.outsider = User.objects.create_user("stranger", manager=cls.other)
        cls.task = Task.objects.create(
            title="Review project",
            assignee=cls.employee,
            creator=cls.manager,
            due=date(2026, 3, 6),
        )

    def setUp(self):
        # Monday 2 March, so test cases do not depend on the real calendar.
        clock = patch("django.utils.timezone.localdate", return_value=date(2026, 3, 2))
        clock.start()
        self.addCleanup(clock.stop)
        self.data = {
            "start": date(2026, 3, 6),
            "end": date(2026, 3, 9),
            "kind": "annual",
            "reason": "Private: family appointment",
        }
        self.client.force_login(self.employee)

    def submit(self, user=None, **changes):
        return services.submit_leave(user or self.employee, **(self.data | changes))

    def balance(self, year=2026):
        return services.balances(self.employee, year)[0]

    def test_login_required(self):
        self.client.logout()
        for url in ("/", "/tasks/", "/calendar/", "/leave/", "/people/", "/approvals/"):
            self.assertRedirects(
                self.client.get(url),
                "/login/?next=" + url,
                fetch_redirect_response=False,
            )

    def test_pages_load_for_each_role(self):
        for person in (self.employee, self.manager, self.admin):
            self.client.force_login(person)
            pages = [
                "home",
                "tasks",
                "profile",
                "people",
                "password_change",
                "calendar",
                "leaves",
                "request_leave",
            ]
            if person.can_manage:
                pages.extend(["approvals", "new_task"])
            for name in pages:
                with self.subTest(user=person.username, name=name):
                    self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_admin_can_open_user_forms_and_view_history(self):
        self.client.force_login(self.admin)
        for url in (
            "/admin/desk/user/add/",
            f"/admin/desk/user/{self.employee.pk}/change/",
            "/admin/desk/leave/",
            "/admin/desk/task/",
        ):
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_workdays_are_inclusive_and_skip_weekends_and_holidays(self):
        self.assertEqual(business_days(self.data["start"], self.data["end"]), 2)
        Holiday.objects.create(date=self.data["end"], name="Office closure")
        self.assertEqual(self.submit().days, 1)

    def test_invalid_dates_and_zero_workdays(self):
        for start, end in [
            (date(2026, 2, 27), date(2026, 3, 2)),
            (date(2026, 3, 5), date(2026, 3, 4)),
            (date(2026, 3, 7), date(2026, 3, 8)),
            (date(2026, 12, 31), date(2027, 1, 5)),
            (date(2028, 3, 1), date(2028, 3, 3)),
        ]:
            with self.subTest(start=start, end=end), self.assertRaises(ValidationError):
                self.submit(start=start, end=end)
        self.assertFalse(Leave.objects.exists())

    def test_rejects_whitespace_reason(self):
        response = self.client.post("/leave/new/", self.data | {"reason": "  "})
        self.assertContains(response, "This field is required")
        self.assertFalse(Leave.objects.exists())

    def test_no_duplicate_dates_across_leave_types(self):
        item = self.submit()
        with self.assertRaises(ValidationError):
            self.submit(kind="sick")
        services.decide_leave(self.manager, item.pk, "approve", "")
        with self.assertRaises(ValidationError):
            self.submit(start=item.end, end=item.end)

    def test_quota_includes_pending_and_resets_next_year(self):
        self.employee.annual_days = 2
        self.employee.save()
        self.submit()
        self.assertEqual(self.balance()["left"], 0)
        with self.assertRaises(ValidationError):
            self.submit(start=date(2026, 3, 10), end=date(2026, 3, 10))
        self.submit(start=date(2027, 2, 1), end=date(2027, 2, 1))
        self.assertEqual(self.balance(2027)["left"], 1)

    def test_reducing_allowance_below_reserved_amount_fails(self):
        self.submit()
        self.employee.annual_days = 1
        with self.assertRaises(ValidationError):
            self.employee.full_clean()

    def test_full_leave_lifecycle_and_no_double_charge(self):
        result = self.client.post("/leave/new/", self.data)
        item = Leave.objects.get()
        self.assertRedirects(result, f"/leave/{item.pk}/")
        self.assertEqual(self.balance()["pending"], 2)
        self.assertEqual(self.balance()["left"], 16)
        self.client.force_login(self.manager)
        response = self.client.post(
            f"/approvals/{item.pk}/", {"action": "approve", "note": "OK"}
        )
        self.assertRedirects(response, "/approvals/")
        item.refresh_from_db()
        self.assertEqual(item.reviewer, self.manager)
        self.assertIsNotNone(item.reviewed_at)
        self.assertEqual(self.balance()["approved"], 2)
        self.assertEqual(self.balance()["pending"], 0)
        self.assertEqual(self.balance()["left"], 16)
        self.client.force_login(self.employee)
        self.client.post(f"/leave/{item.pk}/cancel/")
        self.assertEqual(self.balance()["left"], 18)
        item.refresh_from_db()
        self.assertEqual(item.status, "cancelled")
        self.assertIsNotNone(item.cancelled_at)

    def test_reject_requires_note_releases_days_and_allows_resubmission(self):
        item = self.submit()
        with self.assertRaises(ValidationError):
            services.decide_leave(self.manager, item.pk, "reject", " ")
        services.decide_leave(
            self.manager, item.pk, "reject", "Please avoid release day."
        )
        self.assertEqual(self.balance()["left"], 18)
        self.submit()

    def test_decisions_are_final_and_pending_can_be_cancelled(self):
        item = self.submit()
        services.cancel_leave(self.employee, item.pk)
        with self.assertRaises(ValidationError):
            services.decide_leave(self.manager, item.pk, "approve", "")
        new = self.submit()
        services.decide_leave(self.manager, new.pk, "approve", "")
        with self.assertRaises(ValidationError):
            services.decide_leave(self.admin, new.pk, "reject", "Late reply")

    def test_approved_leave_cannot_be_cancelled_on_the_start_date(self):
        item = self.submit(start=date(2026, 3, 2))
        services.decide_leave(self.manager, item.pk, "approve", "")
        with self.assertRaises(ValidationError):
            services.cancel_leave(self.employee, item.pk)

    def test_employee_cannot_review_or_cancel_someone_elses_leave(self):
        item = self.submit(self.colleague)
        self.assertEqual(self.client.get("/approvals/").status_code, 403)
        self.assertEqual(self.client.post(f"/leave/{item.pk}/cancel/").status_code, 404)
        self.assertEqual(self.client.get(f"/leave/{item.pk}/").status_code, 404)
        with self.assertRaises(PermissionDenied):
            services.decide_leave(self.employee, item.pk, "approve", "")

    def test_managers_cannot_approve_other_teams_or_themselves(self):
        item = self.submit(self.manager)
        for actor in (self.manager, self.other):
            with self.assertRaises(Http404):
                services.decide_leave(actor, item.pk, "approve", "")
        services.decide_leave(self.admin, item.pk, "approve", "")
        self.assertEqual(Leave.objects.get().reviewer, self.admin)

    def test_sole_superuser_cannot_queue_unreviewable_request(self):
        with self.assertRaises(ValidationError):
            self.submit(self.admin)

    def test_calendar_keeps_other_employees_reasons_and_types_private(self):
        item = self.submit()
        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get("/calendar/?month=2026-03"), "Taylor")
        services.decide_leave(self.manager, item.pk, "approve", "Private review")
        response = self.client.get("/calendar/?month=2026-03")
        self.assertContains(response, "Taylor")
        for text in ("Annual leave", item.reason, "Private review"):
            self.assertNotContains(response, text)
        self.assertEqual(self.client.get("/calendar/?month=bad-input").status_code, 200)

    def test_unsafe_operations_require_post_and_csrf(self):
        item = self.submit()
        url = f"/leave/{item.pk}/cancel/"
        self.assertEqual(self.client.get(url).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.employee)
        self.assertEqual(csrf_client.post(url).status_code, 403)
        self.assertEqual(Leave.objects.get().status, "pending")

    def test_cycles_in_reporting_chain_are_rejected(self):
        self.admin.manager = self.manager
        with self.assertRaises(ValidationError):
            self.admin.full_clean()

    def test_manager_assigns_employee_updates_history(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            "/tasks/new/",
            {
                "title": "Review budget",
                "priority": "high",
                "assignee": self.employee.pk,
                "due": "2026-03-09",
            },
        )
        item = Task.objects.get(title="Review budget")
        self.assertRedirects(response, f"/tasks/{item.pk}/")
        self.client.force_login(self.employee)
        self.client.post(
            f"/tasks/{item.pk}/",
            {"status": "doing", "comment": "Started", "expected_revision": 1},
        )
        self.client.post(
            f"/tasks/{item.pk}/",
            {"status": "done", "comment": "Finished", "expected_revision": 2},
        )
        item.refresh_from_db()
        self.assertEqual(item.status, "done")
        self.assertEqual(item.events.count(), 3)
        self.assertContains(self.client.get("/tasks/?q=budget"), "Review budget")

    def test_unrelated_task_changes_and_editing_by_employee_are_denied(self):
        self.assertEqual(self.client.get("/tasks/new/").status_code, 403)
        self.assertEqual(
            self.client.get(f"/tasks/{self.task.pk}/edit/").status_code, 403
        )
        for actor in (self.other, self.colleague):
            self.client.force_login(actor)
            self.assertEqual(
                self.client.post(
                    f"/tasks/{self.task.pk}/", {"status": "done"}
                ).status_code,
                404,
            )
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "todo")

    def test_manager_cannot_forge_assignee_from_outside_team(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            "/tasks/new/",
            {
                "title": "Hidden",
                "priority": "high",
                "assignee": self.outsider.pk,
                "due": "2026-03-10",
            },
        )
        self.assertContains(response, "Select a valid choice")
        self.assertFalse(Task.objects.filter(title="Hidden").exists())

    def test_task_comments_are_escaped(self):
        services.update_task(
            self.employee,
            self.task.pk,
            "todo",
            "<script>example</script>",
            expected_revision=1,
        )
        response = self.client.get(f"/tasks/{self.task.pk}/")
        self.assertContains(response, "&lt;script&gt;example&lt;/script&gt;")

    def test_inactive_user_cannot_sign_in(self):
        self.admin.is_active = False
        self.admin.save()
        self.assertFalse(self.client.login(username="admin", password="Demo-Test#1"))


class SeedTests(TestCase):
    @override_settings(DEBUG=True)
    def test_demo_is_repeatable_without_overwriting_work(self):
        call_command("seed_demo", stdout=StringIO())
        employee = User.objects.get(username="employee")
        employee.first_name = "Changed"
        employee.save()
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(User.objects.get(username="employee").first_name, "Changed")
        self.assertTrue(self.client.login(username="manager", password="Daymark!2026"))
        self.assertEqual(self.client.get("/").status_code, 200)
