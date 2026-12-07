# Copyright (c) 2026-present majelanX and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from types import SimpleNamespace

import pytest

from plane.majelan.github.branch_names import branch_suffix, is_valid_branch_name


def issue(name):
    return SimpleNamespace(name=name, sequence_id=12, project=SimpleNamespace(identifier="MJP"))


def test_suffix_folds_the_title():
    assert branch_suffix(issue("Améliorer l'export CSV (v2) : urgent")) == "MJP-12-ameliorer-l-export-csv-v2-urgent"


@pytest.mark.parametrize("title", ["word " * 24, "x" * 120])
def test_suffix_cuts_long_titles(title):
    slug = branch_suffix(issue(title)).removeprefix("MJP-12-")
    assert 0 < len(slug) <= 50
    assert not slug.endswith("-")


def test_suffix_cuts_at_a_dash():
    assert branch_suffix(issue("word " * 24)) == "MJP-12-" + "-".join(["word"] * 10)


def test_suffix_without_slug():
    assert branch_suffix(issue("!!!")) == "MJP-12"


def test_valid_name():
    assert is_valid_branch_name("feat/MJP-12-add-x")


@pytest.mark.parametrize(
    "name",
    [
        "",
        "a b",
        "/x",
        "x/",
        "x..y",
        "x.lock",
        "x/.y",
        ".x",
        "x.",
        "@{x",
        "x~1",
        "x^",
        "x:y",
        "x?",
        "x*",
        "x[",
        "x\\y",
        "x//y",
        "x\ty",
        "é" * 128,
    ],
)
def test_invalid_names(name):
    assert not is_valid_branch_name(name)


def test_255_bytes_is_the_limit():
    assert is_valid_branch_name("x" * 255)
    assert not is_valid_branch_name("x" * 256)
