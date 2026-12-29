from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import insights, predictions, services
from .calendar_data import month_data
from .forms import (
    DecisionForm,
    LeaveForm,
    PreferencesForm,
    ProfileForm,
    RegistrationForm,
    RegistrationReviewForm,
    TaskForm,
    TaskUpdateForm,
)
from .models import (
    Holiday,
    Leave,
    Registration,
    Task,
    TaskEvent,
    TaskPlan,
    User,
    business_days,
    duration_label,
)


def page(request, template, section, **context):
    user = request.user
    context.update(section=section, today=timezone.localdate())
    if user.is_superuser:
        context["registration_count"] = Registration.objects.filter(
            status="pending"
        ).count()
    if user.can_manage:
        context["pending_count"] = (
            services.review_queue(user).filter(status="pending").count()
        )
    return render(request, f"desk/{template}.html", context)


@login_required
def home(request):
    user = request.user
    now = timezone.localtime()
    today = now.date()
    greeting = (
        "morning" if now.hour < 12 else "afternoon" if now.hour < 17 else "evening"
    )
    tasks = user.tasks.exclude(status="done")
    queue = (
        services.review_queue(user).filter(status="pending")
        if user.can_manage
        else None
    )
    away = (
        Leave.objects.filter(status="approved", end__gte=today)
        .select_related("employee")
        .order_by("start")
    )
    return page(
        request,
        "home",
        "Overview",
        greeting=greeting,
        work=tasks[:5],
        open_count=tasks.count(),
        balances=services.balances(user, today.year),
        queue=queue[:4] if queue is not None else None,
        upcoming=away[:5],
        recent=user.leaves.all()[:3],
        **month_data(user, today, request.GET.get("month", "")),
    )


@login_required
def calendar(request):
    data = month_data(request.user, timezone.localdate(), request.GET.get("month", ""))
    return page(request, "calendar", "Calendar", **data)


@login_required
def leave_list(request):
    today = timezone.localdate()
    year = (
        today.year + 1 if request.GET.get("year") == str(today.year + 1) else today.year
    )
    items = request.user.leaves.select_related("reviewer")
    return page(
        request,
        "leaves",
        "My leave",
        items=items,
        year=year,
        next_year=today.year + 1,
        balances=services.balances(request.user, year),
    )


@login_required
def request_leave(request):
    today = timezone.localdate()
    form = LeaveForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            leave = services.submit_leave(request.user, **form.cleaned_data)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Leave request sent for review.")
            return redirect("leave_detail", pk=leave.pk)
    years = [today.year, today.year + 1]
    holidays = list(
        Holiday.objects.filter(date__year__in=years).values_list("date", flat=True)
    )
    allowances = {str(y): services.balances(request.user, y) for y in years}
    return page(
        request,
        "request",
        "My leave",
        form=form,
        holidays=holidays,
        allowances=allowances,
        balances=allowances[str(today.year)],
    )


@login_required
def leave_detail(request, pk):
    leave = get_object_or_404(request.user.leaves.select_related("reviewer"), pk=pk)
    return page(request, "leave_detail", "My leave", leave=leave)


@login_required
@require_POST
def cancel(request, pk):
    try:
        services.cancel_leave(request.user, pk)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, "Leave cancelled. Your balance has been restored.")
    return redirect("leave_detail", pk=pk)


@login_required
def approvals(request):
    queue = services.review_queue(request.user)
    history = request.GET.get("view") == "history"
    items = (
        queue.exclude(status="pending")
        if history
        else queue.filter(status="pending").order_by("start")
    )
    return page(request, "approvals", "Approvals", items=items, history=history)


@login_required
def review(request, pk):
    leave = get_object_or_404(services.review_queue(request.user), pk=pk)
    form = DecisionForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            leave = services.decide_leave(
                request.user, pk, request.POST.get("action"), form.cleaned_data["note"]
            )
        except ValidationError as error:
            form.add_error(None, error)
            leave.refresh_from_db()
        else:
            messages.success(
                request, f"Request {leave.status} for {leave.employee.name}."
            )
            return redirect("approvals")
    return page(
        request,
        "leave_detail",
        "Approvals",
        leave=leave,
        form=form,
        reviewing=True,
        deadlines=[
            task
            for task in leave.employee.tasks.filter(
                due__range=(leave.start, leave.end)
            ).exclude(status="done")
            if business_days(task.due, task.due)
        ],
    )


