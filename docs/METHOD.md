# The AlphaMinds Method

> **Source of truth for the methodology:** [`ALPHAMINDS_INFORMATION_REPOSITORY_v1.0.md`](ALPHAMINDS_INFORMATION_REPOSITORY_v1.0.md).
> This page describes how the code implements it. Decision **D-019** (below) is recorded here and is to be added to the
> repository in its next version.

The Elite athlete program is a cycle that repeats. This page is the reference for the cycle, the rules
that move it forward, where each piece of data lives, and how the pillar score works. The code is in
`backend/programs/` (models, `services/cycles.py`) and `backend/kpis/services/method_kpis.py`.

## 1. The cycle

| # | Stage (`ProgramCycle.stage`) | What happens |
|---|---|---|
| 1 | **Assess** (`assessing`) | As many visits as needed until every required assessment across all 5 pillars is completed. The result is the athlete's baseline. |
| 1b | **Interpretation** (`interpretation`, **Elite only**) | MTQ reports are uploaded and a coach writes the athlete summary; it must be approved before goal setting. Basic and Intermediate skip this stage. |
| 2 | **Goal setting** (`goal_setting`) | Short- and long-term SMART goals (`AthleteGoal`), plus the GROW notes on the cycle (`grow_goal`, `grow_reality`, `grow_options`, `grow_way_forward`). |
| 3 | **Program** (`planning`) | A personalised plan: focus pillars and drills, built from the goals and the baseline. |
| 4 | **Calendar** (`in_training`) | Training sessions (Develop / Apply) scheduled week by week. |
| 5 | **Re-assess** (`reassessing`) | Repeat the assessments, compare with the baseline, review the goals, start the next cycle. |

After re-assessment **and a progress review** the cycle is `completed` and the next cycle opens (Elite: at **interpretation**; other tiers: at **goal setting**). The
re-assessment of one cycle **is** the baseline of the next, so nothing is tested twice
(`ProgramCycle.baseline_source` points at the previous cycle).

**Personality assessment by tier (D-019).** Elite uses the AQR **MTQPlus** (paid, the gold standard). Basic and
Intermediate use the **16-type personality profile** as the fallback. In anything athletes read, call it
**"Personality type profile"**, not "MBTI". MTQ does **not** decide the program: the old MTQ score to program
recommendation was removed.

The number of assessment visits is never fixed. The baseline is complete when every protocol required by
the program template has a completed assessment, however many visits that takes.

## 2. Stage rules (one place: `programs/services/cycles.py`)

A cycle only moves one stage forward at a time, and only through this service (the admin actions call it;
the stage field is read-only everywhere else).

| Move to | Allowed only when |
|---|---|
| `interpretation` (Elite) | The baseline is complete. |
| `goal_setting` | Every protocol of every **non-optional** pillar in the template's `baseline_requirements` has a completed assessment, **and (Elite) the cycle's `AthleteSummary` is approved**. Non-Elite tiers go straight from `assessing`. |
| `planning` | The cycle has at least 1 **active short-term** and 1 **active long-term** goal. |
| `in_training` | The calendar has sessions (develop or apply, not cancelled). |
| `reassessing` | Only from `in_training`. |
| `completed` (`complete_cycle`) | Every protocol in the template's **`reassessment_requirements`** (not the baseline list) has been re-assessed during this cycle **and a `CycleReview` exists** (re-testing alone is never the only evidence of progress). Closes the cycle, opens the next one (Elite at `interpretation`, others at `goal_setting`) with this re-assessment as its baseline, and carries goals forward. If the review's decision is *complete the program*, the program is closed instead and no next cycle opens. |

**Re-assessment does not force a paid MTQPlus every cycle.** `ProgramTemplate.reassessment_requirements` has the same
shape and the same admin editor as the baseline list (empty means "same as the baseline"). Elite is seeded with the
baseline list but **Personality Growth optional**. If MTQ is not re-taken in a cycle, the next cycle's interpretation
uses the **latest MTQ on record** (`cycles.latest_mtq`), and a protocol in a pillar that was optional at the previous
re-assessment counts as done in the next baseline when any completed assessment of it exists. The cycle admin page shows
the date of that MTQ and whether it was taken in this cycle. A re-taken MTQ simply becomes the latest one.

`baseline_requirements` (and `reassessment_requirements`) is stored as `{pillar_slug: {"protocols": [codes], "optional": bool}}`. An **optional**
pillar (Basic personality) is still listed on the checklist but never blocks a stage.

