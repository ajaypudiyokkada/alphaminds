# AlphaMinds — staff/admin UI audit (read-only)

Scope: `main` at `6426ce1`. Nothing in the code or the real database was changed.

**How the screenshots were taken.** The real database was not touched and no real password was reset. I built a **throw-away SQLite copy** in `%TEMP%` from `backend/backup/mysql_dump.json`, set test passwords **in that copy only**, and ran a second dev server on `127.0.0.1:8012`. In the copy I also flipped two completed sessions to *booked* (one past-dated, one future-dated), because the dump has none. Logins used: the centre staff user, the superuser, and anonymous. Headless Edge, full-page, **1440px and 420px**.

Files: `backend/design/screenshots/admin/<screen>-<width>.png` (84 files, 42 screens × 2 widths). That folder is gitignored, as before. They contain real-looking athlete data from the dump, so they are not committed.

---

## 1. Screen inventory

### 1a. Custom staff web UI (server-rendered Django + Tailwind CDN + HTMX)
Access for all rows: active `StaffProfile` (see `RBAC_AUDIT.md`), data scoped to the staff member's single centre. Landing after login: `/dashboard/` → `/staff/home/`.

| Screen | URL | Template | Purpose | Main actions |
|---|---|---|---|---|
| Staff dashboard | `/staff/home/` (via `/dashboard/`) | `staff_home.html` | Overview of the centre | Header buttons **Create Athlete**, **Book Assessment**; 4 counters (Athletes / Booked / "Draft" / Published); **Recent Sessions** (latest 8) with a per-row action; **Quick Access** (first 10 athletes) → athlete |
| Athlete profile | `/staff/athletes/<id>/` | `staff_athlete_detail.html` | Athlete details + **all** sessions | Edit, Book Assessment, Delete; per session: Mark Complete / Capture Metrics / Publish / View Published |
| Create athlete | `/staff/athletes/create/` | `staff_athlete_form.html` | Onboard an athlete, auto-creates their login | Submit; the one-time temporary password appears in a flash message |
| Edit athlete | `/staff/athletes/<id>/edit/` | same | Edit details | Submit / Cancel |
| Delete athlete | `/staff/athletes/<id>/delete/` | `staff_athlete_confirm_delete.html` | Confirm soft-delete (`is_active=False`) | Confirm Delete / Cancel |
| Book assessment | `/staff/assessments/create/` (`?athlete=<id>` pre-selects) | `assessment_book.html` + 2 HTMX partials | Create a *booked* session: athlete → domain → framework → protocol → enrollment → date/time → notes | Book Session / Cancel |
| Mark complete | `/staff/assessments/<id>/mark-complete/` | `assessment_mark_complete.html` | Booked → completed (only on/after the scheduled time) | Mark as Complete (+ optional notes) / Cancel |
| Capture metrics | `/staff/assessments/<id>/capture/` | `assessment_capture.html` | Enter metric values for a completed/published session | Save Metrics / Cancel |
| Publish | `/staff/assessments/<id>/publish/` | `assessment_publish.html` | Completed (with metrics) → published, visible to the athlete | Publish Now / Go Back |
| HTMX partials | `/staff/assessments/athlete-enrollments/`, `/domain-framework-protocol/` | `partials/*` | Dependent dropdowns on the booking form | – |

### 1b. Other web screens (not staff, for context)
Public landing, `/contact/` enquiry page (+ modal partials), `/privacy/`, `/terms/`; **login** `/accounts/login/`; password reset (`/accounts/password_reset/…`, rendered with Django admin templates, **not linked from the login page**); athlete screens `/athlete/home/` and `/athlete/session/<id>/` (athlete group only).

### 1c. Only available in Django admin (`/admin/`, superuser)
| Area | Admin pages |
|---|---|
| Users & roles | Users, Groups, **Staff profiles** (the only way to give someone staff access or a centre) |
| Centres | Centers |
| Athletes (full CRUD, all centres) | Athletes, Athlete centers, Athlete enrollments, Athlete sports |
| Assessments (all centres) | Assessment sessions, Assessment metric values |
| KPI configuration | KPI domains, frameworks, protocols, Metric definitions |
| Programs | Programs, Program templates, Program sessions |
| Reference data | Sports, Personality types, Athlete personality profiles |
| **Leads / enquiries** | Lead inquiries (the only place enquiries from the website and the app can be read) |
| Auth plumbing | Token blacklist (Blacklisted / Outstanding tokens) |

No staff-facing UI exists for: users/staff management, centres, KPI/protocol configuration, programs, leads, reports, an athlete list/search, or a session list.

