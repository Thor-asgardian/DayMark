"""Calendar-month reports. All queries start with the selected user's authorised scope."""

import csv
from collections import Counter, defaultdict
from datetime import date, timedelta

from django.http import HttpResponse
from django.utils import timezone

from .models import Attendance, Holiday, Leave, Task, User, duration_label
from .services import reports


def period(request):
    today = timezone.localdate()
    try:
        first = date.fromisoformat(request.GET.get("month", "") + "-01")
        if first.day != 1 or not 1901 <= first.year <= 2099:
            raise ValueError
    except ValueError:
        first = today.replace(day=1)
    following = (first + timedelta(days=32)).replace(day=1)
    team = request.user.can_manage and request.GET.get("scope") == "team"
    staff = (
        reports(request.user).filter(is_active=True)
        if team
        else User.objects.filter(pk=request.user.pk)
    )
    return {
        "month": first,
        "end": following - timedelta(days=1),
        "previous": first - timedelta(days=1),
        "following": following,
        "team": team,
        "scope": "team" if team else "mine",
        "staff": staff.order_by("first_name", "last_name", "pk"),
    }


def shifts(params):
    return Attendance.objects.filter(
        employee__in=params["staff"], day__range=(params["month"], params["end"])
    ).select_related("employee")


def monthly_summary(params):
    start, end = params["month"], params["end"]
    staff = list(params["staff"])
    rows = {
        person.pk: {
            "person": person,
            "tasks": 0,
            "done": 0,
            "overdue": 0,
            "days": 0,
            "minutes": 0,
            "leave": 0,
            "conflicts": 0,
        }
        for person in staff
    }
    holidays = set(
        Holiday.objects.filter(date__range=(start, end)).values_list("date", flat=True)
    )
    away = defaultdict(set)
    absences = Leave.objects.filter(
        employee_id__in=rows, status="approved", start__lte=end, end__gte=start
    )
    for leave in absences:
        day = max(start, leave.start)
        while day <= min(end, leave.end):
            if day.weekday() < 5 and day not in holidays:
                away[leave.employee_id].add(day)
            day += timedelta(days=1)
    for person_id, days in away.items():
        rows[person_id]["leave"] = len(days)
    counts = Counter()
    coverage = []
    today = timezone.localdate()
    for task in Task.objects.filter(
        assignee_id__in=rows, due__range=(start, end)
    ).select_related("assignee"):
        row = rows[task.assignee_id]
        row["tasks"] += 1
        counts[task.status] += 1
        if task.status == "done":
            row["done"] += 1
        else:
            row["overdue"] += int(task.due < today)
            if task.due in away[task.assignee_id]:
                row["conflicts"] += 1
                coverage.append(task)
    for record in shifts(params):
        row = rows[record.employee_id]
        row["days"] += 1
        row["minutes"] += record.minutes
    totals = Counter()
    for row in rows.values():
        totals.update({key: value for key, value in row.items() if key != "person"})
        row["duration"] = duration_label(row["minutes"])
    bars = [
        {
            "label": label,
            "status": status,
            "count": counts[status],
            "percentage": round(100 * counts[status] / totals["tasks"])
            if totals["tasks"]
            else 0,
        }
        for status, label in Task.Status.choices
    ]
    return {
        "rows": list(rows.values()),
        "totals": totals,
        "work_time": duration_label(totals["minutes"]),
        "bars": bars,
        "percent": bars[-1]["percentage"],
        "coverage": coverage,
    }


def csv_text(value):
    text = str(value)
    return (
        "'" + text
        if text.lstrip().startswith(("=", "+", "-", "@"))
        or text.startswith(("\r", "\t", "\n"))
        else text
    )


def csv_report(params, mode):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    filename = f"daymark-{mode}-{params['scope']}-{params['month']:%Y-%m}.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "private, no-store"
    response.write("\ufeff")
    writer = csv.writer(response)
    if mode == "attendance":
        writer.writerow(
            [
                "Username",
                "Employee",
                "Shift date",
                "In (IST)",
                "Out (IST)",
                "Closed minutes",
            ]
        )
        for shift in shifts(params):
            writer.writerow(
                [
                    csv_text(shift.employee.username),
                    csv_text(shift.employee.name),
                    shift.day.isoformat(),
                    timezone.localtime(shift.check_in).strftime("%Y-%m-%d %H:%M"),
                    timezone.localtime(shift.check_out).strftime("%Y-%m-%d %H:%M")
                    if shift.check_out
                    else "",
                    shift.minutes if shift.check_out else "",
                ]
            )
    else:
        writer.writerow(
            [
                "Month",
                "Username",
                "Employee",
                "Tasks due",
                "Completed",
                "Overdue",
                "Days checked in",
                "Closed minutes",
                "Approved leave days",
                "Open tasks due on leave",
            ]
        )
        for row in monthly_summary(params)["rows"]:
            writer.writerow(
                [
                    params["month"].strftime("%Y-%m"),
                    csv_text(row["person"].username),
                    csv_text(row["person"].name),
                    row["tasks"],
                    row["done"],
                    row["overdue"],
                    row["days"],
                    row["minutes"],
                    row["leave"],
                    row["conflicts"],
                ]
            )
    return response
