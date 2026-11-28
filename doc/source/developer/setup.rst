Development Setup
=================

Prerequisites
-------------

- Python 3.13+
- `uv <https://docs.astral.sh/uv/>`_ (recommended) or pip
- Node.js (optional, for Tailwind CSS rebuilds in the default theme)


Getting started
---------------

Clone the repository and install in development mode::

    git clone https://github.com/eldridgejm/automata.git
    cd automata
    uv sync

This installs automata in editable mode, with the ``dev`` dependency group:
pytest, ruff, mypy, and Sphinx for the docs.


Running checks
--------------

``make checks`` runs them all. One at a time::

    # Lint
    uv run ruff check            # make lint

    # Type check
    uv run mypy src              # make typecheck

    # Run the test suite (excludes integration tests)
    uv run pytest                # make test

    # Run only the integration tests
    uv run pytest -m integration # make integration-test

    # Test coverage
    uv run pytest --cov=src --cov-report=term-missing   # make coverage

``make fix`` applies ruff's fixes. The pre-commit hooks
(``.pre-commit-config.yaml``) also run ``ruff format``; with
`pre-commit <https://pre-commit.com>`_ installed (it isn't a dev
dependency), install them with ``pre-commit install``. See :doc:`testing` for the tests.


Building the docs
-----------------

::

    cd doc
    make html

Open ``doc/build/html/index.html`` in a browser.
