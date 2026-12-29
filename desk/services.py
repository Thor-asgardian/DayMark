"""Access scopes and atomic state transitions shared by the HTML views."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import (
    Attendance,
    Leave,
    Registration,
    Task,
    TaskEvent,
    User,
    business_days,
)


def reports(user):
    if user.is_superuser:
        return User.objects.exclude(pk=user.pk)
    if user.is_manager:
        return user.reports.exclude(pk=user.pk)
    return User.objects.none()


def review_queue(user):
    if not user.can_manage:
        raise PermissionDenied
    return Leave.objects.filter(employee__in=reports(user)).select_related(
        "employee", "reviewer"
    )


def visible_tasks(user):
    return Task.objects.filter(
        Q(assignee=user) | Q(assignee__in=reports(user))
    ).select_related("assignee", "creator")


def balances(employee, year):
    totals = (
        employee.leaves.filter(start__year=year)
        .values("kind")
        .annotate(
            approved=Sum("days", filter=Q(status=Leave.Status.APPROVED), default=0),
            pending=Sum("days", filter=Q(status=Leave.Status.PENDING), default=0),
        )
    )
    by_kind = {entry["kind"]: entry for entry in totals}
    result = []
    for kind, label in Leave.Kind.choices:
        counts = by_kind.get(kind, {})
        approved, pending = counts.get("approved", 0), counts.get("pending", 0)
        total = getattr(employee, f"{kind}_days")
        left = total - approved - pending
        result.append(
            {
                "kind": kind,
                "label": label,
                "approved": approved,
                "pending": pending,
                "total": total,
                "left": left,
                "percent": round(100 * max(left, 0) / total) if total else 0,
            }
        )
    return result


def check_dates(start, end):
    today = timezone.localdate()
    if start < today:
        raise ValidationError("Choose today or a future date.")
    if end < start:
        raise ValidationError("The end date must be on or after the start date.")
    if start.year != end.year:
        raise ValidationError("Split dates across calendar years into two requests.")
    if start.year > today.year + 1:
        raise ValidationError("Choose this year or next year.")
    days = business_days(start, end)
    if not days:
        raise ValidationError(
            "Include at least one working day. Weekends and holidays are excluded."
        )
    return days


@transaction.atomic
def submit_leave(employee, *, kind, start, end, reason):
    employee = User.objects.select_for_update().get(pk=employee.pk)
    reviewers = User.objects.filter(is_active=True).exclude(pk=employee.pk)
    if not reviewers.filter(
        Q(is_superuser=True) | Q(pk=employee.manager_id, is_manager=True)
    ).exists():
        raise ValidationError(
            "No other active reviewer is available. Ask an administrator to assign a manager."
        )
    days = check_dates(start, end)
    if kind not in Leave.Kind.values:
        raise ValidationError("Select a leave type.")
    if employee.leaves.filter(
        status__in=[Leave.Status.PENDING, Leave.Status.APPROVED],
        start__lte=end,
        end__gte=start,
    ).exists():
        raise ValidationError("These dates overlap a pending or approved request.")
    remaining = next(
        item["left"] for item in balances(employee, start.year) if item["kind"] == kind
    )
    if days > remaining:
        raise ValidationError(
            f"Only {remaining} days available for {start.year}. Choose a shorter period or another type."
        )
    leave = Leave(
        employee=employee,
        kind=kind,
        start=start,
        end=end,
        reason=reason.strip(),
        days=days,
    )
    leave.full_clean()
    leave.save()
    return leave


@transaction.atomic
def decide_leave(user, pk, action, note):
    leave = get_object_or_404(review_queue(user).select_for_update(), pk=pk)
    if leave.status != Leave.Status.PENDING:
        raise ValidationError("This request has already been processed.")
    if action not in ("approve", "reject"):
        raise ValidationError("Choose approve or reject.")
    if action == "reject" and not note.strip():
        raise ValidationError("Please give a reason for rejection.")
    if action == "approve":
        shifts = Attendance.objects.filter(
            employee=leave.employee, day__range=(leave.start, leave.end)
        )
        if any(business_days(day, day) for day in shifts.values_list("day", flat=True)):
            raise ValidationError(
                "Attendance is already recorded on a requested working day. Ask the employee to correct the dates."
            )
        balance = next(
            b
            for b in balances(leave.employee, leave.start.year)
            if b["kind"] == leave.kind
        )
        if balance["left"] < 0:
            raise ValidationError(
                "The allowance has changed. Resolve the balance before approving."
            )
    leave.status = (
        Leave.Status.APPROVED if action == "approve" else Leave.Status.REJECTED
    )
    leave.reviewer = user
    leave.reviewed_at = timezone.now()
    leave.note = note.strip()
    leave.full_clean()
    leave.save()
    return leave


@transaction.atomic
def cancel_leave(user, pk):
    leave = get_object_or_404(user.leaves.select_for_update(), pk=pk)
    if not leave.cancellable:
        raise ValidationError(
            "Only pending requests or future approved leave can be cancelled."
        )
    leave.status = Leave.Status.CANCELLED
    leave.cancelled_at = timezone.now()
    leave.save(update_fields=["status", "cancelled_at"])


@transaction.atomic
def update_task(user, pk, status, comment, *, expected_revision):
    task = get_object_or_404(visible_tasks(user).select_for_update(), pk=pk)
    if task.revision != expected_revision:
        raise StaleTask(
            "Someone updated this task. Your change was not saved. Review the current status and submit again."
        )
    if status not in Task.Status.values:
        raise ValidationError("Invalid task status.")
    event = ""
    if task.status != status:
        task.status = status

        event = f"Changed status to {task.get_status_display()}."
    comment = comment.strip()
    if not event and not comment:
        raise ValidationError("Change the status or write an update.")
    task.revision += 1
    task.save(update_fields=["status", "updated_at", "revision"])
    if event and task.status == Task.Status.DONE:
        from .models import TaskPlan

        TaskPlan.objects.filter(task=task, first_done__isnull=True).update(
            first_done=timezone.localdate(task.updated_at)
        )
    TaskEvent.objects.create(
        task=task, actor=user, message=f"{event} {comment}".strip()
    )


class StaleTask(ValidationError):
    """An update was based on an older revision of a task."""


@transaction.atomic
def review_registration(actor, pk, action, manager, note):
    if not actor.is_superuser:
        raise PermissionDenied
    entry = get_object_or_404(Registration.objects.select_for_update(), pk=pk)
    account = User.objects.select_for_update().get(pk=entry.user_id)
    if actor.pk == account.pk or entry.status != "pending" or account.is_active:
        raise ValidationError("This registration cannot be reviewed.")
    if action not in ("approve", "reject"):
        raise ValidationError("Select an action.")
    if action == "approve" and (
        not manager
        or not User.objects.filter(
            pk=manager.pk, is_active=True, is_manager=True
        ).exists()
    ):
        raise ValidationError("Assign an active manager to approve this account.")
    if action == "reject" and not note.strip():
        raise ValidationError("Please enter the reason for rejection.")
    entry.status = "approved" if action == "approve" else "rejected"
    entry.reviewer = actor
    entry.reviewed_at = timezone.now()
    entry.note = note.strip()
    entry.save()
    if action == "approve":
        account.manager = manager
        account.is_active = True
        account.is_staff = account.is_manager = account.is_superuser = False
        account.full_clean()
        account.save()
    return entry


@transaction.atomic
def record_attendance(employee, action):
    employee = User.objects.select_for_update().get(pk=employee.pk)
    now = timezone.now()
    day = timezone.localdate(now)
    active = (
        employee.attendance.select_for_update().filter(check_out__isnull=True).first()
    )
    if action == "out":
        if not active:
            raise ValidationError("There is no open check-in.")
        if active.check_in > now:
            raise ValidationError(
                "The recorded check-in is in the future. Check the server clock."
            )
        active.check_out = now
        active.save(update_fields=["check_out"])
        return active
    if action != "in":
        raise ValidationError("Choose check in or check out.")
    if active or employee.attendance.filter(day=day).exists():
        raise ValidationError("An open shift or a check-in for today already exists.")
    if (
        business_days(day, day)
        and employee.leaves.filter(
            status="approved", start__lte=day, end__gte=day
        ).exists()
    ):
        raise ValidationError(
            "You have approved leave today. Contact your manager if this is incorrect."
        )
    return Attendance.objects.create(employee=employee, day=day, check_in=now)
