# AlphaMinds — roles & permissions audit (read-only)

Scope: `backend/` on `main` at `6426ce1`, plus the LC Ops repo at `d:\development\lc_ops` for comparison.
Nothing was changed. The user/role counts come from read-only queries against the **local development database** (production data is the same dump, loaded at deploy). No personal data is listed.

---

## 1. Users & roles

### User model
- **Default `django.contrib.auth.User`.** No `AUTH_USER_MODEL` override, no custom manager, no `AbstractUser` subclass.
- Role-bearing profile models (both `OneToOne` to `User`, both extend `TimeStampedActiveModel` = `created_at`, `updated_at`, `is_active`):

| Model | Link | Notes |
|---|---|---|
| `athletes.Athlete` | `user` → `User`, `related_name="athlete_profile"`, nullable, `SET_NULL` | `Athlete.save()` auto-creates the login (random 12-char password, shown once to staff) and adds it to group **Athlete**. |
| `orgs.StaffProfile` | `user` → `User`, `related_name="staff_profile"`, `CASCADE`; `center` → `Center` (**required**, `PROTECT`); `role` = free-text `CharField(50)` | `role` is **never read anywhere in code** (only printed in `__str__`). Currently holds one value, `manager`. |

There is no Coach, Manager or Admin model. `orgs.Center` is the tenant boundary.

### How a "role" is represented — four overlapping mechanisms
1. **Django Groups** `Athlete` and `Staff` (names hard-coded in `frontend/views.py`; `Athlete` is created by `athletes/models.py`; `Staff` exists only in the DB). Both groups have **0 permissions** attached.
2. **Profile existence**: `user.athlete_profile` / `user.staff_profile` (+ `staff_profile.is_active`).
3. **`is_superuser`** (accepted by `user_is_staff_role`) and **`is_staff`** (only matters for `/admin/`).
4. `StaffProfile.role` text — unused.

Which mechanism each part of the system trusts:

| Layer | Athlete check | Staff check |
|---|---|---|
| Web athlete views | group `Athlete` **and** `athlete_profile` | – |
| Web `staff_home`, `protocol_metric_partial` | – | group `Staff` or superuser |
| All other web staff views | – | `staff_profile` exists and is active (group ignored) |
| `/dashboard/` router | `athlete_profile` | `staff_profile.is_active`; everyone else → `admin:index` |
| Mobile API | `athlete_profile` | – (no staff API) |

### Roles that exist today (dev DB; production loads the same data)
| Role | Users |
|---|---|
| Total users (all active) | 4 |
| Superuser | 1 |
| `is_staff` (can open `/admin/`) | 2 (includes the superuser) |
| Group `Athlete` | 2 (**1 has no `athlete_profile`**) |
| Group `Staff` | 1 |
| Has `athlete_profile` | 1 |
| Has `staff_profile` | 1 (role text `manager`, 1 centre) |
| Users with both profiles / with no role at all | 0 / 0 |
| Per-user Django permissions / group permissions | 0 / 0 |
| Athletes inactive but with an active login | 0 |

So in practice there are three real roles — **superuser, centre staff, athlete** — with no finer staff roles.

---

## 2. Permissions

