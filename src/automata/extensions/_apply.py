"""Applying extensions to hooks, and checks on sets of extensions."""

from __future__ import annotations

from collections.abc import Iterable
from typing import get_type_hints

from ..exceptions import Error
from ._types import Extension


def apply_extension(extension: Extension, hooks: object, priority: int = 0) -> None:
    """Register all of an extension's hooks onto a hooks instance.

    Parameters
    ----------
    extension : Extension
        The extension whose hooks should be registered.
    hooks : object
        A hooks instance (e.g., :class:`automata.hooks.Hooks`) with hook
        point attributes.
    priority : int
        The priority at which to register each hook. Lower values run first.

    Raises
    ------
    automata.exceptions.Error
        If *hooks* does not have a hook point matching a key in
        *extension.hooks*.

    """
    for hook_name, fn in extension.hooks.items():
        hook_point = getattr(hooks, hook_name, None)
        if hook_point is None:
            known = sorted(get_type_hints(type(hooks)))
            raise Error(
                f'Extension "{extension.name}" registers unknown hook '
                f'"{hook_name}". Known hooks: {", ".join(known)}.'
            )
        hook_point.register(priority=priority)(fn)


def apply_extensions(
    extensions: Iterable[Extension],
    hooks: object,
    priority: int = 0,
) -> None:
    """Register several extensions' hooks onto a hooks instance, in order
    (see :func:`apply_extension`)."""
    for extension in extensions:
        apply_extension(extension, hooks, priority=priority)


def all_extensions(extensions: Iterable[Extension]) -> dict[str, Extension]:
    """Return the given extensions, keyed by name.

    Raises
    ------
    automata.exceptions.Error
        If two different extensions have the same name.

    """
    found: dict[str, Extension] = {}
    for extension in extensions:
        existing = found.get(extension.name)
        if existing is not None and existing is not extension:
            raise Error(
                f'Two different extensions are named "{extension.name}". '
                f"Extension names must be unique."
            )
        found[extension.name] = extension
    return found


def check_theme(theme: Extension) -> None:
    """Check that an extension can serve as a theme: it must provide a
    ``page.html`` template.

    Raises
    ------
    automata.exceptions.Error
        If the theme does not provide ``page.html``.

    """
    if "page.html" not in theme.templates:
        raise Error(f'Theme "{theme.name}" does not provide a "page.html" template.')
