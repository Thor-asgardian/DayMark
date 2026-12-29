"""Month grid with company holidays, the viewer's requests and team availability."""

from calendar import Calendar
from datetime import date, timedelta

from django.db.models import Q

from .models import Holiday, Leave


def month_data(user, today, month):
    try:
        first = date.fromisoformat(month + "-01")
        if not 1901 <= first.year <= 2099:
            raise ValueError
    except (TypeError, ValueError):
        first = today.replace(day=1)
    next_month = (first + timedelta(days=32)).replace(day=1)
    last = next_month - timedelta(days=1)
    holidays = dict(
        Holiday.objects.filter(date__range=(first, last)).values_list("date", "name")
    )
    leaves = list(
        Leave.objects.filter(
            Q(status="approved") | Q(status="pending", employee=user),
            start__lte=last,
            end__gte=first,
        )
        .select_related("employee")
        .order_by("start", "employee__first_name")
    )
    weeks = []
    calendar = Calendar(firstweekday=user.week_start)
    names = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
    for week in calendar.monthdatescalendar(first.year, first.month):
        cells = []
        for day in week:
            events = []
            if day.month == first.month:
                if day in holidays:
                    events.append(("holiday", holidays[day]))
                elif day.weekday() < 5:
                    for leave in leaves:
                        if leave.start <= day <= leave.end:
                            mine = leave.employee_id == user.pk
                            events.append(
                                (
                                    leave.status if mine else "away",
                                    leave.get_kind_display()
                                    if mine
                                    else leave.employee.name,
                                )
                            )
            cells.append(
                {"day": day, "outside": day.month != first.month, "events": events}
            )
        weeks.append(cells)
    return {
        "weeks": weeks,
        "month": first,
        "prev": first - timedelta(days=1),
        "next": next_month,
        "weekdays": [names[n] for n in calendar.iterweekdays()],
    }
