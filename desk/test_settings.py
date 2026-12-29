"""Exercise the footer links, account changes and personal workspace preferences."""

from datetime import date

from django.contrib.auth import SESSION_KEY
from django.test import Client, TestCase
from django.urls import reverse

from .calendar_data import month_data
from .models import User, business_days


class AccountSettingsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.boss = User.objects.create_superuser("admin", email="admin@example.test")
        cls.member = User.objects.create_user(
            "member",
            first_name="Asha",
            manager=cls.boss,
            email="asha@example.test",
            password="test-pass-Tues!982",
        )
        cls.preferences = {
            "theme": "dark",
            "compact": "on",
            "start_page": "tasks",
            "week_start": "6",
        }

    def setUp(self):
        self.client.force_login(self.member)

    def test_account_pages_need_a_session(self):
        self.client.logout()
        for view in ["settings", "profile", "password_change"]:
            path = reverse(view)
            self.assertRedirects(
                self.client.get(path),
                "/login/?next=" + path,
                fetch_redirect_response=False,
            )

    def test_footer_links_and_signout_location(self):
        for user in [self.member, self.boss]:
            self.client.force_login(user)
            html = self.client.get("/tasks/").content.decode()
            self.assertNotIn('action="/logout/"', html)
            sidebar = html.split("</nav>", 1)[1].split("</aside>", 1)[0]
            self.assertIn('href="/profile/"', sidebar)
            self.assertIn('href="/settings/"', sidebar)
            self.assertContains(
                self.client.get("/settings/"), 'action="/logout/"', count=1
            )

    def test_settings_are_personal_and_cannot_change_permissions(self):
        res = self.client.post(
            "/settings/",
            self.preferences
            | {"is_superuser": "on", "username": "admin", "annual_days": 99},
        )
        self.assertRedirects(res, "/settings/")
        self.member.refresh_from_db()
        self.boss.refresh_from_db()
        self.assertEqual(
            (
                self.member.theme,
                self.member.compact,
                self.member.start_page,
                self.member.week_start,
            ),
            ("dark", True, "tasks", 6),
        )
        self.assertEqual(
            (
                self.boss.theme,
                self.boss.compact,
                self.boss.start_page,
                self.boss.week_start,
            ),
            ("light", False, "home", 0),
        )
        self.assertEqual(
            (self.member.username, self.member.annual_days, self.member.is_superuser),
            ("member", 18, False),
        )

    def test_reject_invalid_preference_values(self):
        for field, bad in [
            ("theme", "something"),
            ("start_page", "admin:index"),
            ("week_start", "2"),
        ]:
            res = self.client.post("/settings/", self.preferences | {field: bad})
            self.assertIn(field, res.context["form"].errors)
        self.member.refresh_from_db()
        self.assertFalse(self.member.compact)
        self.assertEqual(self.member.theme, "light")

    def test_login_defaults_and_explicit_destination(self):
        self.client.post("/settings/", self.preferences)
        for target, expected in [
            ("/", "/tasks/"),
            ("", "/tasks/"),
            ("/leave/", "/leave/"),
        ]:
            self.client.logout()
            res = self.client.post(
                "/login/",
                {
                    "username": "member",
                    "password": "test-pass-Tues!982",
                    "next": target,
                },
            )
            self.assertRedirects(res, expected, fetch_redirect_response=False)

    def test_calendar_week_start_does_not_redefine_business_days(self):
        first = date(2026, 3, 1)
        self.client.post("/settings/", self.preferences)
        self.member.refresh_from_db()
        for user, start in [(self.member, 6), (self.boss, 0)]:
            grid = month_data(user, first, "2026-03")
            self.assertEqual(grid["weeks"][0][0]["day"].weekday(), start)
            self.assertEqual(grid["weekdays"][0], "Su" if start else "Mo")
        self.assertEqual(business_days(first, date(2026, 3, 7)), 5)

    def test_profile_saves_only_name_and_email(self):
        result = self.client.post(
            "/profile/",
            {
                "first_name": "Ash",
                "last_name": "Rao",
                "email": "My@Example.test",
                "department": "IT",
                "is_manager": "on",
                "manager": "",
                "is_staff": "on",
            },
        )
        self.assertRedirects(result, "/settings/")
        self.member.refresh_from_db()
        self.assertEqual(self.member.email, "my@example.test")
        self.assertEqual(self.member.name, "Ash Rao")
        self.assertEqual(self.member.department, "")
        self.assertFalse(self.member.can_manage or self.member.is_staff)
        self.assertEqual(self.member.manager, self.boss)

    def test_duplicate_profile_email_keeps_previous_values(self):
        res = self.client.post(
            "/profile/", {"email": "ADMIN@example.test", "first_name": "Changed"}
        )
        self.assertIn("email", res.context["form"].errors)
        self.member.refresh_from_db()
        self.assertEqual(self.member.first_name, "Asha")

    def test_password_change_keeps_current_session(self):
        result = self.client.post(
            "/profile/password/",
            {
                "old_password": "test-pass-Tues!982",
                "new_password1": "New-demo-25-Apr!",
                "new_password2": "New-demo-25-Apr!",
            },
        )
        self.assertRedirects(result, "/settings/")
        self.member.refresh_from_db()
        self.assertTrue(self.member.check_password("New-demo-25-Apr!"))
        self.assertEqual(self.client.session[SESSION_KEY], str(self.member.pk))

    def test_sign_out_is_a_csrf_protected_post(self):
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.member)
        self.assertEqual(c.get("/logout/").status_code, 405)
        for url in ["/logout/", "/settings/", "/profile/"]:
            self.assertEqual(c.post(url).status_code, 403)
        c.get("/settings/")
        res = c.post("/logout/", {"csrfmiddlewaretoken": c.cookies["csrftoken"].value})
        self.assertRedirects(res, "/login/")
        self.assertNotIn(SESSION_KEY, c.session)