@login_required
def tasks(request):
    team = request.user.can_manage and request.GET.get("scope", "team") == "team"
    items = services.visible_tasks(request.user)
    items = (
        items.exclude(assignee=request.user)
        if team
        else items.filter(assignee=request.user)
    )
    query = request.GET.get("q", "").strip()[:100]
    if query:
        items = items.filter(
            Q(title__icontains=query)
            | Q(assignee__first_name__icontains=query)
            | Q(assignee__last_name__icontains=query)
        )
    items = list(items.select_related("plan"))
    columns = [
        (key, label, [item for item in items if item.status == key])
        for key, label in Task.Status.choices
    ]
    return page(request, "tasks", "Tasks", columns=columns, team=team, query=query)


@login_required
@transaction.atomic
def edit_task(request, pk=None):
    if not request.user.can_manage:
        raise PermissionDenied
    item = (
        get_object_or_404(
            Task.objects.select_for_update(),
            pk=pk,
            assignee__in=services.reports(request.user),
        )
        if pk
        else None
    )
    form = TaskForm(
        request.user, request.POST if request.method == "POST" else None, instance=item
    )
    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)
        if not pk:
            task.creator = request.user
        else:
            task.revision += 1
        task.save()
        if not pk and form.cleaned_data["hours"]:
            predictions.capture(task, form.cleaned_data["hours"])
        elif pk and set(form.changed_data) & {"assignee", "priority", "due"}:
            TaskPlan.objects.filter(task=task).update(replanned=True)
        text = "Updated task" if pk else "Created task"
        TaskEvent.objects.create(
            task=task, actor=request.user, message=f"{text} for {task.assignee.name}."
        )
        messages.success(request, f"{text} for {task.assignee.name}.")
        return redirect("task_detail", pk=task.pk)
    return page(request, "task_form", "Tasks", form=form, item=item)


@login_required
def task_detail(request, pk):
    item = get_object_or_404(services.visible_tasks(request.user), pk=pk)
    form = TaskUpdateForm(
        request.POST if request.method == "POST" else None,
        initial={"status": item.status, "expected_revision": item.revision},
    )
    if request.method == "POST" and form.is_valid():
        try:
            services.update_task(request.user, pk, **form.cleaned_data)
        except services.StaleTask as error:
            item = get_object_or_404(services.visible_tasks(request.user), pk=pk)
            form = TaskUpdateForm(
                initial={
                    "status": item.status,
                    "expected_revision": item.revision,
                    "comment": form.cleaned_data["comment"],
                }
            )
            messages.error(request, error.messages[0])
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Progress saved.")
            return redirect("task_detail", pk=pk)
    return page(
        request,
        "task_detail",
        "Tasks",
        item=item,
        form=form,
        events=item.events.select_related("actor"),
        editable=item.assignee_id != request.user.pk,
    )


@login_required
def people(request):
    staff = (
        User.objects.filter(is_active=True)
        .select_related("manager")
        .order_by("first_name")
    )
    return page(request, "people", "People", people=staff)


class WorkspaceLogin(LoginView):
    redirect_authenticated_user = True

    def get_success_url(self):
        # Preserve Django's validated deep links. A visit to / opens the chosen start page.
        destination = self.get_redirect_url()
        home_url = reverse("home")
        if destination and destination != home_url:
            return destination
        start = self.request.user.start_page
        return reverse(start) if start in User.StartPage.values else home_url


class ChangePassword(PasswordChangeView):
    template_name = "registration/password.html"
    success_url = reverse_lazy("settings")
    extra_context = {"section": "Change password"}

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Password changed.")
        return response


@login_required
def settings_view(request):
    form = PreferencesForm(
        request.POST if request.method == "POST" else None, instance=request.user
    )
    if request.method == "POST" and form.is_valid():
        form.save(commit=False).save(update_fields=PreferencesForm.Meta.fields)
        messages.success(request, "Settings saved.")
        return redirect("settings")
    return page(request, "settings", "Settings", form=form)


