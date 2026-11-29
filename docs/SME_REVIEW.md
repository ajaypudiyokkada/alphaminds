# Expert review: how the Elite program measures an athlete

For the sport-psychology / performance expert. Plain language, no code. Please mark anything that is wrong or missing and send it back; the numbers below can be changed in a few minutes.

**How it works in one paragraph.** An Elite athlete goes through a repeating cycle: **assess** (as many visits as it takes until every required test is done) -> **set goals** -> **plan** -> **train week by week** -> **re-assess**. The first full set of tests is the athlete's **baseline**. Each pillar except Personality Growth (a profile, not a score) then gets a **progress indicator from 0 to 100** built only from the *test results* listed under "What counts in the score" (training minutes and coach/self ratings are kept but do not count, except the Social Connectedness coach ratings). If a result is "lower is better" (a time, a mistake), it is flipped so that a better athlete always scores higher. Every counted result currently has the **same weight**.

*These tables were generated from the system on 29 Nov 2026. `python manage.py seed_method --report` shows the live state.*

## 1. Overview

| Pillar | Baseline tests | Results that count | Tracked, not counted (training) | Tracked, not counted (other) |
|---|---|---|---|---|
| Personality Growth | 4 (MTQ) | profile, not scored | 0 | 20 |
| Cognitive Performance | 14 | 57 | 14 | 54 |
| Emotional Regulation | 8 | 12 | 48 | 9 |
| Adaptability & Resilience | 5 | 30 | 14 | 34 |
| Social Connectedness | 0 | 2 | 0 | 4 |

## 2. Personality Growth

Personality Growth is **not turned into a 0-100 score**. Elite athletes get an **MTQPlus profile** (STEN 1 to 10); Basic and Intermediate athletes get a **personality type profile** (16 types). Decision D-019.

**Baseline tests, Elite** (all must be completed before interpretation)

| Test | Area |
|---|---|
| Commitment | MTQPlus (4 Cs) |
| Control | MTQPlus (4 Cs) |
| Challenge | MTQPlus (4 Cs) |
| Confidence | MTQPlus (4 Cs) |

**MTQPlus structure as stored** (all values STEN, 1 to 10): Overall Mental Toughness; the 4 Cs (Control, Commitment, Challenge, Confidence), each with its own C score; and 8 factors:

| C | Factors |
|---|---|
| Control | Life Control, Emotional Control |
| Commitment | Goal Orientation, Achievement Orientation |
| Challenge | Risk Orientation, Learning Orientation |
| Confidence | Confidence in Abilities, Interpersonal Confidence |

**Basic / Intermediate (draft, pending you):** the personality type profile (4 pairs: Energy Orientation, Information Processing, Decision-Making, Lifestyle Approach). For Basic it is optional and never blocks a step.

## 3. Cognitive Performance

**Baseline tests** (all must be completed before goal setting)

| Test | Area |
|---|---|
| VisualEdge | Cognitive Vision |
| F1 Reaction Time Test | Reaction Time |
| Auditory Reaction Time Test | Reaction Time |
| Large Number Reaction Time | Reaction Time |
| NeuroTrackerScore | Focus & Attention |
| Stroop Test | Focus & Attention |
| Sustained Attention to Response Test (SART) | Focus & Attention |
| Divided Attention (Multitasking) | Focus & Attention |
| Digital Span Text | Working Memory |
| Visual Working Memory Span Text | Working Memory |
| Maze Test | Planning & Problem Solving |
| Tower of Hanoi Text | Planning & Problem Solving |
| Motion Prediction Test | Prediction |
| Trail Making Test (TMT) | Cognitive Flexibility |

**What counts in the pillar score**

