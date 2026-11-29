"""
Stage 1 of the recommendation algorithm.

Reads data/mood_rules.json, scores the user's questionnaire answers against
mood categories, and returns a MoodProfile consumed by recommender.py (Stage 2).

Called from backend/main.py via map_answers().
"""

import json
import logging
import pathlib
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

_rules_cache: dict | None = None


@dataclass
class MoodProfile:
    mood_name: str
    attribute_weights: dict
    cuisine_boosts: list[str]
    feature_boosts: list[str]
    penalise_cuisines: list[str]
    penalise_features: list[str]
    preferred_price_levels: list[str]
    hard_filters: dict
    mood_scores: dict
    label: str = ""        # display name, e.g. "Social brunch"
    description: str = ""  # one sentence, e.g. for explanations and NLP hypotheses
    # (question id, answer key, points) that raised the winning mood, strongest first
    mood_signals: list[tuple[str, str, float]] = field(default_factory=list)


def load_rules(path: str) -> dict:
    """Read and parse mood_rules.json, caching the result for the process lifetime.

    Args:
        path: Path to mood_rules.json, relative to the process working directory.
              Pass an absolute path when running from outside the project root.

    Raises:
        FileNotFoundError: If the file is not found at the given path.
    """
    global _rules_cache
    if _rules_cache is not None:
        return _rules_cache

    rules_path = pathlib.Path(path)
    if not rules_path.exists():
        raise FileNotFoundError(
            f"mood_rules.json not found at '{path}'. "
            "Run the process from the project root, or pass an absolute path."
        )

    with rules_path.open() as f:
        _rules_cache = json.load(f)

    logger.debug("Loaded mood rules from '%s'", path)
    return _rules_cache


def _as_list(answer) -> list[str]:
    """One answer key or several (multi-select questions) as a list."""
    if answer is None:
        return []
    return [answer] if isinstance(answer, str) else list(answer)


def contributions(answers: dict, rules: dict) -> list[tuple[str, str, str, float]]:
    """Every (question, answer key, mood, points) the answers add.

    Several answers to one question share that question's weight: each of n
    valid answers adds its points divided by n, so selecting every option
    spreads one answer's weight instead of multiplying it. Keys starting with
    "_" (e.g. q6's "_hard_filter") are not moods. Unknown question ids and
    answer keys are warned about and skipped (and don't count towards n).
    """
    questionnaire_mapping = rules["questionnaire_mapping"]
    found = []
    for q_id, answer in answers.items():
        if q_id not in questionnaire_mapping:
            logger.warning("Unknown question id '%s' — skipping", q_id)
            continue
        question_answers = questionnaire_mapping[q_id]
        valid = []
        for answer_key in _as_list(answer):
            if answer_key in question_answers and not answer_key.startswith("_"):
                valid.append(answer_key)
            else:
                logger.warning("Unknown answer '%s' for question '%s' — skipping",
                               answer_key, q_id)
        for answer_key in valid:
            for mood, delta in question_answers[answer_key].items():
                if not mood.startswith("_"):
                    found.append((q_id, answer_key, mood, delta / len(valid)))
    return found


def calculate_mood_scores(answers: dict, rules: dict) -> dict:
    """Accumulate mood scores from questionnaire answers.

    Sums the points from contributions(): each answer's mood increments from
    rules["questionnaire_mapping"], with several answers to one question
    sharing its weight. Unknown question ids or answer keys are warned and
    skipped rather than raising.

    Args:
        answers: Dict mapping question id to an answer key or a list of keys
                 (multi-select questions; the keys share the question's weight).
        rules: Parsed mood_rules.json dict.

    Returns:
        Dict mapping mood name to total accumulated score.
        May be empty if all answers contribute no points (e.g. all "neutral").
    """
    scores: dict[str, float] = {}
    for _, _, mood, points in contributions(answers, rules):
        scores[mood] = scores.get(mood, 0) + points
    return scores


def get_hard_filters(answers: dict, rules: dict) -> dict:
    """Extract dietary hard filters from the q6_dietary answer(s).

    Args:
        answers: Dict mapping question id to an answer key or a list of keys.
        rules: Parsed mood_rules.json dict.

    Returns:
        Dict like {"vegetarian_friendly": True, "gluten_free": True}, one entry
        per selected restriction (all must hold), or an empty dict if only
        "none" was selected or the question was not answered.
    """
    q6_mapping = rules["questionnaire_mapping"].get("q6_dietary", {})
    filters = {}
    for answer_key in _as_list(answers.get("q6_dietary")):
        entry = q6_mapping.get(answer_key, {})
        if "_hard_filter" in entry:
            filters[entry["_hard_filter"]] = True
    return filters