@login_required
@transaction.atomic
def profile(request):
    # Restrict writes to the authenticated user's personal fields.
    form = ProfileForm(
        request.POST if request.method == "POST" else None, instance=request.user
    )
    if request.method == "POST" and form.is_valid():
        form.save(commit=False).save(update_fields=ProfileForm.Meta.fields)
        messages.success(request, "Profile updated.")
        return redirect("settings")
    return page(request, "profile", "My profile", form=form)


@transaction.atomic
def register(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.is_active = False
        user.save()
        Registration.objects.create(user=user)
        messages.success(
            request,
            "Registration submitted. Sign in after your administrator approves your account.",
        )
        return redirect("login")
    return render(
        request,
        "registration/register.html",
        {"form": form, "section": "Create account"},
    )


@login_required
def registrations(request):
    if not request.user.is_superuser:
        raise PermissionDenied
    items = Registration.objects.select_related("user", "reviewer")
    history = request.GET.get("view") == "history"
    items = (
        items.exclude(status="pending") if history else items.filter(status="pending")
    )
    return page(request, "registrations", "Registrations", items=items, history=history)


@login_required
def registration_detail(request, pk):
    if not request.user.is_superuser:
        raise PermissionDenied
    entry = get_object_or_404(
        Registration.objects.select_related("user", "reviewer"), pk=pk
    )
    form = RegistrationReviewForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            result = services.review_registration(
                request.user, pk, request.POST.get("action"), **form.cleaned_data
            )
        except ValidationError as error:
            form.add_error(None, " ".join(error.messages))
            entry.refresh_from_db()
        else:
            messages.success(
                request, f"Registration {result.status} for {entry.user.name}."
            )
            return redirect("registrations")
    return page(request, "registration_detail", "Registrations", entry=entry, form=form)


@login_required
def attendance(request):
    params = insights.period(request)
    if request.GET.get("export") == "csv":
        return insights.csv_report(params, "attendance")
    today = timezone.localdate()
    records = list(insights.shifts(params))
    active = request.user.attendance.filter(check_out__isnull=True).first()
    closed = request.user.attendance.filter(day=today, check_out__isnull=False).first()
    on_leave = bool(
        business_days(today, today)
        and request.user.leaves.filter(
            status="approved", start__lte=today, end__gte=today
        ).exists()
    )
    return page(
        request,
        "attendance",
        "Attendance",
        **params,
        records=records,
        active=active,
        closed=closed,
        on_leave=on_leave,
        work_time=duration_label(sum(record.minutes for record in records)),
    )


@login_required
@require_POST
def clock(request):
    action = request.POST.get("action")
    try:
        services.record_attendance(request.user, action)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, "Checked in." if action == "in" else "Checked out.")
    return redirect("attendance")


@login_required
def analytics(request):
    params = insights.period(request)
    if request.GET.get("export") == "csv":
        return insights.csv_report(params, "analytics")
    return page(
        request, "analytics", "Analytics", **params, **insights.monthly_summary(params)
    )


@login_required
def prediction_lab(request):
    from django.conf import settings

    from learning import model

    from .forms import ScenarioForm

    initial = {"workdays": 4, "hours": 24, "open_tasks": 5, "priority": "medium"}
    form = ScenarioForm(request.GET or initial)
    data = predictions.active_model()
    scores, curve, overview = [], [], []
    if data:
        for key, name in (
            ("forest", "Random Forest"),
            ("logistic", "Logistic regression"),
            ("majority", "Majority baseline"),
        ):
            overview.append(dict(name=name, **data["results"][key]))
        if form.is_valid():
            values = model.vector(**form.cleaned_data)
            for name, algorithm in (
                ("Random Forest", "forest"),
                ("Logistic regression", "logistic"),
            ):
                scores.append(dict(name=name, **model.score(data, values, algorithm)))
            for days in range(1, 16):
                result = model.score(data, [days, *values[1:]])
                curve.append(dict(days=days, selected=days == values[0], **result))
    return page(
        request,
        "predictions",
        "Predictions",
        form=form,
        synthetic=settings.DAYMARK_MODEL == "synthetic",
        data=data,
        scores=scores,
        curve=curve,
        overview=overview,
    )
