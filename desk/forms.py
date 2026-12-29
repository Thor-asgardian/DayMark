from datetime import date

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.utils import timezone

from .models import Leave, Task, User
from .services import reports


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self):
        super().__init__(format="%Y-%m-%d")


class LeaveForm(forms.Form):
    kind = forms.ChoiceField(label="Leave type", choices=Leave.Kind.choices)
    start = forms.DateField(label="Start date", widget=DateInput)
    end = forms.DateField(label="End date", widget=DateInput)
    reason = forms.CharField(
        max_length=600,
        widget=forms.Textarea(
            attrs={"rows": 4, "placeholder": "Add a brief note for your manager."}
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        for field in ("start", "end"):
            self.fields[field].widget.attrs.update(
                min=today.isoformat(), max=date(today.year + 1, 12, 31).isoformat()
            )


class DecisionForm(forms.Form):
    note = forms.CharField(
        label="Review note",
        required=False,
        max_length=400,
        widget=forms.Textarea(
            attrs={"rows": 3, "placeholder": "Required if rejecting"}
        ),
    )


class TaskForm(forms.ModelForm):
    hours = forms.IntegerField(
        label="Estimated effort in hours",
        min_value=1,
        max_value=60,
        required=False,
        help_text="Add 1–60 hours to save a deadline prediction for this assignment.",
    )
    expected_revision = forms.IntegerField(
        min_value=1, widget=forms.HiddenInput, required=False
    )

    class Meta:
        model = Task
        fields = ["title", "assignee", "due", "priority", "description"]
        widgets = {"due": DateInput, "description": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = (
            reports(user).filter(is_active=True).order_by("first_name")
        )
        if self.instance.pk:
            self.fields.pop("hours")
            self.fields["expected_revision"].required = True
            self.initial["expected_revision"] = self.instance.revision
        if not self.instance.pk:
            self.fields["due"].widget.attrs["min"] = timezone.localdate().isoformat()

    def clean(self):
        data = super().clean()
        if self.instance.pk and data.get("expected_revision") != self.instance.revision:
            raise forms.ValidationError(
                "This task changed. Reload to review the latest details before editing."
            )
        return data

    def clean_due(self):
        due = self.cleaned_data["due"]
        if due < timezone.localdate() and due != self.instance.due:
            raise forms.ValidationError("Select today or a future due date.")
        return due


class TaskUpdateForm(forms.Form):
    expected_revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    status = forms.ChoiceField(choices=Task.Status.choices)
    comment = forms.CharField(
        required=False,
        max_length=600,
        label="Comment (optional)",
        widget=forms.Textarea(
            attrs={"rows": 3, "placeholder": "Share progress or a blocker…"}
        ),
    )


class RegistrationForm(UserCreationForm):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField(max_length=254)
    department = forms.CharField(max_length=60)
    title = forms.CharField(max_length=80, label="Job title")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("first_name", "last_name", "username", "email", "department", "title")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "This email is already registered. Contact your administrator."
            )
        return email


class RegistrationReviewForm(forms.Form):
    manager = forms.ModelChoiceField(
        queryset=User.objects.filter(is_active=True, is_manager=True).order_by(
            "first_name", "username"
        ),
        required=False,
        empty_label="Choose a manager for approval",
    )
    note = forms.CharField(
        label="Internal note",
        max_length=250,
        required=False,
        widget=forms.Textarea(
            attrs={"rows": 2, "placeholder": "Required for rejection"}
        ),
    )


class ScenarioForm(forms.Form):
    workdays = forms.IntegerField(label="Working days", min_value=1, max_value=15)
    hours = forms.IntegerField(label="Estimated hours", min_value=1, max_value=60)
    open_tasks = forms.IntegerField(label="Other open tasks", min_value=0, max_value=12)
    priority = forms.ChoiceField(label="Priority", choices=Task.Priority.choices)


class PreferencesForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("theme", "compact", "start_page", "week_start")
        widgets = {"theme": forms.RadioSelect()}
        labels = {
            "start_page": "Page after sign-in",
            "week_start": "First day of the week",
        }


class ProfileForm(forms.ModelForm):
    first_name = forms.CharField(max_length=150, label="First name")

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if (
            email
            and User.objects.exclude(pk=self.instance.pk)
            .filter(email__iexact=email)
            .exists()
        ):
            raise forms.ValidationError("This email address is already in use.")
        return email
