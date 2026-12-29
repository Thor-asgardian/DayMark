from datetime import timedelta

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class User(AbstractUser):
    class Theme(models.TextChoices):
        LIGHT = "light", "Light"
        DARK = "dark", "Dark"
        SYSTEM = "system", "System"

    class StartPage(models.TextChoices):
        HOME = "home", "Overview"
        TASKS = "tasks", "Tasks"
        LEAVE = "leaves", "My leave"
        CALENDAR = "calendar", "Calendar"
        ATTENDANCE = "attendance", "Attendance"
        ANALYTICS = "analytics", "Analytics"
        PREDICTIONS = "predictions", "Predictions"

    theme = models.CharField(max_length=10, choices=Theme.choices, default=Theme.LIGHT)
    compact = models.BooleanField(default=False)
    start_page = models.CharField(
        max_length=16, choices=StartPage.choices, default=StartPage.HOME
    )
    week_start = models.PositiveSmallIntegerField(
        choices=[(0, "Monday"), (6, "Sunday")], default=0
    )

    title = models.CharField("Job title", max_length=80, blank=True)
    department = models.CharField(max_length=60, blank=True)
    is_manager = models.BooleanField(default=False)
    manager = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reports",
        limit_choices_to=Q(is_manager=True) | Q(is_superuser=True),
    )
    annual_days = models.PositiveSmallIntegerField(default=18)
    sick_days = models.PositiveSmallIntegerField(default=10)
    personal_days = models.PositiveSmallIntegerField(default=5)

    def clean(self):
        super().clean()
        if (
            self.pk
            and self.is_active
            and Registration.objects.filter(user_id=self.pk)
            .exclude(status="approved")
            .exists()
        ):
            raise ValidationError(
                "Review this account from Registrations before activating it."
            )
        seen = {self.pk}
        current = self.manager if self.manager_id else None
        while current:
            if current.pk in seen:
                raise ValidationError(
                    {"manager": "A reporting relationship cannot form a loop."}
                )
            seen.add(current.pk)
            current = current.manager
        if self.pk and not self.can_manage and self.reports.exists():
            raise ValidationError(
                "Reassign direct reports before removing manager access."
            )

        if self.pk:
            # The same configured quota applies to all years. Protect committed
            # and reserved days in the current and upcoming calendar years.
            commitments = (
                self.leaves.filter(
                    status__in=["pending", "approved"],
                    start__year__gte=timezone.localdate().year,
                )
                .values("kind", "start__year")
                .annotate(reserved=models.Sum("days"))
            )
            for entry in commitments:
                field = f"{entry['kind']}_days"
                allowance = getattr(self, field)
                if allowance is not None and allowance < entry["reserved"]:
                    raise ValidationError(
                        {
                            field: f"At least {entry['reserved']} days are already reserved in {entry['start__year']}."
                        }
                    )

    @property
    def name(self):
        return self.get_full_name() or self.username

    @property
    def initials(self):
        return "".join(word[0] for word in self.name.split()[:2]).upper()

    @property
    def can_manage(self):
        return self.is_manager or self.is_superuser

    @property
    def role(self):
        return (
            "Administrator"
            if self.is_superuser
            else "Manager"
            if self.is_manager
            else "Employee"
        )

    def __str__(self):
        return self.name


class Holiday(models.Model):
    date = models.DateField(unique=True)
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.name} ({self.date})"


def business_days(start, end):
    """Count inclusive weekdays, excluding dates in the company calendar."""
    if end < start:
        return 0
    weeks, tail = divmod((end - start).days + 1, 7)
    count = weeks * 5 + sum(
        (start + timedelta(days=i)).weekday() < 5 for i in range(tail)
    )
    holidays = Holiday.objects.filter(date__range=(start, end)).values_list(
        "date", flat=True
    )
    return count - sum(d.weekday() < 5 for d in holidays)


