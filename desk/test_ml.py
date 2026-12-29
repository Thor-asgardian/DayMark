from datetime import date, timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from learning import model, train

from . import predictions, services
from .models import Holiday, Task, TaskPlan, User, business_days


class PredictionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = User.objects.create_user("boss", is_manager=True)
        cls.employee = User.objects.create_user("member", manager=cls.manager)
        cls.other = User.objects.create_user("outsider")

    def setUp(self):
        self.day = date(2026, 3, 2)
        clock = patch("django.utils.timezone.localdate", return_value=self.day)
        self.today = clock.start()
        self.addCleanup(clock.stop)
        self.client.force_login(self.manager)
        self.data = {
            "title": "Demo",
            "assignee": self.employee.pk,
            "due": "2026-03-06",
            "priority": "medium",
            "hours": 16,
        }

    def assigned(self, **changes):
        res = self.client.post("/tasks/new/", self.data | changes)
        self.assertEqual(res.status_code, 302)
        return Task.objects.get(title="Demo")

    def test_access_and_scenario_validation(self):
        self.client.logout()
        self.assertEqual(self.client.get("/predictions/").status_code, 302)
        self.client.force_login(self.employee)
        res = self.client.get("/predictions/")
        self.assertContains(res, "Synthetic data")
        self.assertEqual(len(res.context["curve"]), 15)
        self.assertEqual(len(res.context["scores"]), 2)
        invalid = self.client.get(
            "/predictions/",
            {"hours": 61, "workdays": 1, "priority": "low", "open_tasks": -1},
        )
        self.assertFalse(invalid.context["scores"])
        self.assertFalse(invalid.context["form"].is_valid())
        self.assertFalse(TaskPlan.objects.exists())

    def test_assignment_only_counts_other_open_work(self):
        Holiday.objects.create(date=date(2026, 3, 4), name="Holiday")
        for status, person in [
            ("done", self.employee),
            ("doing", self.employee),
            ("todo", self.other),
        ]:
            Task.objects.create(
                creator=self.manager,
                assignee=person,
                due=self.day,
                status=status,
                title="Existing",
            )
        task = self.assigned()
        self.assertEqual((task.plan.workdays, task.plan.open_tasks), (4, 1))
        self.assertEqual(
            task.plan.forest, model.score(model.load(), [4, 16, 1, 1])["percent"]
        )
        self.assertEqual(
            task.plan.logistic,
            model.score(model.load(), [4, 16, 1, 1], "logistic")["percent"],
        )
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(f"/tasks/{task.pk}/").status_code, 404)

    def test_replanning_keeps_original_target_and_inputs(self):
        t = self.assigned()
        original = t.plan
        res = self.client.post(
            f"/tasks/{t.pk}/edit/",
            self.data
            | {
                "due": "2026-03-23",
                "hours": 28,
                "priority": "high",
                "expected_revision": 1,
            },
        )
        self.assertEqual(res.status_code, 302)
        t.refresh_from_db()
        self.assertEqual(t.due, date(2026, 3, 23))
        self.assertEqual(t.plan.due, original.due)
        self.assertTrue(t.plan.replanned)
        self.assertEqual(t.plan.hours, 16)
        self.assertEqual(t.plan.priority, "medium")
        self.assertEqual(t.plan.model_id, original.model_id)
        self.assertContains(self.client.get(f"/tasks/{t.pk}/"), "plan changed")

    def test_first_completion_survives_reopen(self):
        t = self.assigned()
        for i, state in enumerate(["done", "doing", "done"], 1):
            self.today.return_value = self.day + timedelta(days=i * 2)
            services.update_task(self.employee, t.pk, state, "", expected_revision=i)
        t.refresh_from_db()
        self.assertEqual(t.plan.first_done, self.day + timedelta(days=2))
        self.assertEqual(t.plan.label(self.day + timedelta(days=7)), 0)

    def test_unfinished_and_late_tasks_have_positive_label_only_after_deadline(self):
        p = self.assigned().plan
        self.assertIsNone(p.label(p.due))
        self.assertEqual(p.label(p.due + timedelta(days=1)), 1)
        p.first_done = p.due + timedelta(days=1)
        self.assertEqual(p.label(p.due + timedelta(days=2)), 1)
        p.first_done = p.due
        self.assertEqual(p.label(p.due + timedelta(days=2)), 0)

    def test_training_export_whitelists_fields_and_excludes_immature(self):
        t = self.assigned()
        self.assertEqual(list(predictions.matured_rows()), [])
        self.today.return_value = t.due + timedelta(days=1)
        (row,) = list(predictions.matured_rows())
        self.assertEqual(set(row), set(train.COLUMNS))
        self.assertEqual(row["missed"], 1)

    def test_range_and_no_estimate_do_not_fabricate_predictions(self):
        t = self.assigned(due="2027-01-04")
        self.assertIsNone(t.plan.forest)
        self.assertIsNone(t.plan.logistic)
        self.today.return_value = date(2027, 2, 1)
        self.assertEqual(list(predictions.matured_rows()), [])
        self.assertEqual(business_days(date(2026, 1, 1), date(2026, 12, 31)), 261)

    def test_estimate_is_optional(self):
        self.assigned(hours="")
        self.assertFalse(TaskPlan.objects.exists())

    @override_settings(DAYMARK_MODEL="local")
    @patch("learning.model.load", side_effect=FileNotFoundError)
    def test_unavailable_model_preserves_assignment(self, mocked):
        with self.assertLogs("desk.predictions", level="WARNING"):
            t = self.assigned()
            self.assertIsNone(t.plan.logistic)
            self.assertContains(self.client.get("/predictions/"), "Model unavailable")


class ExperimentTests(SimpleTestCase):
    def test_chronological_split(self):
        rows = list(train.simulated_tasks())
        fit, test, cutoff = train.partition(rows)
        self.assertEqual(len(rows), 3000)
        self.assertTrue(
            max(r["due"] for r in fit) < cutoff <= min(r["assigned"] for r in test)
        )
        self.assertTrue(len(fit) + len(test) < len(rows))
        for row in rows:
            self.assertTrue(model.supported(train.features(row)))
            self.assertGreaterEqual(row["due"], row["assigned"])

    def test_inadequate_and_single_class_history_refused(self):
        with self.assertRaises(ValueError):
            train.partition([])
        with self.assertRaises(ValueError):
            train.partition([r | {"missed": 1} for r in train.simulated_tasks()])

    def test_replay_held_out_confusion_counts(self):
        data = model.load()
        _, test, _ = train.partition(list(train.simulated_tasks()))
        for algorithm in ("forest", "logistic"):
            counts = {"tn": 0, "fp": 0, "fn": 0, "tp": 0}
            for row in test:
                alert = model.score(data, train.features(row), algorithm)["flag"]
                counts[["tn", "fp", "fn", "tp"][2 * row["missed"] + int(alert)]] += 1
            self.assertEqual(counts, {k: data["results"][algorithm][k] for k in counts})