### Where access is checked
- **Function decorators** `@login_required`, `@user_passes_test(...)`, and a custom `@staff_view_required` (`frontend/views.py:41`). No class-based views, no mixins, no `permission_required`, no custom middleware, no Django model permissions in use.
- **Helpers for object scoping**: `_get_staff_center`, `_staff_athlete_qs`, `_staff_session_qs` (filter by the staff member's single centre).
- **DRF**: global default `IsAuthenticated` (`settings.py`); every API view also declares `permission_classes` explicitly. No custom permission classes.
- **Templates**: only `request.user.is_authenticated` in `base.html`. No permission checks in templates (nothing to bypass, but no role-based menus either).

### Web URL table
| URL | Who can access | Enforced by |
|---|---|---|
| `/`, `/privacy/`, `/terms/`, `/contact/`, `/contact/form/`, `/contact/close/` | Anyone | none (public) |
| `/contact/submit/` (POST) | Anyone | CSRF only; **no rate limit** |
| `/dashboard/` | Any logged-in user | `login_required`; redirects by profile |
| `/athlete/home/` | Group `Athlete` | `login_required` + `user_passes_test`; data from `request.user.athlete_profile` |
| `/athlete/session/<id>/` | Group `Athlete` | same, **plus object rule**: `athlete=own`, `is_active`; metrics only shown when status = `published` |
| `/staff/home/` | Group `Staff` or superuser, **and** an active `staff_profile` (superuser without a profile gets 403) | `user_passes_test` + `_get_staff_center` |
| `/staff/athletes/create/` | Active `staff_profile` | `staff_view_required`; new athlete is enrolled in the staff member's centre |
| `/staff/athletes/<id>/` · `/edit/` · `/delete/` | Active `staff_profile` | `staff_view_required` + **object rule**: athlete needs an active enrollment at the staff member's centre (else 404). Delete = soft delete (POST). |
| `/staff/assessments/create/` | Active `staff_profile` | `staff_view_required`; athlete/enrollment dropdowns limited to the centre |
| `/staff/assessments/<id>/capture/` · `/publish/` · `/mark-complete/` | Active `staff_profile` | `staff_view_required` + **object rule** `session.center = staff centre` (404 otherwise); status-flow rules |
| `/staff/assessments/athlete-enrollments/` (HTMX) | Active `staff_profile` | `staff_view_required`, centre-filtered |
| `/staff/assessments/domain-framework-protocol/` (HTMX) | Active `staff_profile` | `staff_view_required`; global KPI reference data (not centre-scoped, acceptable) |
| `/staff/assessments/protocol-metrics/` (HTMX) | Group `Staff` or superuser | `user_passes_test` only; global KPI reference data |
| `/admin/*` | `is_staff` (+ Django model perms; superuser = everything) | Django admin |
| `/accounts/login/ logout/ password_reset/ …` | Anyone | `django.contrib.auth.urls` |
| `/api/v1/schema/`, `/api/v1/docs/` | Anyone, **only when `DEBUG=True`** | settings |

### API table (`/api/v1/`)
| Endpoint | Who | Enforced by |
|---|---|---|
| `POST auth/login/` | Anyone | `AllowAny`; **works for any active user (staff too), no throttling** |
| `POST auth/refresh/` | Holder of a refresh token | simplejwt |
| `POST auth/logout/` | Holder of a refresh token | `AllowAny`; blacklists the refresh token |
| `POST auth/forgot-password/` | Anyone | `AllowAny`; non-enumerating response |
| `GET athlete/me/`, `athlete/dashboard/`, `athlete/sessions/`, `athlete/sessions/<id>/` | Athletes only | `IsAuthenticated` **+** `athlete_profile` lookup in the view (a user without one gets **404, not 403**). Data is filtered to `athlete=own` and `visible_to_athlete()` (`is_active`, status in the athlete-visible set). |
| `POST leads/` | Anyone | `AllowAny`; no CSRF (JWT-only auth), **no throttling** |

### Object-level rules that exist
- Staff are scoped to **one centre** (`StaffProfile.center`) for athletes, enrollments and sessions.
- Athletes see only their own sessions, and only those in a visible status (web and API).
- Assessment session creation is validated against the centre-limited enrollment queryset, and the form derives athlete, centre and sport from the enrollment.

### Gaps (access control)
- **No staff sub-roles.** Every active staff member in a centre can create/edit/deactivate athletes, book, capture, mark complete and publish. There is no read-only, capture-only or approver role, and no separation of duties for publishing.
- **Inconsistent role source** (group vs profile vs superuser), see section 1. A superuser has no web staff UI (403 on `/staff/home/`); a user in group `Staff` without a profile is 403; one `Athlete`-group user has no profile (dead account on the web).
- **Single centre only.** `StaffProfile` is one-to-one with one centre. There are no multi-centre staff, no organisation-wide admin, and no way to see leads or reports across centres except the Django admin.
- **Not fully traced:** in `assessment_session_create_view` the `center` form field is not queryset-limited. It is overridden by the chosen enrollment (which is centre-limited) whenever an enrollment is submitted. If an enrollment can be omitted, a posted centre id could be used. Needs a test before the portal relies on it.
- `/admin/` model admins are not centre-scoped. Safe today only because the one non-superuser `is_staff` user has zero permissions; granting admin perms to centre staff would expose all centres.
- `role_router_view` sends users with no profile to `admin:index`, a dead end for non-`is_staff` users.
- Soft-deleted athletes (`is_active=False`) keep a working login: neither the API nor the athlete web views check `athlete.is_active`, and the linked `User` is not deactivated.
- No throttling/lockout anywhere (web login, API login, lead endpoints).
- Checks are in decorators/queries, never in templates only. No UI-only checks were found.

---

## 3. Existing admin / staff UI

### Django admin (`/admin/`, superuser)
Registers every model: Athletes (+ sports, centres, enrollments), Assessment sessions and metric values, KPI domains/frameworks/protocols/metric definitions, Centres, Staff profiles, Personality types/profiles, Programs/templates/sessions, Sports, **Lead inquiries**, and the default Users/Groups. It is currently the **only** place to manage users, groups, staff profiles, KPI configuration, programs and leads. Branded with `templates/admin/base_site.html`.

### Custom staff web UI (`frontend` templates, centre-scoped)
| Screen | Purpose |
|---|---|
| Staff home (`staff_home.html`) | Centre athletes list and assessment sessions |
| Athlete create / edit / delete (`staff_athlete_form`, `…_confirm_delete`) | Onboard an athlete, create their login, soft-delete |
| Athlete detail (`staff_athlete_detail`) | Profile and session history |
| Assessment book (`assessment_book`) | Book a session (athlete → enrollment → domain → framework → protocol, HTMX partials) |
| Mark complete / capture / publish (`assessment_mark_complete`, `assessment_capture`, `assessment_publish`) | Session lifecycle: booked → completed → metrics captured → published |

Not covered by any custom UI: leads, KPI/protocol configuration, programs, centres, staff/user management, reports, audit.

### Athlete UI
- Web: `athlete_home` (domain cards, recent sessions, personality) and `athlete_session_detail`.
- Mobile app: only the four `athlete/*` endpoints above, plus login, refresh, logout, forgot-password and the public lead form. Athlete-only is enforced by `athlete_profile` presence and own-data querysets, not by a role check (non-athletes get 404).

---

## 4. Auth

- **Web login:** Django `LoginView` at `/accounts/login/` (template `registration/login.html`), session cookie, `LOGIN_REDIRECT_URL=/dashboard/`, logout → `/`. Session lifetime is the Django default (**2 weeks, no idle timeout**). Cookies are `Secure` when `DEBUG=False`.
- **Mobile/API login:** `POST /api/v1/auth/login/` → simplejwt access and refresh tokens. Access lifetime `JWT_ACCESS_LIFETIME_MINUTES` (default 60; the local dev `.env` is temporarily 1), refresh `JWT_REFRESH_LIFETIME_DAYS` (default 7), rotation and blacklist-after-rotation on, logout blacklists the refresh token.
- **Password reset:** web via `django.contrib.auth.urls` (uses Django admin's built-in templates); API `forgot-password` (non-enumerating). **Email backend is `console`**, so no reset mail is actually delivered in production until SMTP is configured.
- **Passwords:** the four default Django validators. Athlete temporary passwords are random 12-char, shown once in a flash message; there is **no forced change on first login**.
- **Audit/activity tracking: none.** No audit model, no `created_by`/`updated_by`, no history package. Only `created_at`/`updated_at`. Status changes (complete/publish) record no actor or time. Django admin keeps its own `LogEntry` for admin edits only. Re-capturing metrics **hard-deletes** the previous `AssessmentMetricValue` rows (allowed even after publish), leaving no history.

---

## 5. LC Ops comparison (path used: `d:\development\lc_ops`)

| Aspect | LC Ops | AlphaMinds today |
|---|---|---|
| User model | Custom `accounts.User(AbstractUser)` with `role` CharField | Default `User` + two profile models + groups |
| Roles | One field, 5 values: `agent`, `backoffice`, `bo_admin`, `admin`, `management` (read-only) | Groups `Athlete`/`Staff`, profile presence, superuser; free-text `StaffProfile.role` unused |
| Backend checks | Small `BasePermission` classes (`IsInventoryManager`, `IsSuperAdmin`, `IsAgentPermission`, `IsBackOfficePermission`, `IsSystemConfigManager`), method-aware (the read-only role passes `SAFE_METHODS` only); `get_permissions()` picks per method | Decorators with ad-hoc role checks |
| Scoping | `get_queryset()` by role (agent sees own; others all) | By single centre via helpers |
| Role menus / UI | `Layout.jsx` nav items carry `roles: [...]` filtered by `user.role`; `PrivateRoute roles={...}` mirrors it. Server enforces independently | One staff home; no role-based menu |
| Queues | "Backend Operations Queue" page for `backoffice`/`bo_admin`/`admin`/`management` | n/a (could map to "assessments awaiting capture/publish") |
| Escalation rules | `bo_admin` may only create/edit/delete `agent`; only `admin` creates other roles | none |
| Forced password change | `must_change_password` flag + `ForcePasswordChangeMiddleware` (blocks API and admin until changed, resolves JWT by hand) | none |
| Audit | `AuditLog(transaction, actor, action, note, timestamp)`, written from 13 call sites, plus structured `logger.info(extra={event, created_by…})` | none |
| Auth | JWT, 60 min / 7 days, rotation | Same simplejwt settings |

**Reusable here**
1. A single, explicit role source with the permission-class pattern. Adapted to Django views, that means one `role` helper plus a `role_required(*roles)` decorator/mixin, with method-aware read-only handling.
2. A central role → menu/route map (`roles` list per item) rendered from one definition on the server.
3. Role-scoped querysets plus an escalation rule ("who may create which role").
4. `must_change_password` + middleware for generated athlete/staff passwords.
5. An audit table written on every state change (complete, publish, capture, create/delete athlete, user changes).

**Not directly reusable:** LC Ops' UI is a React SPA over DRF; the AlphaMinds staff UI is server-rendered Django + HTMX, so the permission classes translate to decorators/mixins, not DRF classes. Also, LC Ops has no tenant/centre dimension; AlphaMinds does, so scoping needs role **and** centre.

---

## 6. Summary

### Current state
- Default Django `User`; roles are an informal mix of **Groups** (`Athlete`, `Staff`), **profile presence** (`athlete_profile`, `staff_profile`) and **superuser**. There is no single source of truth.
- Real roles in use: superuser (1), centre staff (1, role text `manager`), athlete (1 profile, 2 in the group). `StaffProfile.role` exists but is not used by any code.
- Staff access is **centre-scoped** (one centre per staff user) and enforced in views/queries, not in templates; athletes are limited to their own published data, on web and API.
- All staff in a centre have identical powers (create, edit, deactivate athletes; book, capture, publish).
- The custom staff UI covers athletes and the assessment lifecycle only. Users, KPI config, programs, centres and **leads** exist only in the Django admin (superuser).
- Auth: session login for web, simplejwt for the app (60 min / 7 d, rotation + blacklist). No throttling, no forced password change, reset email is console-only.
- No audit trail of who changed what, and metric re-capture hard-deletes old values.

### Risks / gaps
| Rank | Gap |
|---|---|
| **High** | No staff sub-roles or separation of duties (anyone in a centre can publish results athletes see, delete athletes, edit data) |
| **High** | No audit log (publish/complete/capture/delete have no actor; metric values hard-deleted on re-capture, even after publish) |
| **High** | Role identity split across groups/profiles/superuser: easy to create users that half-work (superuser 403 on staff UI, group without profile, profile without group) |
| **High** | No login/lead throttling or lockout (web + API) |
| **Medium** | Single-centre model: no multi-centre or org-wide roles, so no cross-centre admin/reporting/leads UI |
| **Medium** | Deactivated athletes keep logging in (API and web ignore `Athlete.is_active`; the `User` is not disabled) |
| **Medium** | No forced password change for generated passwords; temp password shown in a flash message; password-reset email not deliverable (console backend) |
| **Medium** | `/admin/` is not centre-scoped, so it can never be handed to centre staff as-is |
| **Medium** | `center` on the booking form is not provably centre-limited when no enrollment is submitted (needs a test) |
| **Low** | `role_router` dead-end for role-less users; staff JWT login allowed (endpoints then 404); 2-week session with no idle timeout; one `Athlete`-group user with no profile |

### What needs to change for a role-based admin portal
1. **Pick one role source of truth.** Either a `role` on `StaffProfile` (choices, e.g. `centre_admin`, `coach/assessor`, `reviewer/publisher`, `read_only`, plus an org-level `super_admin`), or Groups. Make every check go through one helper (`user_role(user)` / `role_required(...)`), and retire the ad-hoc group/profile/superuser mix. Migrate the 1 staff user (`manager`) and fix the stray group member.
2. **Define the permission matrix** (role × action: view/create/edit/deactivate athlete, book, capture, complete, publish, manage staff, view leads, configure KPIs/programs) and enforce it with decorators/mixins plus method-aware read-only handling (LC Ops' `management` pattern). Keep object scoping by centre.
3. **Decide the tenancy model:** one centre per staff vs many-to-many (`StaffProfile` ↔ `Center`) and org-wide roles. This drives `_get_staff_center` and every queryset helper.
4. **Add an audit log** (actor, action, object, before/after or note, timestamp) written on every state change, and stop hard-deleting metric values (soft-delete or version them).
5. **Build the portal screens** missing today, with a server-side role → menu map: users & staff management (with an escalation rule on who may create which role), leads inbox, KPI/protocol and program configuration, centres, reports. Reuse the existing centre-scoped athlete/assessment screens.
6. **Auth hardening:** `must_change_password` + middleware for generated passwords, login/lead throttling or lockout, SMTP for password reset, disable the `User` when an athlete is deactivated, optional session idle timeout.
7. **Tests for the matrix:** a role × endpoint test table (and the booking-form centre case) before the portal goes live. There are currently no permission tests.