A "completed assessment" is an `AssessmentSession` of the athlete with status `completed` or `published`
(drafts and cancelled ones do not count), linked to a `ProgramSession` of the right cycle and phase.
Cycle 1's baseline is its own `assess` visits. A later cycle's baseline is the `reassess` visits of its
`baseline_source`.

`baseline_checklist(cycle)` returns, per pillar, which required protocols are done and which are still
missing (also shown on the cycle page in the admin). `reassessment_checklist(cycle)` is the same for the
re-assessment.

### Goals at the cycle review
`review_goal(goal, status)` marks a goal achieved, revised or dropped (and stamps `reviewed_at`). When the
cycle completes, goals that are still **active** are copied into the next cycle as active, **revised** ones
as drafts for the coach to confirm. Each copy has `carried_from` set. Old rows are never changed, so the
history stays intact. Achieved and dropped goals are not carried.

## 3. Which model holds what

| Data | Model (app) | Kind |
|---|---|---|
| Pillars | `KPIDomain` (kpis): `name`, public `slug`, `display_order` | master |
| Frameworks, protocols, metrics | `KPIFramework`, `KPIProtocol`, `MetricDefinition` (kpis) | master |
| What a metric is for | `MetricDefinition.metric_kind`, `counts_in_score`, `score_weight`, `interpretation_direction` | master |
| Tier, baseline and re-assessment requirements, suggested cycle plan | `ProgramTemplate` (programs) | master |
| The athlete's long-running Elite enrolment | `Program`: athlete, enrollment, template, status, start_date, notes | transactional |
| One turn of the Method | `ProgramCycle`: number, stage, dates, focus pillars, plan notes, baseline source | transactional |
| A scheduled visit | `ProgramSession`: cycle, phase (assess / develop / apply / reassess), planned protocols | transactional |
| Measurements (raw) | `AssessmentSession` (many per visit, via `program_session`) and `AssessmentMetricValue` | event |
| MTQ report PDFs | `CycleReport`: cycle, type (assessor / coaching / development), private file; `ReportDownloadLog` | transactional |
| Athlete summary | `AthleteSummary`: one per cycle: strengths, response cycle, priorities, up to 3 growth inhibitors, action framework (Notice / Choose / Reinforce), draft or approved | transactional |
| Progress review | `CycleReview`: one per cycle: coach observations, sporting application, athlete reflection, ratings summary, decision | transactional |
| Participation format | `AthleteEnrollment.participation_format` (conventional, walk-in, travelling). Separate from the tier; no rules attached yet | master-ish |
| SMART goals | `AthleteGoal`: cycle, pillar, term, S/M/A/R/T fields, status, `carried_from` | transactional |
| Scores, trends | derived tables / services (Step 2), never stored on the raw tables | derived |

`ProgramTemplate.tier` (basic, intermediate, elite) is the identifier; `program_type` is only a duration
label. The Elite template is **AlphaMinds Elite Program**: 12-week cycles, 2 sessions a week as a starting
point (`default_cycle_plan`). `focus_pillars` is a many-to-many to the pillars (not a JSON list).

## 4. Pillars

| Order | Name | Slug |
|---|---|---|
| 1 | Personality Growth | `personality-growth` |
| 2 | Cognitive Performance | `cognitive-performance` |
| 3 | Emotional Regulation | `emotional-regulation` |
| 4 | Adaptability & Resilience | `adaptability-resilience` |
| 5 | Social Connectedness | `social-connectedness` |

The names and slugs match `core/pillars.py` (the website). The internal `KPIDomain.code` values were left
as they were (`identity-purpose`, `adapatability-flexibility`, ...) because framework and protocol codes
are built from them and the Excel importer looks them up.

## 5. Metric kinds and the scoring rule

| `metric_kind` | Meaning | Feeds the score? |
|---|---|---|
| `assessment` | A measured result (a time, an accuracy, a span) | Only if `counts_in_score` |
| `training` | Practice volume or a drill (minutes, hours, meditation sessions, eye drills, Mental HIIT) | Never |
| `application` | Coach / athlete ratings of using the skill (1 to 10), counts of community and nature sessions | Never (see Social Connectedness below) |

**Personality Growth is not scored.** It is shown as an **MTQ profile** (Elite: Overall, the 4 Cs, the 8 factors, all
STEN 1 to 10) or a **type profile** (Basic / Intermediate). All its metrics have `counts_in_score = False`.