| Test | Results that count (and which way is better) |
|---|---|
| Sustained Attention to Response Test (SART) (Focus & Attention) | Accuracy (higher is better); Response Time (lower is better) |
| N-Back Test (Working Memory) | Accuracy (higher is better); Correct Count (higher is better); Response Time (lower is better) |
| Divided Attention (Multitasking) (Focus & Attention) | Accuracy (higher is better); Correct (higher is better); Errors (lower is better); Multitasking Score (higher is better) |
| Large Number Reaction Time (Reaction Time) | Accuracy (higher is better); Average Reaction Time (lower is better); Correct Count (higher is better); Error Count (lower is better) |
| BlazePod Reaction Time (Reaction Time) | Accuracy (higher is better); Average Reaction Time (lower is better); Hit Count (higher is better); Miss Count (lower is better) |
| Stroop Test (Focus & Attention) | Accuracy (higher is better); Reaction Time (lower is better) |
| Motion Prediction Test (Prediction) | Accuracy (higher is better); Average Error (lower is better) |
| VisualEdge (Cognitive Vision) | Alignment (higher is better); Convergence (higher is better); Depth Perception (higher is better); Divergence (higher is better); Recognition (higher is better); Tracking (higher is better) |
| Multi-Target Aim Trainer (Reaction Time) | Average Reaction Time (lower is better); Correct Count (higher is better); Max Targets (higher is better); Missed Count (lower is better) |
| F1 Reaction Time Test (Reaction Time) | Average Reaction Time (lower is better) |
| Auditory Reaction Time Test (Reaction Time) | Average Reaction Time (lower is better) |
| Maze Test (Planning & Problem Solving) | Avg. Completion Time (lower is better); Mazes Completed (higher is better); Total Steps (lower is better) |
| Tower of Hanoi Text (Planning & Problem Solving) | Completion Time (lower is better); Number of Moves (lower is better); Planning Time (lower is better) |
| Alternating Attention (Focus & Attention) | Correct Count (higher is better); Error Count (lower is better); Total Score (higher is better) |
| Trail Making Test (TMT) (Cognitive Flexibility) | Error Difference (lower is better); Phase 1 Errors (lower is better); Phase 1 Reaction Time (lower is better); Phase 2 Errors (lower is better); Phase 2 Reaction Time (lower is better); Reaction Time Difference (lower is better) |
| Digital Span Text (Working Memory) | Memory Span (higher is better); Response Time (lower is better) |
| Visual Working Memory Span Text (Working Memory) | Overall Memory Span (higher is better); Response Time (lower is better) |
| Sculte Table Test (Focus & Attention) | Reaction Time (lower is better) |
| NeuroTrackerScore (Focus & Attention) | SpeedTracking (higher is better) |
| Focus Calm Score with Distraction (Focus & Attention) | Time in Focus Calm (higher is better) |
| Focus Calm Score (Open Eye) (Focus & Attention) | Time in Focus Calm (higher is better) |
| Focus Calm Score (Closed Eye) (Focus & Attention) | Time in Focus Calm (higher is better) |

**Tracked as training (practice volume or drills, never scored)**

Cognitive Flexibility: Mental HIIT; Cognitive Vision: EyeOnBall; Eye Strengthening: Brock String Exercise; Eye Strengthening: Eye Ball Movement; Eye Strengthening: Eye Massage; Eye Strengthening: Eye Pushups; Eye Strengthening: Eye Tight Blinking; Eye Strengthening: FPS Eye Training; Eye Strengthening: Rapid Eye Blinking; Eye Strengthening: Saccade Movements; Eye Strengthening: Sunlight Gazing (Sunrise or Sunset).

## 4. Emotional Regulation

**Baseline tests** (all must be completed before goal setting)

| Test | Area |
|---|---|
| Lung Test | Breathing |
| Inhale Strength | Breathing |
| Exhale Strength | Breathing |
| Lung Depth (Empty Hold) | Breathing |
| Lung Elevation (Full Hold) | Breathing |
| Heart Based Breathing | Breathing |
| Emotion Awareness Test | Emotional Awareness |
| Emotion Awareness Level | Emotional Awareness |

**What counts in the pillar score**

| Test | Results that count (and which way is better) |
|---|---|
| Heart Based Breathing (Breathing) | Coherence (higher is better); HRV (higher is better); Total Score (higher is better) |
| Exhale Strength (Breathing) | Exhale Force (higher is better) |
| Lung Test (Breathing) | FEV1 (higher is better); FEV1/FVC ratio (higher is better); FVC (higher is better) |
| Lung Depth (Empty Hold) (Breathing) | Hold Time (higher is better) |
| Lung Elevation (Full Hold) (Breathing) | Hold Time (higher is better) |
| Inhale Strength (Breathing) | Inhale Force (higher is better) |
| Emotion Awareness Level (Emotional Awareness) | LEAS Level (higher is better) |
| Emotion Awareness Test (Emotional Awareness) | Percentile Score (higher is better) |

