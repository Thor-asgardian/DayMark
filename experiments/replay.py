"""Compare the same two-client task sequence against a chosen Daymark checkout.

Usage from the project folder:
    python experiments/replay.py
    python experiments/replay.py --project ../Daymark

The optional project must be a trusted copy of Daymark. Uses an in-memory
database. Existing accounts and tasks are never loaded.
"""

import argparse
import csv
import os
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--project", type=Path, default=Path(__file__).resolve().parents[1]
    )
    args = parser.parse_args()
    root = args.project.resolve()
    if not (root / "desk" / "services.py").is_file():
        parser.error("Select the Daymark directory containing manage.py.")
    sys.path.insert(0, str(root))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    os.environ["DJANGO_DEBUG"] = "1"
    os.environ["DJANGO_ALLOWED_HOSTS"] = "testserver"
    from django.core.management.utils import get_random_secret_key

    os.environ["DJANGO_SECRET_KEY"] = get_random_secret_key()
    import django
    from django.conf import settings

    settings.DATABASES["default"]["NAME"] = ":memory:"
    django.setup()
    from django.core.management import call_command
    from django.test import Client
    from django.test.utils import setup_test_environment
    from django.utils import timezone

    from desk.models import Task, User

    setup_test_environment()
    call_command("migrate", verbosity=0)
    manager = User.objects.create_user("manager", is_manager=True)
    employee = User.objects.create_user("employee", manager=manager)
    lead, staff = Client(), Client()
    lead.force_login(manager)
    staff.force_login(employee)
    output = csv.writer(sys.stdout, lineterminator="\n")
    output.writerow(
        [
            "initial",
            "employee_change",
            "expected",
            "observed",
            "result",
            "comment_saved",
            "conflict_shown",
        ]
    )
    for before in Task.Status.values:
        for after in Task.Status.values:
            task = Task.objects.create(
                title="Trial",
                creator=manager,
                assignee=employee,
                due=timezone.localdate(),
                status=before,
            )
            path = f"/tasks/{task.pk}/"
            cached = lead.get(path).context["form"].initial.copy()
            if before != after:
                latest = staff.get(path).context["form"].initial.copy()
                result = staff.post(
                    path, latest | {"status": after, "comment": "Progress"}
                )
                task.refresh_from_db()
                if result.status_code != 302 or task.status != after:
                    raise RuntimeError("Employee transition failed")
            response = lead.post(path, cached | {"comment": "Manager note"})
            if response.status_code not in (200, 302):
                raise RuntimeError("Unexpected response")
            task.refresh_from_db()
            saved = task.events.filter(
                actor=manager, message__contains="Manager note"
            ).exists()
            conflict = "Someone updated this task" in response.content.decode()
            output.writerow(
                [
                    before,
                    after if after != before else "none",
                    after,
                    task.status,
                    "preserved" if task.status == after else "overwritten",
                    int(saved),
                    int(conflict),
                ]
            )


if __name__ == "__main__":
    main()
