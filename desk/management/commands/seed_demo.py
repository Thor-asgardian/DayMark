from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from desk.models import Attendance, Holiday, Leave, Task, TaskEvent, User, business_days


class Command(BaseCommand):
    help = "Populate an empty local database with fictional demo data."

    @transaction.atomic
    def handle(self, *args, **options):
        if User.objects.exists():
            self.stdout.write("Accounts already exist. Keeping your data unchanged.")
            return
        if not settings.DEBUG:
            raise CommandError("Demo accounts are disabled outside development mode.")
        today = timezone.localdate()
        for year in (today.year, today.year + 1):
            for month, day, name in [
                (1, 1, "New Year’s Day"),
                (1, 26, "Republic Day"),
                (8, 15, "Independence Day"),
                (12, 25, "Winter holiday"),
            ]:
                Holiday.objects.get_or_create(
                    date=date(year, month, day), defaults={"name": name}
                )

        def person(username, first, last, title, manager=None, lead=False, admin=False):
            return User.objects.create_user(
                username=username,
                first_name=first,
                last_name=last,
                email=f"{username}@example.test",
                department="Operations" if admin else "Product",
                manager=manager,
                title=title,
                is_manager=lead,
                is_staff=admin,
                is_superuser=admin,
                password="Daymark!2026"
                if username in ("admin", "manager", "employee")
                else None,
            )

        admin = person("admin", "Mira", "Shah", "HR administrator", admin=True)
        manager = person("manager", "Rohan", "Mehta", "Product lead", admin, True)
        employee = person("employee", "Aanya", "Rao", "Product designer", manager)
        sam = person("samar", "Samar", "Das", "Frontend engineer", manager)
        isha = person("isha", "Isha", "Nair", "UX researcher", manager)
        kabir = person("kabir", "Kabir", "Patel", "QA engineer", manager)
        neha = person("neha", "Neha", "Dev", "Product analyst", manager)

        def workday(offset, direction=1):
            day = today + timedelta(days=offset)
            while not business_days(day, day):
                day += timedelta(days=direction)
            return day

        def leave(who, kind, offset, span, reason, pending=False):
            direction = -1 if offset < 0 else 1
            start = end = workday(offset, direction)
            while business_days(start, end) < span:
                if direction == 1:
                    end += timedelta(days=1)
                else:
                    start -= timedelta(days=1)
                if start.year != end.year:
                    # Keep each sample within the same calendar year.
                    start = end = workday(
                        (end - today).days if direction == 1 else (start - today).days,
                        direction,
                    )
            record = Leave.objects.create(
                employee=who,
                kind=kind,
                start=start,
                end=end,
                days=span,
                reason=reason,
                status="pending" if pending else "approved",
                reviewer=None if pending else who.manager,
                reviewed_at=None
                if pending
                else timezone.now() + timedelta(days=min(0, offset - span - 1)),
                note="" if pending else "Approved. Coverage is arranged.",
            )
            Leave.objects.filter(pk=record.pk).update(
                created_at=timezone.now() + timedelta(days=min(-1, offset - span - 2))
            )

        leave(employee, "annual", -44, 5, "Family holiday.")
        leave(employee, "sick", -21, 2, "Recovery time.")
        leave(employee, "personal", -8, 1, "Personal appointment.")
        leave(isha, "annual", 1, 2, "Family event.")
        leave(kabir, "personal", 5, 1, "Personal appointment.")
        leave(neha, "annual", 9, 3, "Visiting family.")
        leave(
            sam,
            "personal",
            2,
            1,
            "Moving day. I have shared the release checklist.",
            True,
        )
        leave(
            isha,
            "annual",
            12,
            3,
            "Short trip. Samar will cover the research review.",
            True,
        )
        leave(manager, "annual", 18, 2, "Family trip.", True)

        samples = [
            (
                employee,
                "Review onboarding wireframes",
                "doing",
                "high",
                0,
                "Check the first-run screens and share annotated feedback with the product team.",
            ),
            (
                employee,
                "Update the design system",
                "todo",
                "medium",
                1,
                "Document the new input states and spacing rules.",
            ),
            (
                employee,
                "Prepare sprint demo",
                "doing",
                "medium",
                3,
                "Prepare a walkthrough of the new dashboard for the team review.",
            ),
            (
                employee,
                "Organise research notes",
                "todo",
                "low",
                6,
                "Group interview notes by theme and share the findings.",
            ),
            (
                employee,
                "Publish mobile handoff",
                "done",
                "high",
                -2,
                "Include export assets and accessibility notes.",
            ),
            (
                sam,
                "Build the profile editor",
                "doing",
                "medium",
                4,
                "Add validation messages for required fields.",
            ),
            (
                isha,
                "Schedule usability sessions",
                "todo",
                "low",
                6,
                "Find five volunteers for the next round.",
            ),
            (
                kabir,
                "Verify the release checklist",
                "done",
                "high",
                -1,
                "Check mobile layouts and keyboard access.",
            ),
            (
                manager,
                "Plan next sprint",
                "doing",
                "high",
                1,
                "Review open items and confirm capacity.",
            ),
            (
                manager,
                "Review team goals",
                "todo",
                "medium",
                4,
                "Collect feedback and schedule check-ins.",
            ),
        ]
        for who, title, status, priority, offset, detail in samples:
            task = Task.objects.create(
                title=title,
                assignee=who,
                creator=who.manager,
                description=detail,
                due=workday(offset),
                priority=priority,
                status=status,
            )
            TaskEvent.objects.create(
                task=task, actor=who.manager, message=f"Created task for {who.name}."
            )
            if status != "todo":
                TaskEvent.objects.create(
                    task=task,
                    actor=who,
                    message=f"Changed status to {task.get_status_display()}.",
                )
        # Past shifts only, so the demo user can check in today.
        for offset in range(1, 26):
            day = today - timedelta(days=offset)
            if not business_days(day, day):
                continue
            for index, staff in enumerate([employee, manager, isha, sam, neha, kabir]):
                if staff.leaves.filter(
                    status="approved", start__lte=day, end__gte=day
                ).exists():
                    continue
                arrival = timezone.make_aware(
                    datetime.combine(day, time(9, (offset * index + 7) % 30))
                )
                Attendance.objects.create(
                    employee=staff,
                    day=day,
                    check_in=arrival,
                    check_out=arrival + timedelta(minutes=450 + (index * offset) % 70),
                )
        self.stdout.write(
            self.style.SUCCESS("Created local demo accounts and example records.")
        )
