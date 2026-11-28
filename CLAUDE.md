# Developing automata

automata builds course websites and materials from a directory of YAML
configuration, Markdown pages and publications. This file is about working on
automata itself. For how it is used, see `doc/source/guide/` and the examples
in `examples/`.

automata runs several UC San Diego data science courses, among them:

- DSC 40B: https://github.com/dsc-courses/dsc40b
- DSC 140A: https://github.com/dsc-courses/dsc140a (may still be on an older
  layout, without an `automata.yaml`)
- DSC 140B: https://github.com/dsc-courses/dsc140b

These repos are private. If you can read them, look at them for real-world
usage: what configuration courses actually write, which features they lean
on, and what a change would break. Read them, but never edit them, build into
them or publish them.

Start with `doc/source/developer/architecture.rst` (a map of `src/automata`
and how a build flows through it) and `doc/source/developer/testing.rst`.

## Workflow

- Work test-first: write the test, see it fail, then implement.
- Commit to `prototype` as `WIP: ...`. Commit only after the maintainer has
  reviewed the change and said to commit. Don't push unless asked.
- `prototype` needs no backwards compatibility. Rename and remove freely, and
  update the docs and examples in the same change.
- `uv run make checks` (ruff, mypy, pytest, integration tests, coverage) must
  pass before a commit. Judge it by its exit status. The pre-commit hook also
  runs `ruff format`, which `make checks` doesn't.
- Inside the Claude Code sandbox `uv` panics ("Attempted to create a NULL
  object"), and pre-commit needs `~/.cache/pre-commit`. Run `uv run ...` and
  `git commit` with the sandbox off.
- Never run `automata publish` against a real remote. Test publishing with a
  local bare git repo or a temporary rsync target.
- After a change to `automata calendar`'s output, regenerate the calendar
  (HTML and PDF) from `examples/full-course` and show it to the maintainer:
  the output is reviewed by eye.

## Style

- `X | Y` unions, PEP 695 `type` aliases, imports at the top of the module, no
  walrus operator.
- NumPy-style docstrings.
- Error messages are for course staff. Say what is wrong, where (file, line
  and key path), and what to do about it.
- In tests, inject dependencies (e.g. a `run=subprocess.run` parameter that
  the test replaces) instead of monkeypatching automata's own modules. A real
  filesystem and real local tools are fine; mark slow tests
  `@pytest.mark.integration`.

## smartconfig

automata's configuration is resolved by smartconfig
(github.com/eldridgejm/smartconfig, pinned by tag in `pyproject.toml`). Its
syntax goes beyond plain YAML: `${...}` interpolation (not Jinja's `{{ }}`),
function calls written as one-key dicts like `{"__list.loop__": {...}}`, and
schemas. Don't guess this syntax. Read smartconfig's agent cheat sheet first,
which is installed with the package. Print its path with:

    uv run python -c "import smartconfig, pathlib; print(pathlib.Path(smartconfig.__file__).parent / 'docs' / 'agent_cheatsheet.rst')"

The other pages of its documentation are in the same directory, and online at
https://eldridgejm.github.io/smartconfig/.

smartconfig was built for automata, and the same person maintains both. So
don't bend automata around smartconfig:

- If a change would be simpler, or only correct, with a change in smartconfig
  (a missing hook, an awkward API, wrong error locations, a type that's too
  loose), say so. Don't build a workaround in automata without asking. Name the
  smartconfig change you would make and why, and let the maintainer decide
  where it goes.
- If automata keeps reaching for something smartconfig doesn't have (the same
  helper written twice, wrapping smartconfig calls to patch their behavior, re-walking
  a resolved config to recover what smartconfig knew), suggest it as a
  smartconfig feature.
- Workarounds usually live in `src/automata/util/resolution.py` and
  `util/yaml.py`. When you touch those, check whether they are still needed.
- Don't edit smartconfig from here. It is its own repo, released by tag, and
  automata picks up a new release by changing the pin and running `uv lock
  --upgrade-package smartconfig`.

## Documentation

- The documentation is Sphinx, in `doc/source/`. `cd doc && uv run make html`
  must build with no warnings.
- `pyproject.toml` ships `doc/source/**/*.rst` in the wheel at
  `automata/docs/` (not `conf.py`, `_static/` or `images/`), and `examples/`
  at `automata/docs/examples/`, so that agents reading the installed package
  find the docs and examples next to the code. `test/test_wheel.py` checks
  this.
- Pages `literalinclude` the examples as `../examples/...`, through the
  symlink `doc/source/examples`, so that the same path works in the repository
  and in the installed package. `test_wheel.py` checks that every include
  resolves in the wheel.
- `doc/source/agent_reference.rst` is a one-page summary for agents working
  on a course, and the package docstring, the README and the docs index point
  to it. Keep it in sync with the code: when a schema (of `automata.yaml`,
  `collection.yaml`, `publication.yaml`, frontmatter or an element), a
  template field, the names available to a file or template, a hook point or
  a CLI command changes, update the agent reference in the same change. Its
  examples are the files of one small course, tested by
  `test/test_agent_reference.py`, as is each mistake in its "Common mistakes".
