"""Publisher strategy registry."""

from contextlib import AbstractContextManager
from typing import Any, Callable

# A publisher is called as publisher(build_directory, config, project_directory).
# It returns the list of Changes it made, or None if it doesn't report them.
# One that can do a dry run also takes a dry_run keyword argument, and given
# dry_run=True, returns the list of Changes it would make instead of publishing.
#
# A publisher may also have a `prepare` attribute (see `preparer`), for work
# that doesn't need the built site and can be started before it is built (git
# fetches the branch it publishes to). Then, before building, it is called as
# prepare(config, project_directory, dry_run=dry_run), and returns a context
# manager; after building, the publisher is called with what that context
# manager's __enter__ returned as its `prepared` keyword argument; and the
# context manager is exited at the end, whether the build and publish succeeded
# or not. Called without `prepared`, the publisher does the preparation itself.
Publisher = Callable[..., Any]
Prepare = Callable[..., AbstractContextManager[Any]]


def with_prepare(publisher: Publisher, prepare: Prepare) -> Publisher:
    """*publisher*, with *prepare* as its ``prepare`` (see above)."""
    publisher.prepare = prepare  # type: ignore[attr-defined]
    return publisher


def preparer(publisher: Publisher) -> Prepare | None:
    """*publisher*'s ``prepare``, or None if it has none."""
    return getattr(publisher, "prepare", None)


_registry: dict[str, Publisher] = {}


def register(name: str, publisher: Publisher) -> None:
    """Register a publish strategy by name."""
    _registry[name] = publisher


def get(name: str) -> Publisher:
    """Look up a registered publish strategy.

    Raises
    ------
    KeyError
        If no strategy with the given name is registered.

    """
    return _registry[name]


def all() -> dict[str, Publisher]:
    """Return a copy of the full registry."""
    return dict(_registry)
