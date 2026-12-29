from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import path

from desk import views

urlpatterns = [
    path("register/", views.register, name="register"),
    path("registrations/", views.registrations, name="registrations"),
    path(
        "registrations/<int:pk>/", views.registration_detail, name="registration_detail"
    ),
    path("attendance/", views.attendance, name="attendance"),
    path("attendance/clock/", views.clock, name="clock"),
    path("predictions/", views.prediction_lab, name="predictions"),
    path("analytics/", views.analytics, name="analytics"),
    path("admin/", admin.site.urls),
    path("login/", views.WorkspaceLogin.as_view(), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("settings/", views.settings_view, name="settings"),
    path("profile/", views.profile, name="profile"),
    path(
        "profile/password/",
        views.ChangePassword.as_view(),
        name="password_change",
    ),
    path("", views.home, name="home"),
    path("calendar/", views.calendar, name="calendar"),
    path("leave/", views.leave_list, name="leaves"),
    path("leave/new/", views.request_leave, name="request_leave"),
    path("leave/<int:pk>/", views.leave_detail, name="leave_detail"),
    path("leave/<int:pk>/cancel/", views.cancel, name="cancel"),
    path("approvals/", views.approvals, name="approvals"),
    path("approvals/<int:pk>/", views.review, name="review"),
    path("tasks/", views.tasks, name="tasks"),
    path("tasks/new/", views.edit_task, name="new_task"),
    path("tasks/<int:pk>/", views.task_detail, name="task_detail"),
    path("tasks/<int:pk>/edit/", views.edit_task, name="edit_task"),
    path("people/", views.people, name="people"),
]
