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
    @staticmethod
    def classifier(scores: dict[str, float]):
        def classify(text, labels, multi_label):
            assert multi_label is True
            return {"labels": list(scores), "scores": list(scores.values())}
        return classify

    def test_labels_above_threshold_are_assigned(self):
        fake = self.classifier({"romantic": 0.8, "cozy_comfort": 0.4, "quick_bite": 0.2})
        tags = nlp_tagger.classify_review(fake, "text", ["romantic", "cozy_comfort", "quick_bite"],
                                          threshold=0.35)
        assert tags == ["romantic", "cozy_comfort"]

    def test_per_label_threshold_override(self):
        fake = self.classifier({"adventurous": 0.9, "romantic": 0.9})
        tags = nlp_tagger.classify_review(fake, "text", ["adventurous", "romantic"],
                                          threshold=0.35)
        assert tags == ["romantic"]  # adventurous needs >= 0.95

    def test_candidate_labels_are_the_mood_profiles(self):
        rules = json.loads((ROOT / "config" / "mood_rules.json").read_text())
        assert nlp_tagger.load_candidate_labels() == list(rules["mood_profiles"])
