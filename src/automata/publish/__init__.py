"""Publish strategies for deploying built sites."""

from . import _gh_pages, _git, _rsync
from ._changes import Change, PublishResult
from ._strategy import Strategy

# the built-in strategies, by name. Extensions add theirs (Extension.publishers)
BUILTIN_STRATEGIES: dict[str, Strategy] = {
    "gh-pages": Strategy(_gh_pages.publish, _gh_pages.prepare, check=_gh_pages.check),
    "git": Strategy(_git.publish, _git.prepare, check=_git.check),
    "rsync": Strategy(_rsync.publish, _rsync.prepare, check=_rsync.check),
}

__all__ = ["BUILTIN_STRATEGIES", "Change", "PublishResult", "Strategy"]
