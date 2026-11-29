# The AlphaMinds Method

The Elite athlete program is a cycle that repeats. This page is the reference for the cycle, the rules
that move it forward, where each piece of data lives, and how the pillar score works. The code is in
`backend/programs/` (models, `services/cycles.py`) and `backend/kpis/services/method_kpis.py`.

## 1. The cycle

| # | Stage (`ProgramCycle.stage`) | What happens |
|---|---|---|
| 1 | **Assess** (`assessing`) | As many visits as needed until every required assessment across all 5 pillars is completed. The result is the athlete's baseline AlphaMinds scores. |
| 2 | **Goal setting** (`goal_setting`) | Short- and long-term SMART goals, based on the baseline. |
| 3 | **Program** (`planning`) | A personalised plan: focus pillars and drills, built from the goals and the baseline. |
| 4 | **Calendar** (`in_training`) | Training sessions (Develop / Apply) scheduled week by week. |
| 5 | **Re-assess** (`reassessing`) | Repeat the assessments, compare with the baseline, review the goals, start the next cycle. |

After re-assessment the cycle is `completed` and the next cycle opens at **goal setting**. The
re-assessment of one cycle **is** the baseline of the next, so nothing is tested twice
(`ProgramCycle.baseline_source` points at the previous cycle).

**MTQ48 is one Assess test.** Its sub-scales feed the Personality Growth pillar. It does **not** decide the
program: the old MTQ score to program recommendation was removed.

The number of assessment visits is never fixed. The baseline is complete when every protocol required by
the program template has a completed assessment, however many visits that takes.

## 2. Stage rules (one place: `programs/services/cycles.py`)

A cycle only moves one stage forward at a time, and only through this service (the admin actions call it;
the stage field is read-only everywhere else).

| Move to | Allowed only when |
|---|---|
| `goal_setting` | Every protocol in the template's `baseline_requirements` has a completed assessment. |
| `planning` | The cycle has at least 1 **active short-term** and 1 **active long-term** goal. |
| `in_training` | The calendar has sessions (develop or apply, not cancelled). |
| `reassessing` | Only from `in_training`. |
| `completed` (`complete_cycle`) | Every required protocol has been re-assessed during this cycle. Closes the cycle, opens the next at `goal_setting` with this re-assessment as its baseline, and carries goals forward. |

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
| Tier, baseline requirements, suggested cycle plan | `ProgramTemplate` (programs) | master |
| The athlete's long-running Elite enrolment | `Program`: athlete, enrollment, template, status, start_date, notes | transactional |
| One turn of the Method | `ProgramCycle`: number, stage, dates, focus pillars, plan notes, baseline source | transactional |
| A scheduled visit | `ProgramSession`: cycle, phase (assess / develop / apply / reassess), planned protocols | transactional |
| Measurements (raw) | `AssessmentSession` (many per visit, via `program_session`) and `AssessmentMetricValue` | event |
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

**Pillar score (built in Step 2):** 0 to 100 per pillar, from `assessment` metrics with
`counts_in_score = True` only, each weighted by `score_weight`, with lower-is-better metrics flipped.
`counts_in_score` is `False` for training and application metrics (except the two Social coach ratings above), for supporting raw values (individual
attempts, settings such as Number of PODs, Variant, Motion Type, Speed Variant), for overall values
computed from sub-scores (MTQ Overall, Vision Edge), for subjective tests (MBTI) and for anything whose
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

## 6. Deploying this data

Existing databases get everything through migrations. On a **fresh** database the migrations run on an empty
table, so after loading the data dump run the seed once (it is safe to repeat):

```bash
docker compose --env-file backend/.env exec backend python manage.py seed_method
```

This is step 4 of `docs/DEPLOY.md`, straight after `loaddata`. `seed_method --report` only prints the pillar table
and the lists of metrics still to be confirmed.
