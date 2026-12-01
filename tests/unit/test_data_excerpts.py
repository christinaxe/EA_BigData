"""The README's data excerpts match the committed sample files."""

import make_data_excerpts as excerpts


def test_raw_excerpt_is_the_first_sample_rows_verbatim():
    expected = "".join(excerpts.raw_lines()).encode("utf-8")
    assert excerpts.EXCERPT_CSV.read_bytes() == expected
    assert excerpts.SAMPLE_CSV.read_bytes().startswith(expected)


def test_readme_tables_are_up_to_date():
    readme = excerpts.README.read_text(encoding="utf-8")
    assert excerpts.update_readme(readme) == readme, "run: python pipeline/make_data_excerpts.py"


def test_updating_keeps_the_text_between_the_blocks():
    (raw_start, raw_end), (rev_start, rev_end) = excerpts.MARKERS.values()
    stale = "STALE-BLOCK-CONTENT"  # a word no restaurant or review contains
    text = f"a\n{raw_start}\n{stale}\n{raw_end}\nkeep me\n{rev_start}\n{stale}\n{rev_end}\nz\n"
    updated = excerpts.update_readme(text)
    assert stale not in updated and "\nkeep me\n" in updated
    assert updated.startswith("a\n") and updated.endswith("\nz\n")
    assert "### Raw restaurant data" in updated and "### Synthetic reviews" in updated


def test_table_escapes_the_column_separator():
    assert excerpts.table([{"a": "x|y\nz"}], ["a"]).splitlines()[-1] == "| x\\|y z |"