### 1d. Screenshot index
| Screen | Files (`-1440.png`, `-420.png`) | Role |
|---|---|---|
| Login, login error, password reset, staff URL when logged out | `login`, `login-error`, `password-reset`, `staff-home-anon-redirect` | anonymous |
| Dashboard | `staff-home` | staff |
| Athlete | `athlete-detail`, `athlete-create`, `athlete-create-errors`, `athlete-edit`, `athlete-delete-confirm` | staff |
| Booking | `booking`, `booking-filled` | staff |
| Session workflow | `mark-complete-booked-past`, `mark-complete-booked-future`, `capture`, `capture-booked-rejected`, `capture-published`, `publish`, `publish-published-session` | staff |
| Dead-end checks | `view-published-as-staff`, `athlete-home-as-staff` | staff |
| Public | `contact-page` | staff |
| Superuser landing/blocked | `dashboard-as-superuser`, `staff-home-as-superuser` | superuser |
| Django admin | `django-admin-index`, `-users`, `-groups`, `-staffprofiles`, `-centers`, `-athletes`, `-athlete-change`, `-enrollments`, `-sessions`, `-session-change`, `-leads`, `-kpi-domains`, `-kpi-protocols`, `-metrics`, `-program-templates`, `-programs`, `-sports`, `-personality` | superuser |

---

## 2. Navigation today

**Chrome.** One global header (`base.html`): logo → **public landing page** (not the dashboard), a **Dashboard** button (→ `role_router`), and **Logout** (POST). No menu, no breadcrumbs, no username/role/centre indicator, no active-state. Every sub-screen has a single text link at the top: "← Back to staff dashboard" or "← Back to athlete".

**Flow.**
```
Login → /dashboard/ → Staff dashboard
  ├─ Create Athlete → form → (back to dashboard)
  ├─ Book Assessment → form → (back to dashboard)
  ├─ Quick Access (first 10 athletes) → Athlete profile
  │     ├─ Edit → form → (back to profile)
  │     ├─ Delete → confirm → (back to dashboard)
  │     ├─ Book Assessment (pre-selected athlete)
  │     └─ per session:  booked → Mark Complete → (profile)
  │                      completed → Capture Metrics / Publish
  │                      published → "View Published"
  └─ Recent Sessions (latest 8) → Capture / Publish / Edit / View Athlete
```

**Dead ends and broken routes** (all reproduced in the screenshots):
1. **Dashboard "Capture" on a booked session** goes to the capture view, which refuses booked sessions and bounces to the athlete page with the flash "Capture is available only after the assessment is completed." The correct next step is *Mark Complete*, which the dashboard never offers (`capture-booked-rejected`).
2. **Athlete profile → "View Published"** links to the **athlete-only** page. A logged-in staff user is redirected to the **login page** (`?next=/athlete/session/…`) with no explanation (`view-published-as-staff`). `/athlete/home/` behaves the same.
3. **Dashboard "Publish" on a completed session without metrics** (it is offered for every completed session) bounces with "Only completed assessments with captured metrics can be published." The dashboard has the data to avoid this (`ready_to_publish` is built in the view but never used).
4. **Superuser:** login lands on the **Django admin**; `/staff/home/` is a bare, unstyled **403 Forbidden** (`staff-home-as-superuser`). There is no link between the admin and the staff UI other than "View site" (the public landing page).
5. **No athlete list and no session list.** The dashboard shows only the **first 10 athletes** and **latest 8 sessions**, with no search or paging, so athlete #11 and any older booked session cannot be reached from the UI.
6. **Mark Complete before the scheduled time** returns to the dashboard with a flash, no way to see when it becomes available (`mark-complete-booked-future`).
7. Login page has **no "Forgot password" link**; users without a role are sent to the Django admin login.
8. "Go Back" on the publish page goes to **Capture**, not to the athlete (inconsistent with the other "Back" links).
9. After **Delete** the only trace is the athlete disappearing; there is no way to see or restore deactivated athletes.

---

## 3. UI problems

