from django import template
from django.utils.html import format_html

register = template.Library()

# Locally drawn line icons. Paths are static, never derived from user input.
PATHS = {
    "settings": "M9.4 4.1 10 2h4l.6 2.1 1.9 1.1 2.2-.5 2 3.5-1.5 1.6v2.3l1.5 1.7-2 3.5-2.2-.5-1.9 1.1L14 20h-4l-.6-2.1-1.9-1.1-2.2.5-2-3.5 1.5-1.7V9.8L3.3 8.2l2-3.5 2.2.5z M15.2 11a3.2 3.2 0 1 1-6.4 0 3.2 3.2 0 0 1 6.4 0",
    "display": "M4 4h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z M12 16v4m-4 0h8",
    "sliders": "M3 7h4m4 0h10M3 17h10m4 0h4 M11 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M17 17a2 2 0 1 1-4 0 2 2 0 0 1 4 0",
    "prediction": "M3 17l6-6 4 4 4-5 M17 5h4v4 M21 5l-2 2 M3 21h18",
    "chart": "M4 3v17h17 M9 15V9 M14 15V4 M19 15v-4",
    "download": "M12 3v11 M7 10l5 5 5-5 M4 15v5h16v-5",
    "grid": "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    "tasks": "M9 4h6v4H9z M9 6H5v15h14V6h-4 M8 14l3 3 5-6",
    "leaf": "M20 3C15 7 5 2 4 13a7 7 0 0 0 8 7c8-1 9-11 8-17z M3 22l12-12",
    "calendar": "M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2z M3 10h18 M8 3v4 M16 3v4 M8 14h.2 M12 14h.2 M16 14h.2 M8 17h.2 M12 17h.2",
    "team": "M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M2 20a7 6 0 0 1 14 0 M16 4a4 4 0 0 1 0 8 M18 15q4 1 4 5",
    "check": "M21 12a9 9 0 1 1-9-9q2 0 4 1 M8 11l4 4 9-10",
    "out": "M10 4H4v16h6 M9 12h12 M16 7l5 5-5 5",
    "user": "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M5 21a7 6 0 0 1 14 0",
    "right": "M9 6l6 6-6 6",
    "left": "M15 6l-6 6 6 6",
    "arrow": "M4 12h16 M14 6l6 6-6 6",
    "back": "M20 12H4 M10 6l-6 6 6 6",
    "plus": "M12 5v14 M5 12h14",
    "menu": "M3 6h18 M3 12h18 M3 18h18",
    "cross": "M6 6l12 12 M18 6L6 18",
    "shield": "M12 2L4 5v7q1 7 8 10 7-3 8-10V5z M8 12l3 3 5-6",
    "flag": "M5 21V4q4-2 8 0t7 0v10q-3 2-7 0t-8 0",
    "clock": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l4 2",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6",
    "edit": "M4 16l13-13 4 4-13 13-5 1z M14 6l4 4",
    "lock": "M5 10h14v11H5z M8 10V7a4 4 0 1 1 8 0v3 M12 14v3",
}


@register.simple_tag
def icon(name):
    return format_html(
        '<svg aria-hidden="true" class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="{}"/></svg>',
        PATHS[name],
    )
