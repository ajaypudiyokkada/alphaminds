"""Staff portal shell: the ONE place that says which menu items exist and who may see them.

MENU maps each item to the roles allowed to see it. Roles are plain strings so the RBAC phase can
add more (e.g. "coach", "centre_admin") by editing this list and `portal_role()` only: the sidebar,
the mobile tab bar and the "Coming soon" pages all read from here.
"""
from django.urls import reverse
from django.utils.safestring import mark_safe

ROLE_SUPERUSER = "superuser"
ROLE_CENTRE_STAFF = "centre_staff"
ROLE_MENTOR = "mentor"  # views assigned athletes' MTQ reports and summaries; no editing, no admin, no KPI config

ROLE_LABELS = {
    ROLE_SUPERUSER: "Superuser",
    ROLE_CENTRE_STAFF: "Centre staff",
    ROLE_MENTOR: "Mentor",
}

_ALL = {ROLE_SUPERUSER, ROLE_CENTRE_STAFF}
_SUPER_ONLY = {ROLE_SUPERUSER}


def _icon(paths):
    return mark_safe(
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + paths + "</svg>"
    )


# key, label, roles allowed, icon, url names that belong to the item (for the active state).
# url_name=None -> "Coming soon" placeholder; shortcuts are existing pages offered on that placeholder.
MENU = [
    {
        "key": "mentees", "label": "My mentees", "roles": {ROLE_MENTOR}, "url_name": "frontend:mentor_home",
        "icon": _icon('<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.6-3.4 3.2-5.5 6.5-5.5s5.9 2.1 6.5 5.5"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8"/>'),
        "match": ["mentor_home"],
    },
    {
        "key": "dashboard", "label": "Dashboard", "roles": _ALL, "url_name": "frontend:staff_home",
        "icon": _icon('<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M10 21v-6h4v6"/>'),
        "match": ["staff_home"],
    },
    {
        "key": "athletes", "label": "Athletes", "roles": _ALL, "url_name": None,
        "icon": _icon('<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.6-3.4 3.2-5.5 6.5-5.5s5.9 2.1 6.5 5.5"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8"/><path d="M18 14.8c2 .7 3.2 2.5 3.5 5.2"/>'),
        "match": ["staff_athlete_detail", "staff_athlete_create", "staff_athlete_update", "staff_athlete_delete"],
        "blurb": "A searchable list of every athlete in your centre.",
        "shortcuts": [("Create an athlete", "frontend:staff_athlete_create"), ("Open the dashboard", "frontend:staff_home")],
    },
    {
        "key": "sessions", "label": "Sessions", "roles": _ALL, "url_name": None,
        "icon": _icon('<rect x="3" y="4.5" width="18" height="16" rx="2"/><path d="M3 9.5h18"/><path d="M8 2.5v4"/><path d="M16 2.5v4"/>'),
        "match": ["assessment_create", "assessment_mark_complete"],
        "blurb": "All assessment sessions with filters by status, athlete and date.",
        "shortcuts": [("Book an assessment", "frontend:assessment_create"), ("Open the dashboard", "frontend:staff_home")],
    },
    {
        "key": "capture", "label": "Capture", "roles": _ALL, "url_name": None,
        "icon": _icon('<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/>'),
        "match": ["assessment_capture"],
        "blurb": "A queue of completed assessments that are waiting for their metrics.",
        "shortcuts": [("Open the dashboard", "frontend:staff_home")],
    },
    {
        "key": "review", "label": "Review & Publish", "roles": _ALL, "url_name": None,
        "icon": _icon('<circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16.5 9.5"/>'),
        "match": ["assessment_publish", "assessment_results"],
        "blurb": "A queue of captured assessments ready to be reviewed and published.",
        "shortcuts": [("Open the dashboard", "frontend:staff_home")],
    },
    {
        "key": "enquiries", "label": "Enquiries", "roles": _ALL, "url_name": None,
        "icon": _icon('<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>'),
        "match": [],
        "blurb": "Enquiries from the website and the mobile app, with follow-up status.",
        "shortcuts": [("Open the dashboard", "frontend:staff_home")],
    },
    {
        "key": "reports", "label": "Reports", "roles": _SUPER_ONLY, "url_name": None,
        "icon": _icon('<path d="M4 20V10"/><path d="M10 20V4"/><path d="M16 20v-8"/><path d="M22 20H2"/>'),
        "match": [],
        "blurb": "Centre and programme reports.",
        "shortcuts": [("Open the dashboard", "frontend:staff_home")],
    },
    {
        "key": "settings", "label": "Settings", "roles": _SUPER_ONLY, "url_name": None,
        "icon": _icon('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/>'),
        "match": [],
        "blurb": "Users, roles, centres, programmes and KPI configuration.",
        "shortcuts": [("Open the dashboard", "frontend:staff_home")],
    },
]

