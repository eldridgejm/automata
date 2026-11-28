"""Tests of what the wheel contains: the package, its data, and the
documentation's pages, which agents read from the installed package."""

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "doc" / "source"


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
def test_the_wheel_has_nothing_else_from_the_documentation(wheel_files):
    docs = {name for name in wheel_files if name.startswith("automata/docs/")}

    assert all(name.endswith(".rst") for name in docs), sorted(docs)


@pytest.mark.integration
def test_the_wheel_still_has_the_package_and_its_data(wheel_files):
    assert "automata/__init__.py" in wheel_files
    assert "automata/builtin/themes/default/schema.json" in wheel_files
    assert "automata/builtin/themes/default/templates/page.html" in wheel_files
    assert "automata/init_templates/default/automata.yaml" in wheel_files
    assert not any(name.startswith(("src/", "doc/")) for name in wheel_files)