**Tracked as training (practice volume or drills, never scored)**

Breathing: Guided Breathing; Breathing: Heart Based Breathing; Emotional Awareness: Emotion Awareness Practise; Meditation: Focused Meditation; Meditation: Guided Meditation; Meditation: Relaxation Meditation; Meditation: Visualization Meditation.

## 5. Adaptability & Resilience

**Baseline tests** (all must be completed before goal setting)

| Test | Area |
|---|---|
| FlipACoin | Intuition (Right Brain) |
| TwoCardsMode | Intuition (Right Brain) |
| ThreeCardsMode | Intuition (Right Brain) |
| RedGreenBallLevel1 | Intuition (Right Brain) |
| Physical Balance | Balance (Right & Left Brain) |

**What counts in the pillar score**

| Test | Results that count (and which way is better) |
|---|---|
| FlipACoin (Intuition (Right Brain)) | Correct Answer (higher is better); Wrong Answer (lower is better) |
| RedGreenBallLevel1 (Intuition (Right Brain)) | Correct Answer (higher is better); Wrong Answer (lower is better) |
| RedGreenBallLevel2 (Intuition (Right Brain)) | Correct Answer (higher is better); Wrong Answer (lower is better) |
| RedGreenBallLevel3 (Intuition (Right Brain)) | Correct Answer (higher is better); Wrong Answer (lower is better) |
| ThreeCardsMode (Intuition (Right Brain)) | Correct Answer (higher is better); Wrong Answer (lower is better) |
| TwoCardsMode (Intuition (Right Brain)) | Correct Answer (higher is better); Wrong Answer (lower is better) |
| Trail Making Test (TMT) (Cognitive Flexibility) | Error Difference (lower is better); Phase 1 Errors (lower is better); Phase 1 Reaction Time (lower is better); Phase 2 Errors (lower is better); Phase 2 Reaction Time (lower is better); Reaction Time Difference (lower is better) |
| Crossword (Logic (Left Brain)) | Hints Used (lower is better); Total Score (higher is better); Total Time (lower is better); Word Count (higher is better) |
| Physical Balance (Balance (Right & Left Brain)) | Max Time (higher is better) |
| Chess (Logic (Left Brain)) | Mistakes (lower is better); Total Time (lower is better) |
| Sudoko (Logic (Left Brain)) | Mistakes (lower is better); Total Time (lower is better) |
| Word Search (Logic (Left Brain)) | Mistakes (lower is better); Total Time (lower is better) |
| Puzzles (Logic (Left Brain)) | Total Time (lower is better) |

**Tracked as training (practice volume or drills, never scored)**

Art (Right Brain): Drawing; Balance (Right & Left Brain): Hand Exercise; Balance (Right & Left Brain): Non Dominant limb Control; Balance (Right & Left Brain): Pattern Drawing Both Hands; Balance (Right & Left Brain): Physical Balance; Balance (Right & Left Brain): Story Telling; Balance (Right & Left Brain): Writing Both Hands; Cognitive Flexibility: Mental HIIT; Language (Left Brain): Spoken Language; Music (Right Brain): Instrument; Music (Right Brain): Listening; Music (Right Brain): Singing; Reading (Left Brain): Physical Book Reading.

## 6. Social Connectedness

**Baseline tests** (all must be completed before goal setting)

None. This pillar has no tests; it is scored from the coach's ratings during training (see below).

**What counts in the pillar score**

| Test | Results that count (and which way is better) |
|---|---|
| Application (Application) | Coach rating (higher is better); Teamwork (coach rating) (higher is better) |

**Tracked as training (practice volume or drills, never scored)**

None.

## 7. Training versus assessment

