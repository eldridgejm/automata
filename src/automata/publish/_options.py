"""Checking a publish strategy's options."""

from collections.abc import Mapping
from typing import Any

from ..exceptions import Error

# how errors describe the types an option can have
_DESCRIPTIONS = {bool: "true or false", str: "a string"}


def check_options(
    strategy: str, config: Mapping[str, Any], options: Mapping[str, type]
) -> None:
    """Raise if *config* has a key that isn't one of the strategy's *options*,
    or a value that isn't of its option's type (``str`` or ``bool``).

    Without this, a misspelled option (e.g. ``brach`` for ``branch``) would be
    ignored, and its default used instead; and a value YAML reads as another
    type would be misread: ``delete: no`` is the string ``"no"`` (which is
    true), and ``branch: 2026`` a number.
    """
    for key, value in config.items():
        if key not in options:
            raise Error(
                f'The {strategy} publish strategy has no option "{key}". Its options '
                f"are {', '.join(sorted(options))}."
            )
        kind = options[key]
        if not isinstance(value, kind):
            hint = (
                f' (quote it in automata.yaml: "{value}")'
                if kind is str
                and isinstance(value, int | float)
                and not isinstance(value, bool)
                else ""
            )
            raise Error(
                f'The {strategy} publish strategy\'s "{key}" must be '
                f"{_DESCRIPTIONS[kind]}, not {value!r}{hint}."
            )
