"""Tests of what the wheel contains: the package, its data, and the
documentation's pages, which agents read from the installed package."""

import posixpath
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "doc" / "source"
EXAMPLES = ROOT / "examples"


@pytest.fixture(scope="module")
def wheel_files(tmp_path_factory):
    """The names of the files in a wheel built from this checkout."""
    if shutil.which("uv") is None:
        pytest.skip("needs uv to build the wheel")
    out = tmp_path_factory.mktemp("wheel")
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(out), str(ROOT)],
        check=True,
        capture_output=True,
    )
    (wheel,) = out.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        return set(archive.namelist())


@pytest.mark.integration
def test_the_wheel_has_every_documentation_page_at_automata_docs(wheel_files):
    pages = {
        f"automata/docs/{page.relative_to(DOCS).as_posix()}"
        for page in DOCS.rglob("*.rst")
    }

    assert "automata/docs/agent_cheatsheet.rst" in pages
    assert "automata/docs/guide/configuration.rst" in pages
    assert pages <= wheel_files


@pytest.mark.integration
def test_the_wheel_has_the_examples_at_automata_docs_examples(wheel_files):
    tracked = subprocess.run(
        ["git", "ls-files", "examples"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()

    assert "examples/full-course/automata.yaml" in tracked
    assert {f"automata/docs/{path}" for path in tracked} <= wheel_files


@pytest.mark.integration
def test_the_wheel_has_nothing_else_from_the_documentation(wheel_files):
    docs = {
        name
        for name in wheel_files
        if name.startswith("automata/docs/")
        and not name.startswith("automata/docs/examples/")
    }

    assert all(name.endswith(".rst") for name in docs), sorted(docs)


@pytest.mark.integration
def test_every_literalinclude_in_the_wheel_names_a_file_in_it(wheel_files):
    # so that an agent reading an installed page can open what it includes
    pages = [name for name in wheel_files if name.endswith(".rst")]
    missing = []
    for page in pages:
        source = DOCS / page.removeprefix("automata/docs/")
        for target in re.findall(
            r"^\.\. literalinclude:: (\S+)", source.read_text(), re.M
        ):
            included = posixpath.normpath(
                posixpath.join(posixpath.dirname(page), target)
            )
            if included not in wheel_files:
                missing.append(f"{page}: {target}")

    assert pages
    assert missing == []


@pytest.mark.integration
def test_the_wheel_still_has_the_package_and_its_data(wheel_files):
    assert "automata/__init__.py" in wheel_files
    assert "automata/builtin/themes/default/schema.json" in wheel_files
    assert "automata/builtin/themes/default/templates/page.html" in wheel_files
    assert "automata/init_templates/default/automata.yaml" in wheel_files
    assert not any(
        name.startswith(("src/", "doc/", "examples/")) for name in wheel_files
    )
