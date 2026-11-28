"""Unit and CLI tests for the wordfreq package."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from wordfreq.cli import count_words, format_table, main

REPO_ROOT = Path(__file__).resolve().parents[1]


def _write_sample(tmp_path: Path, text: str) -> Path:
    sample = tmp_path / "sample.txt"
    sample.write_text(text, encoding="utf-8")
    return sample


# --- count_words / format_table -------------------------------------------


def test_count_words_basic_ranking() -> None:
    text = "Apple banana apple, cherry! Banana apple."
    assert count_words(text) == [("apple", 3), ("banana", 2), ("cherry", 1)]


def test_count_words_breaks_ties_alphabetically() -> None:
    assert count_words("b a c b a d") == [("a", 2), ("b", 2), ("c", 1), ("d", 1)]


def test_count_words_tie_order_ignores_input_order() -> None:
    forward = count_words("zeta alpha mid")
    reverse = count_words("mid alpha zeta")
    assert forward == reverse == [("alpha", 1), ("mid", 1), ("zeta", 1)]


def test_count_words_lowercases_by_default() -> None:
    assert count_words("Apple APPLE apple") == [("apple", 3)]


def test_count_words_preserves_case_when_ignore_case_is_false() -> None:
    assert count_words("Apple apple APPLE apple", ignore_case=False) == [
        ("apple", 2),
        ("APPLE", 1),
        ("Apple", 1),
    ]


def test_count_words_extracts_only_ascii_alphanumeric_runs() -> None:
    assert count_words("don't re-use café 42") == [
        ("42", 1),
        ("caf", 1),
        ("don", 1),
        ("re", 1),
        ("t", 1),
        ("use", 1),
    ]


def test_count_words_min_len_filters_before_ranking() -> None:
    assert count_words("a bb bb cc c", min_len=2) == [("bb", 2), ("cc", 1)]


def test_count_words_top_keeps_highest_ranked_rows() -> None:
    assert count_words("x y y z z z", top=2) == [("z", 3), ("y", 2)]


def test_count_words_top_zero_returns_no_rows() -> None:
    assert count_words("a b", top=0) == []


def test_count_words_empty_text_returns_no_rows() -> None:
    assert count_words("") == []


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"min_len": 0}, "min_len must be >= 1"),
        ({"min_len": -1}, "min_len must be >= 1"),
        ({"top": -1}, "top must be >= 0"),
    ],
)
def test_count_words_rejects_invalid_options(
    kwargs: dict[str, int], message: str
) -> None:
    with pytest.raises(ValueError, match=re.escape(message)):
        count_words("a b", **kwargs)


def test_format_table_tsv() -> None:
    assert format_table([("apple", 3), ("banana", 2)]) == "apple\t3\nbanana\t2"


def test_format_table_empty_returns_empty_string() -> None:
    assert format_table([]) == ""


# --- CLI: input and options -----------------------------------------------


def test_cli_top_and_min_len(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = tmp_path / "sample.txt"
    sample.write_text("to be or not to be that is the question", encoding="utf-8")
    rc = main([str(sample), "--min-len", "3", "--top", "2"])
    assert rc == 0
    out = capsys.readouterr().out
    assert out.strip().splitlines() == ["not\t1", "question\t1"]


def test_cli_tie_break_applies_before_top_cutoff(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = _write_sample(tmp_path, "c a b")
    assert main([str(sample), "--top", "2"]) == 0
    assert capsys.readouterr().out == "a\t1\nb\t1\n"


def test_cli_reads_stdin_by_default(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("Beta alpha beta\n"))
    assert main([]) == 0
    assert capsys.readouterr().out == "beta\t2\nalpha\t1\n"


def test_cli_dash_path_reads_stdin(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("x x"))
    assert main(["-"]) == 0
    assert capsys.readouterr().out == "x\t2\n"


def test_cli_empty_stdin_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert main([]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_cli_case_sensitive_keeps_original_case(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("Apple apple APPLE apple"))
    assert main(["--case-sensitive"]) == 0
    assert capsys.readouterr().out == "apple\t2\nAPPLE\t1\nApple\t1\n"


def test_cli_default_lowercases_tokens(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("Apple APPLE apple"))
    assert main([]) == 0
    assert capsys.readouterr().out == "apple\t3\n"


# --- CLI: output formatting -----------------------------------------------


def test_cli_tsv_output_ends_with_single_newline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = _write_sample(tmp_path, "alpha beta")
    assert main([str(sample)]) == 0
    assert capsys.readouterr().out == "alpha\t1\nbeta\t1\n"


def test_cli_empty_tsv_output_prints_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = _write_sample(tmp_path, "the words")
    assert main([str(sample), "--top", "0"]) == 0
    assert capsys.readouterr().out == ""


def test_cli_json_output_ends_with_newline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = _write_sample(tmp_path, "b a b")
    assert main([str(sample), "--json"]) == 0
    out = capsys.readouterr().out
    assert out == '[{"word": "b", "count": 2}, {"word": "a", "count": 1}]\n'
    assert json.loads(out) == [
        {"word": "b", "count": 2},
        {"word": "a", "count": 1},
    ]


def test_cli_json_empty_input_prints_empty_array(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = _write_sample(tmp_path, "")
    assert main([str(sample), "--json"]) == 0
    assert capsys.readouterr().out == "[]\n"


def test_cli_json_top_zero_prints_empty_array(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = _write_sample(tmp_path, "a b")
    assert main([str(sample), "--json", "--top", "0"]) == 0
    assert capsys.readouterr().out == "[]\n"


# --- CLI: invalid arguments and missing files -----------------------------


@pytest.mark.parametrize(
    "argv",
    [
        ["--min-len", "0"],
        ["--min-len=-3"],
        ["--top=-1"],
        ["--top", "abc"],
        ["--min-len", "x"],
        ["--unknown"],
    ],
)
def test_cli_invalid_arguments_exit_2_with_stderr(
    argv: list[str],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sample = _write_sample(tmp_path, "a")
    assert main([str(sample), *argv]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err


def test_cli_negative_top_reports_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = _write_sample(tmp_path, "a")
    assert main([str(sample), "--top=-1"]) == 2
    assert "top must be >= 0" in capsys.readouterr().err


def test_cli_zero_min_len_reports_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = _write_sample(tmp_path, "a")
    assert main([str(sample), "--min-len", "0"]) == 2
    assert "min_len must be >= 1" in capsys.readouterr().err


def test_cli_missing_file_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.txt"
    assert main([str(missing)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "cannot read" in captured.err


def test_cli_undecodable_file_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    binary = tmp_path / "binary.txt"
    binary.write_bytes(b"\xff\xfe\xfd")
    assert main([str(binary)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err


# --- python -m wordfreq ----------------------------------------------------


def _run_module(
    args: list[str], stdin_text: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "wordfreq", *args],
        input=stdin_text,
        capture_output=True,
        encoding="utf-8",
        cwd=REPO_ROOT,
        check=False,
    )


def test_python_m_wordfreq_reads_stdin_by_default() -> None:
    result = _run_module(["--top", "2"], "one two two three three three\n")
    assert result.returncode == 0
    assert result.stdout == "three\t3\ntwo\t2\n"
    assert result.stderr == ""


def test_python_m_wordfreq_json_output_ends_with_newline() -> None:
    result = _run_module(["--json"], "hi hi\n")
    assert result.returncode == 0
    assert result.stdout == '[{"word": "hi", "count": 2}]\n'


def test_python_m_wordfreq_missing_file_exits_2(tmp_path: Path) -> None:
    result = _run_module([str(tmp_path / "nope.txt")])
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr
