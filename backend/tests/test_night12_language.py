"""Night 12: the language test is the one that was frozen before any change, and the development talks stay right."""
from __future__ import annotations

from pathlib import Path

import pytest

import night12_eval as e12


def test_the_language_test_has_not_been_changed():
    locked = dict(reversed(line.split("  ")) for line in e12.LOCK.read_text(encoding="utf-8").splitlines())
    assert {p.name: e12.digest(p) for p in (*e12.FIXTURES.values(), Path(e12.__file__))} == locked


@pytest.mark.parametrize("which", ["second", "third", "fourth"])
def test_the_later_unseen_sets_have_not_been_changed(which):
    import importlib

    later = importlib.import_module(f"night12_eval_{which}")
    locked = dict(reversed(line.split("  ")) for line in later.LOCK.read_text(encoding="utf-8").splitlines())
    assert {p.name: e12.digest(p) for p in (later.FIXTURE, Path(later.__file__))} == locked
