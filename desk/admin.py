from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Attendance, Holiday, Leave, Registration, Task, TaskEvent, User

admin.site.site_header = "Daymark administration"
admin.site.site_title = "Daymark"


@admin.register(User)
class EmployeeAdmin(UserAdmin):
    extra = (
        ("Employment", {"fields": ("department", "title", "manager", "is_manager")}),
        (
            "Yearly leave allowance",
            {"fields": ("annual_days", "sick_days", "personal_days")},
        ),
    )
    fieldsets = UserAdmin.fieldsets + extra
    add_fieldsets = (
        UserAdmin.add_fieldsets
        + (("Profile", {"fields": ("first_name", "last_name", "email")}),)
        + extra
    )
    list_display = (
        "username",
        "first_name",
        "last_name",
        "department",
        "manager",
        "is_manager",
        "is_active",
    )
    list_filter = ("department", "is_manager", "is_active")


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
    list_display = ("name", "date")


class AuditAdmin(admin.ModelAdmin):
    """Use the workspace for changes so permission and validation rules always run."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Leave)
class LeaveAdmin(AuditAdmin):
    list_display = ("employee", "kind", "start", "end", "days", "status", "reviewer")
    list_filter = ("status", "kind", "start")


@admin.register(Task)
class TaskAdmin(AuditAdmin):
    list_display = ("title", "assignee", "priority", "status", "due")
    list_filter = ("status", "priority")


@admin.register(TaskEvent)
class EventAdmin(AuditAdmin):
    list_display = ("task", "actor", "message", "created_at")


@admin.register(Registration)
class RegistrationAdmin(AuditAdmin):
    list_display = ("user", "created_at", "status", "reviewer", "reviewed_at")
    list_filter = ("status",)


@admin.register(Attendance)
class AttendanceAdmin(AuditAdmin):
    list_display = ("employee", "day", "check_in", "check_out", "duration")
    list_filter = ("day",)
