Deployment
==========

After running ``automata build``, the build directory (by default,
``_build/``) contains a complete static website that can be deployed to any
static hosting provider.


Local preview
-------------

``automata serve`` builds the site, serves it at ``http://127.0.0.1:8000``,
and rebuilds it whenever a file changes (see :doc:`/reference/cli`).

With ``base_path: "."`` (as ``automata init`` sets it), the site's links are
relative, so the site works wherever it is served from, and
``_build/index.html`` can also be opened directly in a browser. With an
absolute ``base_path``, such as ``"/course/"``, the links start with it, so
the site works only when served under that path, as ``automata serve`` does.


Publishing with ``automata publish``
------------------------------------

``automata publish`` builds the site and deploys it to the targets configured
under ``publish:`` in ``automata.yaml``. Each target names a *strategy* and its
config:

.. code-block:: yaml

    publish:
      github:
        strategy: gh-pages
        config:
          # optional; by default, the project's own repository (its origin)
          repository: dsc-courses/dsc40b-2026-fa
          branch: gh-pages     # default
          # optional; by default, the project's git identity
          user_name: github-actions[bot]
          user_email: github-actions[bot]@users.noreply.github.com
      mirror:
        strategy: git
        config:
          url: https://git.example.edu/dsc40b/site.git
          branch: main         # required
      server:
        strategy: rsync
        config:
          host: example.ucsd.edu
          remote_path: /var/www/dsc40b
          user: deploy         # optional
          delete: true         # default: remove files not in the build

``automata publish`` with no argument publishes to every target, in order;
``automata publish github`` publishes to one. A misspelled target or strategy
is reported before anything is built. So is a misspelled option, a missing
required one, or one of the wrong type, for every built-in strategy.
``delete`` must be ``true`` or ``false`` (YAML reads ``no``, ``off``, and
``"false"`` as strings, and these are errors, not false), and every other
option a string (so a branch named like a number is quoted: ``branch:
"2026"``). ``automata check`` reports these mistakes too, without building
or publishing. It doesn't look anything up, so a remote that doesn't exist,
or a missing git identity, is found only by ``automata publish``.

Built-in strategies:

- ``gh-pages`` --- replaces the contents of a branch (by default,
  ``gh-pages``) of a GitHub repository with the build directory, in a single
  commit (no commit if nothing changed). The repository is ``repository``,
  written ``org/name`` and pushed to over SSH
  (``git@github.com:org/name.git``), or, by default, the project's own
  ``origin``. A separate repository is useful when the course's own is
  private but its site must be public; it needn't be a remote of the
  project's repository, so nothing has to be set up in each clone (or on CI).
  ``repository`` can use ``vars``, e.g. ``${ vars.public_repo }``.
- ``git`` --- the same, for any git repository and branch: ``url`` is the
  repository's URL (e.g. over HTTPS, with a token, or on another host; a
  relative local path is relative to the project), or ``remote`` names one of
  the project's remotes (by default, ``origin``). ``branch`` is required, and
  giving both ``url`` and ``remote`` is an error.

  For both, the whole branch is replaced, so files that must stay on it (such
  as a ``CNAME`` for a custom domain) belong in the site's content. Every file
  in the build is published, even one that a ``.gitignore`` or your global
  git excludes would ignore; a ``.git`` directory anywhere in the build is
  left out (a directory that is a git repository is published as its files);
  and a symlink is published as the file it points to (one that points to
  nothing is an error naming it). The commit is made in a temporary
  repository that ignores your global git hooks, commit signing, and
  line-ending conversion; the rest of your git config (e.g. a credential
  helper) applies to the push. A ``url`` with a token in it (as
  ``https://x-access-token:TOKEN@github.com/org/site.git``) isn't written to
  disk, and errors show it as ``x-access-token:***@...``. The
  commit's ``message`` can be set (by default, "Deploy to GitHub Pages" for
  ``gh-pages`` and "Publish the site" for ``git``), and its author is
  ``user_name``/``user_email`` from the config if given, otherwise the
  project's git identity (``git config user.name`` and ``user.email``), or the
  ``GIT_COMMITTER_NAME``/``GIT_COMMITTER_EMAIL`` environment variables. If none
  is set --- typical on a fresh CI machine --- publishing stops with an error
  saying how to set one; on GitHub Actions, setting ``user_name`` and
  ``user_email`` as above is the simplest fix.

  The config and identity are checked before the site is built, and the
  branch is fetched while it builds; an error fetching it (no network, say)
  is reported once the site is built. The push replaces the branch only if it
  is still as it was fetched, so a commit pushed to it in the meantime isn't
  lost: publishing stops with an error instead, and can be run again.