**Progress indicator (built in a later step):** the other four pillars get a 0 to 100 *progress indicator*. It is
never called an ability score, and no single score represents the athlete. It is built from `assessment` metrics with
`counts_in_score = True` only, each weighted by `score_weight`, with lower-is-better metrics flipped.
`counts_in_score` is `False` for training and application metrics (except the two Social coach ratings above), for the whole of Personality Growth, for supporting raw values (individual
attempts, settings such as Number of PODs, Variant, Motion Type, Speed Variant), for overall values
computed from sub-scores (MTQ Overall, Vision Edge), for the type profile and for anything whose
direction or data type is unclear (FastPacedFactCheck True / False Count are pending the expert). Those are
reported by `manage.py seed_method --report`. The questions for the expert are in `docs/SME_REVIEW.md`.
`score_weight` defaults to 1 (the `importance` column holds other text in the current data, so it cannot
supply the weight yet; `low / medium / high / critical` map to 0.5 / 1 / 1.5 / 2 when it is used).

**Social Connectedness** has no tests, so it is scored from the coach's ratings: its **Coach rating** and
**Teamwork** metrics are kind `assessment` (coach-assessed) with `counts_in_score = True`; its self-rating,
notes and session counts are not scored. Every pillar can therefore have a score.

**Text values that are numbers.** 19 metrics that were stored as text (activity times, mistakes, hints, scores,
balance hold time, LEAS level and the game levels) are now integer / decimal, with their stored values moved
into `numeric_value`. A metric is converted only when every stored value parses. Three stay text because it is
unclear what they hold: N-Back Level (values like "2-Back"), Crossword Completed and Puzzles Completion.
Game **Level** metrics have a direction (higher is better) but do not count (treated as a difficulty setting).

**Application metrics** exist for every pillar (an "Application" framework and protocol with Coach rating
1 to 10, Athlete self-rating 1 to 10 and Notes). Social Connectedness also has Teamwork (coach, 1 to 10),
Community / scenario sessions (count) and Nature activities (count).

## 6. MTQPlus data

All MTQ metrics are STEN: unit `STEN`, min 1, max 10, checked when a value is captured (the capture form and
`AssessmentMetricValue.clean`). Structure: **Overall Mental Toughness**; the **4 Cs** (Control, Commitment, Challenge,
Confidence), each with a "(C score)" metric; the **8 factors** (Life Control, Emotional Control, Goal Orientation,
Achievement Orientation, Risk Orientation, Learning Orientation, Confidence in Abilities, Interpersonal Confidence).
Existing metric codes were not changed ("Control (Self)" is now "Emotional Control"). `manage.py seed_method --report`
prints the structure as stored.

## 7. Interpretation, reports and the summary (Elite)

* **Reports** (`CycleReport`): PDF only, 10 MB at most, type assessor / coaching / development. Stored under
  `PRIVATE_MEDIA_ROOT` (not static, not media: no URL exists). Read only through
  `/staff/reports/<id>/download/`, which allows superusers and staff of a centre with an active enrolment of the
  athlete; athletes get 403 and anonymous users go to the login page. Every download is written to
  `ReportDownloadLog` (who, when, IP). Files are saved under a random name.
* **Summary** (`AthleteSummary`): athletes may see it only when `status = approved`
  (`AthleteSummary.objects.visible_to_athlete()`).
* **Draft content:** the default cycle length, the baseline for pillars 2 to 5 and everything for Basic and
  Intermediate are **draft, pending SME** (`ProgramTemplate.review_status`, shown in the admin). They are never
  shown to athletes as official.

## 7b. The MTQ athlete summary (rendering and PDF)

`programs/services/mtq_summary.py` turns the 13 captured STEN scores into the summary: rules from the repository
(section 3.9) and wording from the content library `backend/programs/content/mtq_content_library_v0.2.yaml`
(`settings.MTQ_CONTENT_LIBRARY`; it moved here from `docs/` so it ships in the Docker image). The result is stored on
`AthleteSummary.content` (editable) with the score snapshot in `AthleteSummary.scores`. The wheel is generated as SVG in
Python (no chart library); icons are inline Lucide SVGs. The template is `templates/mtq/summary.html`, every dynamic
area carries a `data-slot`. The header logo and the MTQPlus / AQR logos (`core/static/branding/partners/`) are embedded
as base64; if a partner logo is missing, its text name is shown and a warning is logged. The footer disclaimer is
`fixed_text.partner_disclaimer` (D-024) and needs the assessor's name and `StaffProfile.mtq_licence_number`; a summary
cannot be approved without them. PDF: `/summaries/<id>/pdf/` renders the same HTML with headless Chromium (Playwright),
A4 landscape, one page. Athletes see approved summaries only (portal card, view and PDF); staff of the athlete's centre
and superusers can preview drafts (marked "Draft · not approved").