class Leave(models.Model):
    class Kind(models.TextChoices):
        ANNUAL = "annual", "Annual leave"
        SICK = "sick", "Sick leave"
        PERSONAL = "personal", "Personal leave"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    employee = models.ForeignKey(User, on_delete=models.PROTECT, related_name="leaves")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    start = models.DateField("Start date")
    end = models.DateField("End date")
    days = models.PositiveSmallIntegerField(editable=False)
    reason = models.TextField(max_length=600)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    reviewer = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reviews",
    )
    note = models.TextField(max_length=400, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(end__gte=F("start")), name="ordered_dates"
            ),
            models.CheckConstraint(condition=Q(days__gt=0), name="positive_days"),
            models.CheckConstraint(
                condition=~Q(employee=F("reviewer")), name="no_self_review"
            ),
        ]
        indexes = [models.Index(fields=["employee", "status", "start"])]

    @property
    def cancellable(self):
        return self.status == self.Status.PENDING or (
            self.status == self.Status.APPROVED and self.start > timezone.localdate()
        )

    def __str__(self):
        return f"{self.employee} · {self.get_kind_display()} · {self.start}"


class Task(models.Model):
    class Status(models.TextChoices):
        TODO = "todo", "To do"
        DOING = "doing", "In progress"
        DONE = "done", "Completed"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"

    title = models.CharField(max_length=120)
    description = models.TextField(max_length=1200, blank=True)
    assignee = models.ForeignKey(User, on_delete=models.PROTECT, related_name="tasks")
    creator = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="created_tasks"
    )
    due = models.DateField("Due date")
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.TODO
    )
    priority = models.CharField(
        max_length=10, choices=Priority.choices, default=Priority.MEDIUM
    )
    revision = models.PositiveIntegerField(default=1, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due", "pk"]

    @property
    def overdue(self):
        return self.status != self.Status.DONE and self.due < timezone.localdate()

    def __str__(self):
        return self.title


class TaskEvent(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    message = models.CharField(max_length=700)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class Registration(models.Model):
    """An inactive employee must be reviewed once by a superuser."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="registration"
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    reviewer = models.ForeignKey(
        User,
        null=True,
        blank=True,
        related_name="registration_reviews",
        on_delete=models.PROTECT,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(user=F("reviewer")), name="separate_registration_reviewer"
            ),
        ]

    def __str__(self):
        return f"{self.user} · {self.status}"


class Attendance(models.Model):
    employee = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="attendance"
    )
    day = models.DateField()
    check_in = models.DateTimeField()
    check_out = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-day", "-check_in"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "day"], name="one_shift_per_day"
            ),
            models.UniqueConstraint(
                fields=["employee"],
                condition=Q(check_out__isnull=True),
                name="one_open_shift",
            ),
            models.CheckConstraint(
                condition=Q(check_out__isnull=True) | Q(check_out__gte=F("check_in")),
                name="checkout_after_checkin",
            ),
        ]

    @property
    def minutes(self):
        if not self.check_out:
            return 0
        return int((self.check_out - self.check_in).total_seconds() // 60)

    @property
    def duration(self):
        return duration_label(self.minutes) if self.check_out else "Open"

    def __str__(self):
        return f"{self.employee} · {self.day}"


def duration_label(minutes):
    hours, remainder = divmod(minutes, 60)
    return f"{hours}h {remainder:02d}m"


class TaskPlan(models.Model):
    """Freeze inputs used on assignment. Record the first completion only."""

    task = models.OneToOneField(Task, on_delete=models.CASCADE, related_name="plan")
    assigned = models.DateField()
    due = models.DateField()
    workdays = models.PositiveIntegerField()
    hours = models.PositiveSmallIntegerField()
    open_tasks = models.PositiveIntegerField()
    priority = models.CharField(max_length=10, choices=Task.Priority.choices)
    first_done = models.DateField(null=True, blank=True)
    replanned = models.BooleanField(default=False)
    source = models.CharField(max_length=16)
    model_id = models.CharField(max_length=32, blank=True)
    forest = models.FloatField(null=True)
    logistic = models.FloatField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(due__gte=F("assigned")), name="plan_valid_dates"
            ),
            models.CheckConstraint(
                condition=Q(hours__gte=1, hours__lte=60), name="plan_effort_bounds"
            ),
        ]

    def label(self, today):
        if self.due >= today:
            return None
        return int(self.first_done is None or self.first_done > self.due)