- ``rsync`` --- mirrors the build directory to ``host:remote_path`` over SSH,
  deleting files on the server that are no longer in the build, so withdrawn
  materials and deleted pages don't linger (unless ``delete`` is ``false``).
  ``remote_path`` is taken as it is, spaces and all; a leading ``~`` or
  ``~user`` is the home directory on the server. ``host`` and
  ``remote_path`` are required; ``user`` is the SSH user (by default, SSH's).
  Requires ``rsync`` to be installed. rsync's progress is printed as it runs,
  and a publish doesn't report which files it changed (a dry run does).

To see what publishing would change without publishing, use ``automata
publish --dry-run``: it builds the site and lists, for each target, the files
that would be added, modified, or deleted (``--json`` gives the list as JSON;
see :doc:`/reference/cli`). It changes nothing where the site is published,
and needs no git identity, so it can run on CI for each pull request. A
publish says what it changed, too.

An extension can add strategies in its ``publishers``, which maps each name to
an ``automata.publish.Strategy``. A strategy's ``publish`` is a function called
as ``publish(build_directory, config, project_directory)``. It returns the
files it changed, as a list of ``automata.publish.Change(status, path)``, where
``status`` is ``"added"``, ``"modified"``, or ``"deleted"`` and ``path`` is
relative to the site's root, or ``None`` if it doesn't say. To support
``--dry-run``, it also takes a ``dry_run`` keyword argument, and when that is
``True``, it publishes nothing and returns the list of changes it would make. A
strategy whose function can't do a dry run says so with ``dry_run=False``.

A strategy can start work that doesn't need the built site before the site is
built, as git fetches its branch: its ``prepare`` is a function called before
building as ``prepare(config, project_directory, dry_run=dry_run)``, that
returns a context manager. ``publish`` is then called with what the context
manager gives (its ``__enter__``'s result) as its ``prepared`` keyword
argument, and the context manager is exited at the end, even if building or
publishing failed.

A strategy's ``check``, if it has one, is called by ``automata check`` as
``check(config)``, and raises ``automata.exceptions.Error`` if the target's
config is wrong (an unknown option, say). It should look nothing up and run
nothing. Without one, ``automata check`` doesn't check the strategy's options.

.. code-block:: python

    from automata.extensions import Extension
    from automata.publish import Change, Strategy

    def publish_to_s3(build_directory, config, project_directory, *, dry_run=False):
        if dry_run:
            return [Change("added", "index.html"), ...]
        ...

    extension = Extension(name="s3", publishers={"s3": Strategy(publish_to_s3)})

An extension's strategy with the name of a built-in one (``gh-pages``, ``git``,
``rsync``) replaces it.


GitHub Pages with GitHub Actions
--------------------------------

Instead of ``automata publish``, GitHub Actions can build the site with
``automata build`` and deploy it with GitHub's own Pages actions. Nothing is
pushed to a branch, so this needs no ``publish`` targets, no git identity, and
no SSH key; the site is deployed from the course's own repository.

1. Create a ``.github/workflows/deploy.yml`` file:

   .. code-block:: yaml

       name: Deploy course website

       on:
         push:
           branches: [main]
         schedule:
           # Rebuild daily at 6am UTC to release scheduled materials
           - cron: "0 6 * * *"
         workflow_dispatch:

       permissions:
         contents: read
         pages: write
         id-token: write

       jobs:
         build:
           runs-on: ubuntu-latest
           steps:
             - uses: actions/checkout@v4

             - uses: actions/setup-python@v5
               with:
                 python-version: "3.14"

             - run: pip install git+https://github.com/eldridgejm/automata

             - run: automata build

             - uses: actions/upload-pages-artifact@v3
               with:
                 path: _build

         deploy:
           needs: build
           runs-on: ubuntu-latest
           environment:
             name: github-pages
             url: ${{ steps.deployment.outputs.page_url }}
           steps:
             - id: deployment
               uses: actions/deploy-pages@v4

2. Enable GitHub Pages in the repository settings (Settings > Pages > Source:
   GitHub Actions).

3. If ``base_path`` in ``automata.yaml`` is absolute, set it to the GitHub
   Pages URL's path (with ``base_path: "."``, nothing needs to be set):

   .. code-block:: yaml

       website:
         base_path: "/my-repo-name/"

``path: _build`` is the build directory; change it if
``website.build_directory`` is something else. If the materials have recipes,
the job must install what they need (LaTeX, say).


Scheduled releases
------------------

The site is static, so a material is released only when the site is next
built and deployed after its release time: the key to scheduled releases is
running ``automata publish`` (or, as above, ``automata build`` and a deploy)
on a schedule. Materials whose ``release_time`` is in the future are left
out. The ``cron`` trigger in the GitHub Actions workflow above rebuilds the
site daily at 6am UTC, so a material can appear up to a day after its release
time; to release materials closer to their release times, run it more often (``"30 * * * *"`` runs it every hour). You can also run it by hand,
from the repository's *Actions* tab (that is what ``workflow_dispatch`` is
for).

``automata status`` shows what is released and what will be, and when, and
``automata publish --dry-run`` what publishing now would change.


Time override
-------------

To preview what the site looks like at a different time::

    # Absolute time
    automata build --current-time "2026-02-15T12:00:00"

    # Relative (5 days in the future)
    automata build --current-time "+5"

    # Relative (3 days in the past)
    automata build --current-time "-3"