On screen the summary is responsive (one template, two modes): phone single column in the order header, wheel and overall,
what this means, strengths, areas to focus, cycle (four stacked cards), inhibitors, triggers, factor list, partner footer;
tablet two columns; desktop (1280px and up) close to the A4 layout. The print media rules are the fixed A4 landscape layout
and are what the PDF uses, so "Download PDF" always gives the A4 page. The toolbar (back link, Download PDF) is screen only.

## 7c. MTQ report upload, visibility and summary import

* **Upload** (`/staff/mtq/upload/`, `assessments/services/mtq_reports.py`): up to 3 AQR PDFs; the **Development report is
  required**, Assessor and Coaching are optional and can be added later to the same assessment. The report type comes from
  the header text; the 13 scores are read from the Summary page (vector markers) and must be identical across every uploaded
  report. Duplicates, non-AQR files and a name that differs from the athlete are rejected. The assessor is an in-house licensed
  assessor (licence on the staff profile) or an external one (name, organisation, licence); it is stored on the `MTQAssessment`
  and printed on the summary. The scores are also written as ordinary assessment values (5 completed sessions).
* **Visibility** (`programs/views.py: can_access_report`): the athlete sees only their own Development report; staff of the
  athlete's centre, assigned mentors and superusers see every uploaded report; other centres get 403, anonymous users go to
  login. Every download is logged. The athlete portal shows "My MTQ Development Report" beside the approved summary.
* **Mentor role** (RBAC map in `frontend/portal.py`): group "Mentor" plus `MentorAssignment` rows. A mentor lands on
  "My mentees" and can view the assigned athletes' reports and summaries. No editing, no admin access, no KPI configuration.
* **Import an existing summary** (`programs/services/summary_import.py`, the "Import an existing summary" field in the
  summary editor): .docx or text PDF are parsed by heading (Strengths, Development Opportunities / Growth Edge / Areas to
  Focus, Key Mental Training Focus Areas / Priorities, Profile / Overview / Summary, Coach's Insight; the phrases are in the
  content library under `import:`). Text that matches no section goes to the summary's coach notes, nothing is dropped. An
  image is kept as a reference beside the editor (no OCR). Scores always come from the AQR reports. `AthleteSummary.source`
  is generated, imported or mixed.
* **The summary editor is in the staff portal** (`/staff/summaries/<id>/`): generate the draft from the scores, import an
  existing summary, edit every line (overall line, strengths, areas to focus, inhibitors, triggers, cycle, the four wheel words,
  coach notes), see the consistency warnings, acknowledge them, save, approve, or set an approved summary back to draft. Staff of
  the athlete's centre and superusers edit; an assigned mentor sees the same page read-only. The Django admin page for summaries
  stays as a fallback only. Scores are never editable.
* **Imports on real files:** headings and item titles are both bold in the SME's documents, so a bold line is a section heading
  only if it names a section outside any brackets ("Emotional Regulation (Baseline Strength)" is a title; "Competitive Strengths"
  is a heading), is ALL CAPS, starts with an emoji and has no number, or is larger than the body text. Per item, the title and
  the first line go on the card; every other line (the pattern, "On the field", "Performance impact", "Athlete lens"), a second
  copy of a section, and anything before the first heading go to the coach notes. Emoji are removed (the local MySQL columns
  cannot store them).
* **Consistency check** (imported and edited drafts): a strength about a factor scoring 4 or less, a development area about a
  factor scoring 6 or more, or a factor in both lists is flagged. Approval needs the warnings acknowledged (a tick that only
  holds for the warnings as they stand).

## 7e. One MTQPlus session, a summary that never dead-ends, programme enrolment