# Keys shown in the mobile bottom tab bar (the rest go into the "More" sheet).
TAB_KEYS = ["mentees", "dashboard", "athletes", "capture"]
MORE_ICON = _icon('<circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="19" cy="12" r="1.6"/>')


def portal_role(user):
    """The portal role of a user, or None if they have no portal access."""
    if not getattr(user, "is_authenticated", False):
        return None
    if user.is_superuser:
        return ROLE_SUPERUSER
    profile = getattr(user, "staff_profile", None)
    if profile is not None and profile.is_active:
        return ROLE_CENTRE_STAFF
    if user.groups.filter(name="Mentor").exists() or user.mentor_assignments.filter(is_active=True).exists():
        return ROLE_MENTOR
    return None


def menu_item(key):
    return next((item for item in MENU if item["key"] == key), None)


def can_see(user, key):
    item = menu_item(key)
    role = portal_role(user)
    return bool(item and role and role in item["roles"])


def menu_for(user):
    role = portal_role(user)
    return [item for item in MENU if role and role in item["roles"]]


def _item_url(item):
    if item["url_name"]:
        return reverse(item["url_name"])
    return reverse("frontend:portal_coming_soon", args=[item["key"]])


def _centres_for(user):
    """Centres the user can work in. Staff have exactly one today; a switcher is shown only for more than one."""
    if user.is_superuser:
        return []  # sees "All centres"; no switcher, so no query
    profile = getattr(user, "staff_profile", None)
    return [profile.center] if profile is not None else []


def portal(request):
    """Template context for the portal shell (sidebar, tab bar, user menu, credentials modal)."""
    user = getattr(request, "user", None)
    role = portal_role(user)
    if role is None:
        return {"error_base_template": "frontend/base.html"}

    match = getattr(request, "resolver_match", None)
    url_name = match.url_name if match else ""
    slug = (match.kwargs.get("slug") if match else None) or ""

    items = []
    for item in menu_for(user):
        active = url_name in item["match"] or (url_name == "portal_coming_soon" and slug == item["key"])
        items.append({
            "key": item["key"], "label": item["label"], "icon": item["icon"], "url": _item_url(item),
            "active": active, "coming_soon": item["url_name"] is None,
        })

    by_key = {i["key"]: i for i in items}
    tabs = [by_key[k] for k in TAB_KEYS if k in by_key]
    more = [i for i in items if i["key"] not in TAB_KEYS]

    centres = _centres_for(user)
    profile = getattr(user, "staff_profile", None)
    if user.is_superuser:
        centre_label = "All centres"
    else:
        centre_label = str(profile.center) if profile is not None else ""
    name = user.get_full_name() or user.get_username()

    ctx = {
        "error_base_template": "portal/base.html",
        "portal_menu": items,
        "portal_tabs": tabs,
        "portal_more": more,
        "portal_more_icon": MORE_ICON,
        "portal_more_active": any(i["active"] for i in more),
        "portal_user_name": name,
        "portal_user_initials": "".join(p[0] for p in name.replace(".", " ").split()[:2]).upper() or "?",
        "portal_role_label": ROLE_LABELS.get(role, role),
        "portal_centre_label": centre_label,
        "portal_scope_all": bool(user.is_superuser),
        "portal_centre_switcher": len(centres) > 1 and not user.is_superuser,
        "portal_centres": centres,
    }
    # One-time credentials of a freshly created athlete login (set by the create view). Only consumed on
    # staff pages, so an error page or the landing page can never swallow them.
    if hasattr(request, "session") and request.path.startswith("/staff/"):
        ctx["portal_credentials"] = request.session.pop("portal_new_credentials", None)
    return ctx
