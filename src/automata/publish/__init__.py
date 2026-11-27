"""Publish strategies for deploying built sites."""

from . import _registry as registry
from ._changes import Change, PublishResult, supports_dry_run
from ._gh_pages import prepare as _gh_pages_prepare
from ._gh_pages import publish as _gh_pages_publish
from ._git import prepare as _git_prepare
from ._git import publish as _git_publish
from ._rsync import publish as _rsync_publish

# Register builtin strategies
registry.register(
    "gh-pages", registry.with_prepare(_gh_pages_publish, _gh_pages_prepare)
)
registry.register("git", registry.with_prepare(_git_publish, _git_prepare))
registry.register("rsync", _rsync_publish)

__all__ = ["Change", "PublishResult", "registry", "supports_dry_run"]
