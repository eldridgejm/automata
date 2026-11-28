"""Regression tests for bugs found in materials discovery, build and export.

Each test is marked xfail(strict=True) until its bug is fixed.
"""

import pathlib

import pytest

from automata.materials import (
    discover,
)


def _write(root: pathlib.Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.mark.xfail(
    strict=True,
    reason="bug: the previous publication's resolved values are interpolated again",
)
def test_raw_value_in_previous_publication_is_not_interpolated_again(tmp_path):
    # given an ordered collection whose first publication keeps ${OUT} literal
    _write(
        tmp_path,
        "labs/collection.yaml",
        "publication_schema:\n  required_artifacts: [lab.pdf]\n  is_ordered: true\n",
    )
    _write(
        tmp_path,
        "labs/01/publication.yaml",
        'artifacts:\n  lab.pdf:\n    recipe: !raw "OUT=lab.pdf; make ${OUT}"\n',
    )
    _write(
        tmp_path,
        "labs/02/publication.yaml",
        "artifacts:\n  lab.pdf:\n    recipe: make lab.pdf\n",
    )

    # when
    universe = discover(tmp_path)

    # then
    publications = universe.collections["labs"].publications
    assert publications["01"].artifacts["lab.pdf"].recipe == "OUT=lab.pdf; make ${OUT}"
    assert publications["02"].artifacts["lab.pdf"].recipe == "make lab.pdf"