def resolve_mood(scores: dict, rules: dict) -> tuple[str, dict]:
    """Pick the winning mood from accumulated scores.

    Selects the mood with the highest score. Ties are broken alphabetically
    for determinism. If scores is empty (e.g. all answers were "neutral"),
    falls back to the alphabetically first mood in mood_profiles.

    Args:
        scores: Dict of mood name → score from calculate_mood_scores.
        rules: Parsed mood_rules.json dict.

    Returns:
        Tuple of (mood_name, mood_profile_dict).

    Raises:
        KeyError: If the winning mood name is not present in mood_profiles,
                  which indicates an inconsistency in mood_rules.json.
    """
    mood_profiles = rules["mood_profiles"]

    if not scores:
        mood_name = sorted(mood_profiles.keys())[0]
        logger.debug("No mood scores accumulated — falling back to '%s'", mood_name)
    else:
        mood_name = min(scores, key=lambda m: (-scores[m], m))
        logger.debug(
            "Resolved mood '%s' with score %s (all scores: %s)",
            mood_name,
            scores.get(mood_name),
            scores,
        )

    if mood_name not in mood_profiles:
        raise KeyError(
            f"Mood '{mood_name}' found in scores but not in mood_profiles — "
            "check mood_rules.json for consistency."
        )

    return mood_name, mood_profiles[mood_name]


def map_answers(
    answers: dict, rules_path: str = "config/mood_rules.json"
) -> MoodProfile:
    """Map questionnaire answers to a MoodProfile for Stage 2 scoring.

    This is the single entry point called by FastAPI. Loads mood_rules.json
    (cached after first call), scores each answer, extracts any dietary hard
    filter, resolves the winning mood, and assembles a MoodProfile.

    Args:
        answers: Dict mapping question id to an answer key, or to a list of
            keys for multi-select questions, e.g.:
            {
                "q1_occasion": ["date_night", "friends"],
                "q2_meal_time": "dinner",
                "q3_priority": "atmosphere",
                "q4_budget": "splurge",
                "q5_adventurousness": "familiar",
                "q6_dietary": "vegetarian",
            }
        rules_path: Path to mood_rules.json. Relative to the process working
                    directory (project root when run via uvicorn).

    Returns:
        MoodProfile dataclass with all fields populated.
    """
    rules = load_rules(rules_path)
    scores = calculate_mood_scores(answers, rules)
    hard_filters = get_hard_filters(answers, rules)
    mood_name, profile = resolve_mood(scores, rules)
    signals = [(q_id, answer_key, points)
               for q_id, answer_key, mood, points in contributions(answers, rules)
               if mood == mood_name and points > 0]

    return MoodProfile(
        mood_name=mood_name,
        attribute_weights=profile["attribute_weights"],
        cuisine_boosts=profile.get("cuisine_boosts", []),
        feature_boosts=profile.get("feature_boosts", []),
        penalise_cuisines=profile.get("penalise_cuisines", []),
        penalise_features=profile.get("penalise_features", []),
        preferred_price_levels=profile.get("preferred_price_levels", []),
        hard_filters=hard_filters,
        mood_scores=scores,
        label=profile.get("label", mood_name.replace("_", " ").capitalize()),
        description=profile.get("description", ""),
        mood_signals=sorted(signals, key=lambda s: -s[2]),
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG, format="%(levelname)s: %(message)s")

    answers = {
        "q1_occasion": "date_night",       # romantic +3
        "q2_meal_time": "dinner",          # romantic +1, cozy_comfort +1, adventurous +1
        "q3_priority": "atmosphere",       # romantic +2, cozy_comfort +1
        "q4_budget": "splurge",            # romantic +2
        "q5_adventurousness": "familiar",  # cozy_comfort +2
        "q6_dietary": "vegetarian",        # hard_filter: vegetarian_friendly
    }
    # Expected: mood=romantic (8), cozy_comfort (4), adventurous (1)
    # hard_filters={"vegetarian_friendly": True}

    profile = map_answers(answers)
    print("\n--- MoodProfile ---")
    print(profile)
    print("\n--- Raw mood scores ---")
    print(profile.mood_scores)
