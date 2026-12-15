# Copyright: (c) 2026, Jordan Borean (@jborean93) <jborean93@gmail.com>
# MIT License (see LICENSE or https://opensource.org/licenses/MIT)

from __future__ import annotations

import pytest

from alai import _output
from alai._common import Error

HINT = "\x1b[1;36mhint\x1b[0m\x1b[1m:\x1b[0m"


@pytest.fixture(autouse=True)
def normal_verbosity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_output, "verbosity", 0)


class TestWarnHint:
    def test_right_after_the_warning(self, capsys: pytest.CaptureFixture[str]) -> None:
        _output.warn("something is off", hint="do this about it")

        assert capsys.readouterr().err.splitlines() == ["warning: something is off", "hint: do this about it"]

    def test_several(self, capsys: pytest.CaptureFixture[str]) -> None:
        _output.warn("something is off", hint=["do this", "or that"])

        assert capsys.readouterr().err.splitlines() == ["warning: something is off", "hint: do this", "hint: or that"]

    def test_one_write(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Written at once, so nothing another thread writes, such as live progress, lands between them."""
        written: list[str] = []
        monkeypatch.setattr(_output, "live", written.append)

        _output.warn("something is off", hint="do this about it")

        assert written == ["warning: something is off\nhint: do this about it"]

    def test_quiet_hides_both(self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
        monkeypatch.setattr(_output, "verbosity", -1)

        _output.warn("something is off", hint="do this about it")

        assert capsys.readouterr().err == ""

    def test_colour(self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
        monkeypatch.setattr(_output, "color", "always")

        _output.warn("something is off", hint="do this about it")

        # Only the label is coloured, as uv colours it, so the advice stays plain to read.
        assert capsys.readouterr().err.splitlines()[1] == f"{HINT} do this about it"


class TestErrorHint:
    def test_after_a_blank_line(self, capsys: pytest.CaptureFixture[str]) -> None:
        _output.error("it failed", hint="do this about it")

        assert capsys.readouterr().err == "error: it failed\n\nhint: do this about it\n"

    def test_none(self, capsys: pytest.CaptureFixture[str]) -> None:
        _output.error("it failed", ())

        assert capsys.readouterr().err == "error: it failed\n"

    def test_colour(self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
        monkeypatch.setattr(_output, "color", "always")

        _output.error("it failed", hint="do this about it")

        assert capsys.readouterr().err.splitlines() == [
            "\x1b[1;31merror\x1b[0m\x1b[1m:\x1b[0m it failed",
            "",
            f"{HINT} do this about it",
        ]


@pytest.mark.parametrize(
    ("hint", "expected"), [(None, ()), ("one", ("one",)), (["one", "two"], ("one", "two")), ((), ())]
)
def test_error_hints(hint: str | list[str] | None, expected: tuple[str, ...]) -> None:
    error = Error("it failed", hint=hint)

    assert (str(error), error.hints) == ("it failed", expected)
