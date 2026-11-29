"""Small pipeline helpers: data_loader, create_sample, nlp_tagger (no model, no DB)."""

import json
from pathlib import Path

import pandas as pd
import pytest

import create_sample
import nlp_tagger
from data_loader import _parse_special_diets, _rating_to_tone, _to_str_or_none

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("rating", "tone"),
    [(1.0, "negative"), (2.49, "negative"), (2.5, "neutral"), (3.49, "neutral"),
     (3.5, "positive"), (4.49, "positive"), (4.5, "very positive"), (5.0, "very positive")],
)
def test_rating_to_tone_boundaries(rating, tone):
    assert _rating_to_tone(rating) == tone


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, None), (float("nan"), None), ("nan", None), ("  ", None), (" Lunch ", "Lunch"),
     (3, "3")],
)
def test_to_str_or_none(value, expected):
    assert _to_str_or_none(value) == expected


def test_parse_special_diets():
    columns = {"vegetarian_friendly": "Vegetarian Friendly", "vegan_options": "Vegan Options"}
    assert _parse_special_diets(pd.Series({"vegetarian_friendly": "Y", "vegan_options": "y"}),
                                columns) == "Vegetarian Friendly, Vegan Options"
    assert _parse_special_diets(pd.Series({"vegetarian_friendly": "N"}), columns) is None


class TestCreateSample:
    HEADER = "restaurant_link,restaurant_name,region\r\n"
    BERLIN = 'g1,"Cafe ""Quoted"", Mitte",Berlin\r\n'
    MUNICH = "g2,Wirtshaus,Bavaria\r\n"
    MALFORMED_BERLIN = "g3,Broken,Berlin,extra,columns\r\n"
    MALFORMED_OTHER = "g4,Broken,Vienna,extra\r\n"

    def test_copies_berlin_lines_verbatim(self, tmp_path, monkeypatch, capsys):
        raw = tmp_path / "raw.csv"
        sample = tmp_path / "out" / "sample.csv"
        raw.write_bytes((self.HEADER + self.BERLIN + self.MUNICH + self.MALFORMED_BERLIN
                         + self.MALFORMED_OTHER).encode())
        monkeypatch.setattr(create_sample, "RAW_CSV", raw)
        monkeypatch.setattr(create_sample, "SAMPLE_CSV", sample)
        monkeypatch.setattr(create_sample, "PROJECT_ROOT", tmp_path)

        create_sample.main()

        # Byte-for-byte: quoting and CRLF line endings are preserved.
        assert sample.read_bytes() == (self.HEADER + self.BERLIN + self.MALFORMED_BERLIN).encode()
        assert "Wrote 1 well-formed + 1 malformed Berlin lines" in capsys.readouterr().out

    def test_missing_raw_file_exits_with_hint(self, tmp_path, monkeypatch):
        monkeypatch.setattr(create_sample, "RAW_CSV", tmp_path / "missing.csv")
        with pytest.raises(SystemExit, match="make ingest"):
            create_sample.main()


class TestNlpTagger:
    class FakeScorer:
        """Stands in for a model: fixed scores per review text."""

        def __init__(self, scores_by_text):
            self.scores_by_text = scores_by_text

        def scores(self, texts, moods):
            return [self.scores_by_text[t] for t in texts]

    def test_tags_use_per_mood_thresholds_and_at_most_two(self):
        scorer = self.FakeScorer({
            "date night": {"romantic": 0.9, "cozy_comfort": 0.6, "quick_bite": 0.8},
            "meh": {"romantic": 0.1, "cozy_comfort": 0.2, "quick_bite": 0.3},
        })
        thresholds = {"romantic": 0.5, "cozy_comfort": 0.5, "quick_bite": 0.85}
        assert nlp_tagger.tag_texts(scorer, ["date night", "meh"], {}, thresholds) == [
            ["romantic", "cozy_comfort"], []]

    def test_config_comes_from_the_mood_rules(self):
        rules = json.loads((ROOT / "config" / "mood_rules.json").read_text())
        candidate, moods, thresholds = nlp_tagger.load_config()
        assert candidate.model == rules["nlp_tagger"]["model"]
        assert candidate.strategy in ("zero-shot", "embedding")
        assert set(thresholds) == set(moods) == set(rules["mood_profiles"])

    def test_candidate_labels_are_the_mood_profiles(self):
        rules = json.loads((ROOT / "config" / "mood_rules.json").read_text())
        assert nlp_tagger.load_candidate_labels() == list(rules["mood_profiles"])