### Visual / style
- **"Create Athlete" button on the dashboard is invisible**: `bg-white` + `text-white`. It is a blank white pill at both widths (`staff-home`).
- **Status badges** are identical outlined pills showing the raw status (booked / completed / published). No colour coding or icons.
- **"Draft" counter actually counts *completed* sessions** (the view's own comment says so). A completed session is not a draft; the number (31) reads as "unsaved work".
- Counters are not clickable and have no filtering; Published and Draft sit next to each other with no explanation of the flow.
- Button hierarchy is inconsistent: gradient, green, white, outlined and red are all used for similar weight actions; the link-style "Book new", "Add athlete", "Open" duplicate the header buttons.
- Hover states use `hover:bg-am-cyan` on gradient buttons, which does not visibly change them (the gradient is a background image).
- **Three visual systems**: the Tailwind staff UI, the Django admin dark theme (different header, density, typography) and the marketing landing page. Password-reset pages and the 403 page are a fourth (admin look / plain browser default).
- Admin labels are auto-generated: "Lead inquirys", "Kpi domains", "Kpi protocols".

### Feedback / messages
- **One flash style for everything.** Success, error and warning messages all use the same neutral box (no colour, icon or dismiss), width `max-w-5xl` while pages use `max-w-3xl` to `7xl`.
- **No confirmation** after booking, mark complete, athlete update or athlete delete (they just redirect). Only publish, capture, create-athlete and some errors show a message.
- The **temporary athlete password** is shown once inside an ordinary flash message: not highlighted, not copyable as a block, easy to miss, gone on the next page.
- **"Delete Athlete" actually deactivates** (the confirm page says so, the button labels do not).
- Form errors are inline per field only: no summary at the top, **required fields are not marked** (`athlete-create-errors`).
- **Capture shows empty fields even for sessions that already have saved metrics** (e.g. session with 8 values, `capture`). On save the view **deletes all existing values and re-creates only the non-blank ones**, so opening "Edit" and saving, or saving a partly-filled form, **silently wipes data**. This also applies to *published* sessions (`capture-published`), whose changes go live to the athlete without any warning.
- No loading indicator for the HTMX dropdown swaps on the booking form.

### Empty states
- Dashed empty boxes exist for sessions, athletes and an athlete's sessions ✓, but none offer a next action (e.g. "Book the first assessment").
- A protocol with no metric definitions would render an empty capture form with a Save button.
- The dashboard does not say **which centre** it is showing ("No athletes found for this center").

### Forms / mobile (420px)
- No horizontal overflow on any staff page (`scrollWidth = 420`); the bare 403 page is the exception (980px).
- **Capture**: no units, ranges, data-type hints or previous value; long forms have no sticky Save; every field is its own card (about 8 fields = a long scroll).
- **Date of birth** is a plain text box with no date picker or format hint (it must be typed as `YYYY-MM-DD`); **dominant hand** is free text, not a choice; phone is not `type=tel`.
- **Booking**: the enrollment dropdown text is cut off at 420px ("Tennis • AlphaMind-IN-KA-BLR-Kogilu-Nex…"); read-only Center/Sport fields take two full rows; "Assessed on" shows a browser-specific `dd-mm-yyyy --:--` control.
- **Athlete profile** lists **every** session unpaginated: 33 sessions = an **8,300px** page at 420px; the three header action buttons wrap and stack.
- Dashboard at 420px: the four counters stack to ~400px of height before any content.
- Labels are plain `<label>` elements **without `for`** on the athlete form (11 controls), booking (3) and capture (8), so tapping a label does not focus its field, and screen readers get no names. (Counted programmatically.)
- The login page styles its inputs from JavaScript after load (brief unstyled flash).

### Performance
- **Every page loads Tailwind from `cdn.tailwindcss.com` (the in-browser JIT build) and HTMX from `unpkg.com`.** Two third-party hosts per page, the CSS is generated in the browser at runtime (flash of unstyled content, extra CPU on phones), and the app breaks if either CDN is blocked or offline. Tailwind itself flags this build as not for production. It also conflicts with any future strict CSP.
- Server-side page times in the dev copy are fast (about 200–400 ms), so the cost is mostly front-end (CDN + runtime Tailwind) and **unbounded lists** (athlete profile renders all sessions; admin session/metric lists reach ~8,000–9,800px at 420px).
- No pagination, search or filters anywhere in the custom UI.

### Django admin (what superusers use for everything else)
- Dense, desktop-first tables: at 420px the session, KPI protocol and metric pages are 8,000–9,800px tall with 150–300 sub-40px tap targets.
- Change forms for athletes and sessions have 26 and 61 unlabeled controls at 420px (inline editors), hard to use on a phone.
- It is the only UI for users/roles, centres, KPIs, programs and leads, and it is not centre-scoped.

### Dead code worth knowing about
- `assessment_session_create.html` and the `protocol_metric_partial` endpoint/partial are not used by any screen (the live booking page is `assessment_book.html`).
- `home.html` (legacy landing) is unrouted. `staff_home_view` builds `pending_assessments`, `ready_to_complete`, `ready_to_capture`, `ready_to_publish` that the template never uses.

---

## 4. Summary for the redesign

**Keep:** the workflow itself (book → complete → capture → publish), centre scoping, the existing dark brand styling, soft-delete semantics, HTMX for dependent dropdowns.

**Fix first (cheap, high impact):**
1. The invisible "Create Athlete" button; rename "Draft"; correct the booked-session "Capture" action to "Mark Complete"; fix the "View Published" link for staff; stop offering Publish for sessions with no metrics.
2. Capture: prefill existing values, warn before editing a published session, and stop delete-then-recreate.
3. Self-host Tailwind (build step) and HTMX.

**Structural gaps for the portal:** a persistent navigation shell (sidebar/top menu with role-aware items, user + centre indicator), athlete list and session list pages with search/filter/pagination, a leads inbox, user/staff management, centre/KPI/program management outside the Django admin, coloured status badges, typed flash messages with consistent success feedback, labelled and mobile-friendly forms, and styled 403/404 pages.
