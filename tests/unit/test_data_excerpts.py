"""The README's data excerpts match the committed sample files."""

import make_data_excerpts as excerpts


def test_raw_excerpt_is_the_first_sample_rows_verbatim():
    expected = "".join(excerpts.raw_lines()).encode("utf-8")
    assert excerpts.EXCERPT_CSV.read_bytes() == expected
    assert excerpts.SAMPLE_CSV.read_bytes().startswith(expected)


def test_readme_tables_are_up_to_date():
    readme = excerpts.README.read_text(encoding="utf-8")
    assert excerpts.replace_block(readme, excerpts.readme_block()) == readme, \
        "run: python pipeline/make_data_excerpts.py"


def test_table_escapes_the_column_separator():
    assert excerpts.table([{"a": "x|y\nz"}], ["a"]).splitlines()[-1] == "| x\\|y z |"
