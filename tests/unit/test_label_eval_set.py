"""Prompt building and answer parsing for the evaluation-set labeller (no API calls)."""

import pytest

from label_eval_set import build_prompt, parse_labels

MOODS = {"romantic": {"description": "A date spot."},
         "quick_bite": {"description": "Fast food."}}


def test_build_prompt_lists_moods_and_numbers_reviews():
    prompt = build_prompt(["Great date night.", "Fast and cheap."], MOODS)
    assert "- romantic: A date spot." in prompt
    assert "#1 Great date night.\n#2 Fast and cheap." in prompt


def test_parse_labels_keeps_known_moods_and_caps_at_two():
    text = ('```json\n[{"id": 1, "moods": ["romantic", "romantic", "unknown"]},'
            ' {"id": "2", "moods": ["quick_bite", "romantic", "cozy"]}, {"id": 9, "moods": []}]```')
    assert parse_labels(text, 2, set(MOODS)) == {1: ["romantic"], 2: ["quick_bite", "romantic"]}


def test_parse_labels_rejects_answers_without_json():
    with pytest.raises(ValueError):
        parse_labels("sorry", 2, set(MOODS))