- **Assessment** = a measured result of how the athlete performs (a time, an accuracy, a memory span). Only these can count in a score.
- **Training** = how much the athlete practised, or the output of a practice drill (minutes, hours, meditation sessions, eye drills, Mental HIIT drills, practice quizzes).
- **Application** = ratings of how well the athlete uses the skill in real life: coach rating 1-10, athlete self-rating 1-10, notes. (Social Connectedness also has Teamwork 1-10, community / scenario sessions and nature activities.) The **coach rating and Teamwork** for Social Connectedness count towards its score because that pillar has no tests; everything else here does not.
- Some assessment values are **kept but not counted** on purpose: individual attempts, test settings (number of PODs, variant, speed), values that are computed from other values (MTQ overall, Vision Edge, best/worst reaction time), distance buckets in the Motion Prediction test, descriptive text (instrument name, music type), the personality type profile (a type, not a score) and all MTQ values (a profile, not a score).

## 8. Open questions for you

1. **FastPacedFactCheck: True Count and False Count.** They are counts of how many statements the athlete answered *true* or *false*, not of right and wrong answers. We do not know which way is better, so they are **not counted** for now. What should be measured here?

2. **Social Connectedness scoring.** Only the **coach rating** and **Teamwork** (both 1-10) count. The athlete's self-rating, community / scenario sessions and nature activities are recorded but not scored. Is that right, or should the session counts feed the score too?

3. **Weights.** Every counted result has the same weight (1) inside its pillar, and the five pillars are separate scores. Should any test count more (for example the MTQ sub-scales, or reaction time)? Should there be one overall score?

4. **Baseline tests per pillar.** Are the lists in sections 2 to 6 the right minimum for a baseline? In particular: Adaptability & Resilience has only 4 intuition games and Physical Balance; Personality Growth (Elite) now needs only the MTQPlus assessment (one protocol with all 13 scores); the three reaction-time tests all count.

5. **Logic activities (crossword, word search, sudoku, chess, puzzles).** We now store their time, mistakes, hints used, word count and score as numbers. We **assumed minutes** for times (and seconds for the balance hold time). Please confirm the units. The activity **Level** is stored but not counted because we treat it as the difficulty chosen, not a result. Is a higher level a better result? We also do not know what "Completed" (crossword) and "Completion" (puzzles) hold (yes/no, a percentage, a label?), so those stay as text and are not counted.

6. **Mental HIIT and breathing/meditation practice.** We treat Mental HIIT drills, all meditation sessions, "Breathing Time" and the practice quizzes as **training**, not assessment, so none of their scores count. Do you agree, or should some meditation or HIIT results count?

7. **Lung and breathing values.** FEV1/FVC ratio is set to "higher is better", but a normal ratio sits in a range (about 0.7 to 0.85) and higher is not always healthier. Should it be scored against a range instead? Same question for inhale / exhale strength.

8. **Alternating Attention: Total Time.** Lower is better, but it is not counted because it may be a fixed task length rather than the athlete's speed. Should it count?

9. **Values that are computed from others.** MTQ Overall and Vision Edge are *not* counted because they are made from the sub-scales that do count (counting both would double count). Best / worst reaction time, per-maze steps and times, and the Motion Prediction distance buckets are also left out for the same reason. Agree?

10. **Motion Prediction: Average Error.** Was stored as "higher is better"; we corrected it to **lower is better** (it is an error in pixels). Please confirm.

11. **MTQPlus structure check.** We store Overall Mental Toughness, the four Cs (each with a C score) and eight factors, all as STEN 1 to 10: Control = Life Control + Emotional Control; Commitment = Goal Orientation + Achievement Orientation; Challenge = Risk Orientation + Learning Orientation; Confidence = Confidence in Abilities + Interpersonal Confidence. Please check this mapping against the MTQPlus report you use.

12. **Athlete summary approval.** Who writes the summary, who approves it (the same person or a second one), and may an approved summary be edited afterwards? Today a coach writes it as a draft and an approver sets it to approved; athletes only ever see approved summaries.

13. **Report access.** MTQ reports (assessor, coaching, development) are private: only staff of the athlete's centre and administrators can download them, every download is logged, and athletes never see the files. Is that right, or should the athlete receive any report (for example the development report)? How long should reports be kept?

14. **Draft content.** The default cycle length (12 weeks, 2 sessions a week), the baseline tests for pillars 2 to 5 and everything for Basic and Intermediate are marked "draft, pending SME" and are never shown to athletes as official.

