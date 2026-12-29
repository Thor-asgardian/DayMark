"""Use only original scheduling inputs. Never infer outcomes from free-text events."""

import json
import logging
from hashlib import sha256

from django.conf import settings
from django.utils import timezone

from learning import model

from .models import Task, TaskPlan, business_days

logger = logging.getLogger(__name__)


def active_model():
    try:
        return model.load(settings.DAYMARK_MODEL)
    except (OSError, ValueError, KeyError):
        logger.warning("Could not load the selected prediction model")
        return None


def capture(task, hours):
    assigned = timezone.localdate()
    if task.due < assigned:
        return
    days = business_days(assigned, task.due)
    count = (
        task.assignee.tasks.exclude(pk=task.pk).exclude(status=Task.Status.DONE).count()
    )
    inputs = model.vector(days, hours, count, task.priority)
    data = active_model()
    plan = TaskPlan(
        task=task,
        assigned=assigned,
        due=task.due,
        priority=task.priority,
        hours=hours,
        workdays=days,
        open_tasks=count,
        source=settings.DAYMARK_MODEL,
    )
    if data and model.supported(inputs):
        plan.model_id = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[
            :12
        ]
        for kind in ("forest", "logistic"):
            setattr(plan, kind, model.score(data, inputs, kind)["percent"])
    plan.save()
    return plan


def matured_rows():
    today = timezone.localdate()
    eligible = TaskPlan.objects.filter(
        due__lt=today, workdays__range=(1, 15), open_tasks__lte=12
    )
    for p in eligible.order_by("assigned", "pk").iterator():
        yield {
            "assigned": p.assigned,
            "due": p.due,
            "workdays": p.workdays,
            "hours": p.hours,
            "open_tasks": p.open_tasks,
            "priority": p.priority,
            "missed": p.label(today),
        }
