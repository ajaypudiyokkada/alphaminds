"""The Five Pillars: the single source of content for the public /pillars/<slug>/ pages.

Reviewed copy (Nov 2026).
Taglines and "what we train" bullets come from the old Alpha Framework
section (frontend/templates/frontend/home.html). "How we track progress" is the KPI list from
AlphaMindDashboard_V2.xlsx, rewritten in plain words (max 5 bullets). The intro and
"why it matters" paragraphs are new drafts.

Edit the text here only; the page template, the landing cards and the prev/next links read from
this list. Order = order on the landing page. An empty `how_we_track` hides that section.
"""
from django.http import Http404

# `icon` is the inner markup of a 24x24 stroke icon (same icons as the landing page cards).
PILLARS = [
    {
        "slug": "personality-growth",
        "name": "Personality Growth",
        "tagline": "Know the athlete before shaping the athlete",
        "intro": (
            "Every athlete thinks, decides and handles pressure in their own way. Personality Growth "
            "starts by understanding that, so the training fits the athlete and not the other way round."
        ),
        "why_it_matters": (
            "Athletes who understand their own strengths, habits and triggers set better goals and stay "
            "committed for longer. A clear picture of who they are is the starting point for everything "
            "else we do together."
        ),
        "what_we_train": [
            "Mental Toughness Assessment",
            "MBTI-based personality insight",
            "SMART goal framework",
            "Short- and long-term performance goals",
        ],
        "how_we_track": [
            "A mental toughness profile: control, commitment, challenge and confidence",
            "A personality type profile, used as a starting point for conversation, not a label",
            "Short-term and long-term goals: how well they are set and how well they are achieved",
        ],
        "image": "landing/images/pillar-personality.webp",
        "image_alt": "Athlete preparing mentally",
        "accent": "#4aa3f0",
        "icon": '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    },
    {
        "slug": "cognitive-performance",
        "name": "Cognitive Performance",
        "tagline": "Sharper thinking. Faster reactions. Better decisions.",
        "intro": (
            "Sport is decided in fractions of a second: seeing the play, choosing, reacting. Cognitive "
            "Performance trains the mental skills behind that: vision, focus, memory and speed of thought."
        ),
        "why_it_matters": (
            "Under pressure, the athlete who stays focused and reads the game a moment earlier gets there "
            "first. These skills can be measured, and they improve with regular practice, much like fitness."
        ),
        "what_we_train": [
            "Cognitive vision assessment & training",
            "Cognitive HIIT: short, high-intensity brain drills",
            "Focus and attention training",
            "Working memory, reaction time, planning & predictability",
        ],
        "how_we_track": [
            "Visual skills: tracking moving targets and judging depth and distance",
            "Reaction time: how fast the athlete responds to lights, sounds and numbers",
            "Focus and attention: staying on task, resisting distractions and multitasking",
            "Working memory: how much information the athlete can hold and use",
            "Planning, prediction and mental flexibility: mazes, puzzles and switching between tasks",
        ],
        "image": "landing/images/pillar-cognitive.webp",
        "image_alt": "Athlete concentrating on performance",
        "accent": "#2dd4bf",
        "icon": (
            '<path d="M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z"/>'
            '<path d="M12 5a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z"/>'
            '<path d="M15 13a4.5 4.5 0 0 1-3-4 4.5 4.5 0 0 1-3 4"/>'
        ),
    },
    {
        "slug": "emotional-regulation",
        "name": "Emotional Regulation",
        "tagline": "Calm under pressure is a trainable skill",
        "intro": (
            "Nerves, frustration and disappointment are part of sport. Emotional Regulation teaches athletes "
            "to notice what they feel and to bring themselves back to calm, on purpose."
        ),
        "why_it_matters": (
            "A calm body and a clear mind make better decisions in the closing minutes. Breathing, meditation "
            "and visualization are simple tools an athlete can use anywhere, before a match or in the middle of one."
        ),
        "what_we_train": [
            "Individualized breathing protocols",
            "Heart-rate-guided breathing",
            "Guided meditation",
            "Visualization and mental imagery",
        ],
        "how_we_track": [
            "Breathing strength and control: lung tests, breath holds, how strongly the athlete breathes in and out",
            "Time spent practising guided and heart-based breathing",
            "Heart rate variability (HRV): how well the body settles during breathing",
            "Emotional awareness: how well the athlete notices and names what they feel",
            "Meditation practice: guided, focused, relaxation and visualization sessions",
        ],
        "image": "landing/images/pillar-emotional.webp",
        "image_alt": "Athlete practising calm and composure",
        "accent": "#a78bfa",
        "icon": (
            '<path d="M12 4c2.4 2.4 3.2 5.4 0 9.6-3.2-4.2-2.4-7.2 0-9.6z"/>'
            '<path d="M4 8.5c3.2.1 5.6 1.4 6.9 4.4"/><path d="M4 8.5c-.6 3.9 1.8 7 8 7.9"/>'
            '<path d="M20 8.5c-3.2.1-5.6 1.4-6.9 4.4"/><path d="M20 8.5c.6 3.9-1.8 7-8 7.9"/>'
            '<path d="M7 19.5c3.2 1.1 6.8 1.1 10 0"/>'
        ),
    },
    {
        "slug": "adaptability-resilience",
        "name": "Adaptability & Resilience",
        "tagline": "Train the brain to adjust, recover, and respond",
        "intro": (
            "Games rarely go to plan. Adaptability & Resilience trains the brain to adjust quickly, recover from "
            "setbacks and respond well to the unexpected."
        ),
        "why_it_matters": (
            "Athletes who can switch between instinct and logic, and who are comfortable with new and unfamiliar "
            "challenges, handle surprises better and bounce back faster. We build that flexibility with varied, "
            "slightly uncomfortable practice."
        ),
        "what_we_train": [
            "New and unfamiliar skills that keep the brain adapting",
            "Intuition versus logic training",
            "Activities that train both sides of the body",
            "Physical balance, new skills, and random challenges",
        ],
        "how_we_track": [
            "Intuition games: quick, gut-feel decisions such as card and ball guessing",
            "Logic activities: puzzles, chess, crosswords and sudoku",
            "Creative and language activities: music, drawing, spoken language and reading",
            "Balance and two-sided control: writing with both hands, using the non-dominant hand, physical balance",
        ],
        "image": "landing/images/pillar-adaptability.webp",
        "image_alt": "Athlete adapting to a challenge",
        "accent": "#f59e6b",
        "icon": (
            '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>'
            '<path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>'
        ),
    },
    {
        "slug": "social-connectedness",
        "name": "Social Connectedness",
        "tagline": "Great athletes are deeply connected humans",
        "intro": (
            "Athletes don't grow alone. Social Connectedness builds the sense of belonging, friendship and "
            "confidence with other people that supports performance on and off the field."
        ),
        "why_it_matters": (
            "Teammates who feel connected communicate better, trust each other and cope better with pressure and "
            "setbacks. We create real-life experiences, from community engagement to time in nature, where those "
            "connections form."
        ),
        "what_we_train": [
            "Real-life scenario training",
            "Society engagement",
            "Nature immersion: trekking and camping",
            "Friendship, belonging, and social confidence",
        ],
        # No progress measures defined yet: the "How we track progress" section is hidden on the page.
        "how_we_track": [],
        "image": "landing/images/pillar-social.webp",
        "image_alt": "Five young athletes from different sports laughing together in a team huddle",
        "accent": "#8b5cf6",
        "icon": (
            '<circle cx="12" cy="13" r="2"/><path d="M8 21v-1a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v1"/>'
            '<circle cx="17" cy="5" r="2"/><path d="M17 10h2a2 2 0 0 1 2 2v1"/>'
            '<circle cx="7" cy="5" r="2"/><path d="M3 13v-1a2 2 0 0 1 2-2h2"/>'
        ),
    },
]

PILLARS_BY_SLUG = {p["slug"]: p for p in PILLARS}


def get_pillar(slug):
    """Return (pillar, position, previous, next) for a slug; Http404 for an unknown slug.

    previous/next wrap around, so every page has both links.
    """
    pillar = PILLARS_BY_SLUG.get(slug)
    if pillar is None:
        raise Http404("Unknown pillar.")
    i = PILLARS.index(pillar)
    return pillar, i + 1, PILLARS[i - 1], PILLARS[(i + 1) % len(PILLARS)]