* **One protocol, one session.** All 13 MTQ metrics live in ONE protocol, "MTQPlus" (`identity-purpose-mtq-assessment-mtqplus`),
  so an MTQPlus assessment is one session with 13 values. They used to be spread over five per-C protocols (Overall, Control,
  Commitment, Challenge, Confidence), which showed up as five sessions. The report import now writes one session. Migration
  `kpis.0007` creates the protocol and moves the metrics (codes unchanged; the old protocols stay, inactive);
  `assessments.0007` merges existing split sessions of the same athlete and day into one (values and change logs move, the
  absorbed sessions stay inactive with a note, nothing is deleted). `seed_method` does both on a fresh server after `loaddata`.
  `python manage.py list_mtq_sessions [--athlete name] [--all]` lists every athlete's MTQ sessions (run it before and after).
* **The summary belongs to the MTQ assessment**, not to a cycle. Creating a draft needs no programme; it joins the athlete's
  Elite cycle when there is one. **Approving** needs an Elite cycle at Interpretation or later (an upload is fine while the cycle
  is Assess); without one the editor offers "Start Elite programme" inline, and while the cycle is still at Assess it says the
  baseline must be finished first. An MTQ session in an active cycle is linked to an assess (or reassess) visit so it ticks the
  baseline checklist.
* **Never a dead end.** Uploading the reports redirects straight to the summary draft. Uploading the same assessment again
  (same date, same scores) reuses it and only adds missing reports. MTQ sessions do not get "Review & Publish": their flow is the
  summary. The athlete page has an MTQPlus card with the one next action: upload, create summary, continue editing, view summary
  and download PDF, add assessor/coaching report.
* **Programme enrolment from the athlete workflow** (`programs/services/enrolment.py`): the create/edit athlete form has Programme
  tier (None yet, Basic, Intermediate, Elite; draft templates are visible to superusers only), participation format and programme
  start date; saving creates athlete, enrolment, Program and cycle 1 (assessing) in one transaction. An existing athlete without an
  active programme gets "Start programme" on their page; with one they get a programme card (tier, cycle, stage, baseline
  checklist with the next-action links). The tier of an active programme cannot be changed here (contact an admin). Centre staff
  and superusers can start programmes; mentors cannot.

## 7d. Private data

Real athlete reports and the SME's summaries are never committed. `docs/assessment/`, `backend/backup/` (with the samples in
`backend/backup/mtq_samples/`), `docs/NeuralGym/` and the large zips are in `.gitignore`, and a pre-commit check
(`scripts/check_private_files.py`, run by `.githooks/pre-commit`) refuses any staged `*mtq-plus*report*.pdf` or file under a
`backup/` folder. Enable it once per clone: `git config core.hooksPath .githooks`.

## 8. Decisions

| ID | Decision |
|---|---|
| D-019 | Personality assessment by tier: Elite = AQR MTQPlus; Basic and Intermediate = 16-type personality profile (labelled "Personality type profile"). To be added to the repository in its next version. |
| D-025 | MTQPlus capture requires the Development report; Assessor and Coaching reports are optional. Athletes can access only the Development report; staff, mentors and admins can access all uploaded reports. |
| D-026 | An existing assessor/SME summary can be imported; scores always come from the AQR reports; imported content is checked against the scores and coach-approved before publishing. |
| D-024 | Generated summaries carry the MTQPlus and AQR logos in the footer with a licensed-use disclaimer and the assessor's licence details. |

## 9. Seeds never overwrite admin edits

`seed_method` and the data migrations only **fill** values. Each seeded template, metric and pillar keeps
`metadata["seeded"] = {field: value as seeded}` (`core/seeding.py`). On a later run a field is written only when it is
empty, or when it still holds exactly what the seed wrote last time (unedited, so the seed may improve it). A value an
admin changed is left alone. This covers the template requirements, description and cycle plan, the template's protocol
list, and each metric's kind, `counts_in_score`, weight, direction, units, range and name. The record survives an admin
form that rewrites `metadata`.

One limit: a row seeded before this record existed has no record, so its first run is treated as unedited (and records
it). Edits made between an older seed run and this version cannot be detected.

## 10. Deploying this data

Existing databases get everything through migrations. On a **fresh** database the migrations run on an empty
table, so after loading the data dump run the seed once (it is safe to repeat):

```bash
docker compose --env-file backend/.env exec backend python manage.py seed_method
```

This is step 4 of `docs/DEPLOY.md`, straight after `loaddata`. `seed_method --report` only prints the pillar table
and the lists of metrics still to be confirmed.
