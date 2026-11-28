Hook Reference
==============

Extensions register callables on hook points. Hooks are either **observers**
(fire-and-forget) or **pipelines** (transform data through a chain). Each
function in a pipeline is given the args the one before it returned, and must
return args of the same type (often the ones it was given, changed); one that
returns anything else, such as ``None`` because it has no ``return``, is an
error naming it.


Render hooks
------------

These hooks are fired during the render-website step. In order, they are
``on_render_pre``, ``on_render_extra_pages``, and ``on_render_post``. (An
extension's templates, static files, elements and pages aren't hooks but fields
of its ``Extension``; see :doc:`overview`.)

``on_render_pre``
^^^^^^^^^^^^^^^^^

**Type:** Observer

**Signature:** ``(RenderPreHookArgs) -> None``

Called before pages are read from the content directory. ``RenderPreHookArgs``
has ``content_directory`` and ``build_directory``. Because files written to the
content directory at this point are picked up as pages, this is the hook to use
from a shell script that generates pages (for example, a practice-problem
generator)::

    my-extension/
        hooks/
            on_render_pre      # e.g.: python build_problems.py

``on_render_extra_pages``
^^^^^^^^^^^^^^^^^^^^^^^^^

**Type:** Pipeline

**Signature:** ``(RenderExtraPagesHookArgs) -> RenderExtraPagesHookArgs``

Called before pages are rendered. Can add or change ``extra_content``
(additional pages and files to include in the output, held in memory). A
``str`` is a page, keyed by :ref:`page path <extension-page-paths>` as in
an extension's ``pages``; ``bytes`` are written to their path as they are, and
a ``pathlib.Path`` is a file copied to its path. Every key must be a relative
path inside the site (``images/logo.png``, not ``/logo.png`` or
``../logo.png``).

.. code-block:: python

    from automata.hooks import RenderExtraPagesHookArgs

    def add_pages(args: RenderExtraPagesHookArgs) -> RenderExtraPagesHookArgs:
        extra = dict(args.extra_content or {})
        extra["generated.md"] = "# Auto-generated page"
        return RenderExtraPagesHookArgs(
            build_directory=args.build_directory, extra_content=extra
        )

``on_render_post``
^^^^^^^^^^^^^^^^^^

**Type:** Observer

**Signature:** ``(RenderPostHookArgs) -> None``

Called after the website has been written to the build directory. Useful for post-processing (e.g.,
CSS minification, image optimization).

.. code-block:: python

    from automata.hooks import RenderPostHookArgs

    def after_render(args: RenderPostHookArgs) -> None:
        print(f"Website built at {args.build_directory}")


Publish hooks
-------------

Fired by ``automata publish`` (see :doc:`/guide/deployment`):

- ``on_publish_pre`` / ``on_publish_post`` (observers) --- called around each
  target, with ``build_directory`` and ``strategy`` (but not for a dry run).


Materials hooks
---------------

These hooks are fired during material discovery, building, and
exporting. They are primarily used for logging and monitoring.

Discovery hooks (``DiscoverHooks``):

- ``on_discover_collection`` --- called when a collection is found.
- ``on_discover_publication`` --- called when a publication is found.
- ``on_discover_skip`` --- called when a directory is skipped.

Build hooks (``BuildHooks``), fired during the build-materials step, once per
node or artifact (not once per site build):

- ``on_build_materials_node`` --- called when building a collection, publication, or artifact.
- ``on_build_artifact_too_soon`` --- called when an artifact's release time hasn't passed.
- ``on_build_artifact_not_ready`` --- called when an artifact has ``ready: false``.
- ``on_build_artifact_missing`` --- called when an artifact is missing but ``missing_ok: true``.
- ``on_build_artifact_recipe`` --- called just before an artifact's recipe starts.
- ``on_build_artifact_recipe_done`` --- called when an artifact's recipe has
  finished, successfully or not, before its file is checked, with its
  ``returncode`` and ``output`` (stdout and stderr together, or ``null`` if it
  went straight to the terminal, with ``--verbose --jobs 1``).
- ``on_build_artifact_success`` --- called when an artifact has been built.
- ``on_build_waiting_for_recipes`` --- called once, when the build has failed
  (a recipe failed, say) while other recipes are still running, with those
  recipes (``running``, each like ``on_build_artifact_recipe``'s argument):
  no more are started, and the build waits for these to finish before
  raising the failure.

Recipes run several at once (see ``build.jobs`` in :doc:`/guide/configuration`),
but the build hooks are all called from the thread that runs the build, one at
a time, and in the order of the materials, as if the materials were built one
at a time: all but ``on_build_artifact_recipe``, which is called as each recipe
starts, and ``on_build_waiting_for_recipes``, which is called as soon as the
build has failed (so, for example, a later publication's may come before an earlier
one's ``on_build_artifact_success``).

Export hooks (``ExportHooks``):

- ``on_export_node`` --- called when exporting a node.
- ``on_export_copy`` --- called when copying a file.


Hook priority
-------------

Hooks are registered with a ``priority`` (default 0). Lower values run first;
hooks with equal priority run in the order they were registered. ``Automata``
registers the theme's hooks, then the other extensions' hooks, at priority 0
when it is constructed, so hooks registered afterward at priority 0 run after
them. Use a negative priority to run before them:

.. code-block:: python

    @project.hooks.on_render_post.register(priority=-10)
    def my_hook(args):
        ...  # runs before extension hooks (priority 0)


Shell script hooks
------------------

Observer hooks (not pipeline hooks) can register shell scripts. The hook args
are serialized as JSON and piped to the command on stdin:

.. code-block:: python

    project = Automata()
    project.hooks.on_render_post.register_shell_script(
        "cat | jq .build_directory",
        priority=200,
    )
    project.build()

Or from a script that processes the JSON payload:

.. code-block:: python

    project.hooks.on_build_artifact_success.register_shell_script(
        "python notify.py",
        priority=0,
    )

The script receives the hook args as a JSON object on stdin. For example,
``on_render_post`` sends:

.. code-block:: json

    {
        "build_directory": "_build"
    }

Shell scripts can be disabled per-hook with ``allow_shell=False``.

Directory extensions can also provide shell script hooks as files in a
``hooks/`` subdirectory, each named after an observer hook point (see
:doc:`themes`). A file named after anything else is an error when the extension
is loaded. These commands run from the project root (the directory containing
``automata.yaml``), whatever directory automata was started from, so relative
paths in them are relative to the project. Two environment variables are set:

- ``AUTOMATA_PROJECT_DIR`` --- the project root.
- ``AUTOMATA_EXTENSION_DIR`` --- the extension's own directory, for running
  scripts that ship with the extension (e.g.,
  ``sh "$AUTOMATA_EXTENSION_DIR/build.sh"``).

A script hook that exits with a nonzero status stops the build with an error
naming the hook and the extension, e.g. ``Script hook "on_render_pre" of
extension "practice-problems" failed with exit status 1``. The script's output
appears in the terminal as it runs.


Registering hooks in Python
----------------------------

Beyond extensions, hooks can be registered directly on a ``Hooks`` instance:

.. code-block:: python

    from automata import Automata
    from automata.hooks import RenderPostHookArgs

    project = Automata()

    @project.hooks.on_render_post.register()
    def my_hook(args: RenderPostHookArgs) -> None:
        print("Build complete!")

    project.build()
