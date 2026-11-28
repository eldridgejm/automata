"""Publish strategies: how a built site is published."""

import dataclasses
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any


@dataclasses.dataclass(frozen=True)
class Strategy:
    """A way to publish a built site, named by a publish target's
    ``strategy``.

    Attributes
    ----------
    publish : Callable
        Called as ``publish(build_directory, config, project_directory)``,
        where *config* is the target's ``config``. It returns the list of
        :class:`Change` it made, or None if it doesn't report them. If
        *dry_run* is true, it also takes a ``dry_run`` keyword argument, and
        given ``dry_run=True`` returns the list of Changes it would make
        instead of publishing. If *prepare* is given, it also takes a
        ``prepared`` keyword argument (see *prepare*).
    prepare : Callable | None
        Work that doesn't need the built site and can be started before it is
        built (git fetches the branch it publishes to), or None. Before
        building, it is called as ``prepare(config, project_directory,
        dry_run=dry_run)``, and returns a context manager; after building,
        *publish* is called with what that context manager's ``__enter__``
        returned as its ``prepared`` keyword argument; and the context manager
        is exited at the end, whether the build and publish succeeded or not.
        Called without ``prepared``, *publish* does the preparation itself.
    dry_run : bool
        Whether *publish* can do a dry run (see *publish*).
    check : Callable | None
        Checks a target's ``config`` without publishing, looking anything up,
        or running anything, or None. Called as ``check(config)`` by
        ``automata check``, it raises :class:`automata.exceptions.Error` if
        the config is wrong (an unknown option, say). A strategy without one
        has its options checked only when it publishes.

    """

    publish: Callable[..., Any]
    prepare: Callable[..., AbstractContextManager[Any]] | None = None
    dry_run: bool = True
    check: Callable[[dict[str, Any]], None] | None = None
