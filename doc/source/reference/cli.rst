CLI Reference
=============

Commands can be run from the project root (the directory containing
``automata.yaml``) or from any directory inside it: automata searches upward
from the current directory for ``automata.yaml`` and uses the first one it
finds. When that is not the current directory, it says so::

    $ cd website/content
    $ automata build
    Using project at /path/to/course

If no ``automata.yaml`` is found in the current directory or any parent, the
command prints an error and exits with status 1. Any other error is reported
the same way, as one ``Error: ...`` line on stderr and exit status 1 (with
``--json``, as JSON instead; ``automata check`` reports it as a problem).

Every command takes ``--help``. Run without a command, ``automata`` (or
``automata pipeline``) prints its help. ``automata --install-completion``
installs tab completion for your shell (``--show-completion`` prints it
instead); it completes commands, options, and ``automata publish``'s targets.

Extensions can add commands of their own, grouped under the extension's name
(``automata objectives list``), which ``automata --help`` lists under
"Extensions" (see :ref:`extension-commands`).

A command printing JSON (with ``--json``, and ``automata resolve``) prints only
the JSON on stdout. Everything else it would print goes to stderr: its
progress, and whatever extensions' hooks, script hooks, and recipes print, so
that the output can be piped to a program such as ``jq``.


.. _cli-init:

``automata init``
-----------------

Create a new project in the current directory. Unlike the other commands, it
doesn't need an existing project.

::

    automata init

It creates an ``automata.yaml`` and a ``website`` directory, and says so::

    $ automata init
    Created automata.yaml
    Created website/content/index.md
    Created website/content/syllabus.md
    Created website/schedule.yaml

    Next, fill in the course's details in automata.yaml, and run automata serve to see the website.

The files are::

    automata.yaml           the course, the website, and (commented) examples
    website/
        content/
            index.md        the home page, showing the schedule
            syllabus.md     a page linked from the navigation
        schedule.yaml       the schedule's weeks, events, and announcements

The course's name, title, term, and first week start are placeholders: fill
them in, then run ``automata serve`` to see the site. Nothing else in the
directory is changed, so ``init`` can be run in a directory that already holds
your course materials. If ``automata.yaml`` or ``website`` already exists, or
the directory is inside another project (an ``automata.yaml`` is found in a
parent directory), it prints an error and creates nothing. From Python, this is
:meth:`Automata.init`.


``automata build``
------------------

Run the full pipeline and produce the site in the build directory: clean the
build directory (unless ``website.clean_build_directory`` is false), discover,
build materials, export, and render the website. ``automata publish`` runs this
and then deploys.

::

    automata build [--current-time TIME] [--verbose] [--jobs N]

Options:

- ``--current-time TIME`` --- Override the current time for release-time checks
  and date-based logic. Accepts ISO datetime (``"2026-01-15T12:00:00"``, in the
  course's time zone; one with an offset is converted to it) or relative days
  (``"+5"`` for 5 days in the future, ``"-3"`` for 3 days in the past).
- ``--verbose`` / ``-v`` --- Show each recipe's output. By default it is
  captured: if a recipe fails, the error names the artifact (e.g.
  ``homeworks/01-intro/homework.pdf``), the recipe, its directory, and its exit
  status, followed by the last 30 lines of its output (stdout and stderr
  together). With ``--verbose``, as recipes run at the same time, each
  recipe's output is printed whole once it has finished, in the order of the
  materials; with ``--jobs 1``, it goes to the terminal as the recipe runs.
  ``serve``, ``publish``, ``archive``, ``pipeline build-materials``, and
  ``pipeline export-materials`` accept it too.
- ``--jobs N`` / ``-j N`` --- Run up to ``N`` recipes at once (overriding
  ``build.jobs`` in ``automata.yaml``; by default, one per CPU). The recipes
  of one publication still run one at a time, in order. ``--jobs 1`` builds
  the materials one at a time, in order. If a recipe fails, no more are
  started, and those still running are let finish, rather than stopped
  halfway, which can take a while; automata says which it is waiting for::

      ✗ A recipe failed: waiting for 2 recipes still running to finish
      (lectures/03-time_complexity-pt_II/slides.pdf, lectures/04-expected_time/slides.pdf)…

  Then the failure is reported (if several failed, the first in the order of
  the materials). Interrupted (with
  Ctrl-C), automata stops the recipes running. The other commands that build
  the materials accept it too.

It reports its progress: how many collections and publications were
discovered, how many artifacts were built (and how many by their recipes), how
many were skipped and why (not released yet, not ready, or missing), and how
long the build took::

    → Discovered 4 collections, 40 publications.
    ✓ Built 69 artifacts (69 by their recipes).
    ○ Skipped 11 artifacts: 4 not released yet, 7 not ready.
    ✓ Built the site in _build (1.6 s).

On a terminal, this is in color, and a spinner shows what is happening at the
moment (discovering, building materials, with the count so far and the recipe
running, exporting, or rendering), on a line that each of these replaces when
done. With ``--verbose``, there is no spinner: each recipe is named before its
output instead (as ``▶ Ran the recipe for ...``, or, with ``--jobs 1``, as it
starts, ``▶ Running the recipe for ...``). ``automata publish`` reports the same.


``automata serve``
------------------

Build the site and serve it locally, then rebuild it whenever a file in the
project changes, until stopped with Ctrl-C.

::

    automata serve [--port PORT] [--no-open] [--current-time TIME] [--verbose]
                   [--jobs N]

The site is served at ``http://127.0.0.1:8000`` (or ``--port``/``-p``, from 0
to 65535; 0 picks a free port; a port in use is an error), under
``website.base_path`` if that is an absolute path such as ``/course/``
(``/course`` redirects there), and opened in the default browser once it is
built (unless ``--no-open``)::

    $ automata serve
    Built the site at 10:24:59.
    Serving at http://127.0.0.1:8000/
    Rebuilding when files change. Press Ctrl-C to stop.
    Re-rendered the website at 10:25:03.

Pages reload
themselves after each rebuild. A new or changed page only re-renders the
website, which is quick; any other change (to ``automata.yaml``, the
materials, an extension, or a deleted page) reloads the project and builds
it all. If a build fails, the
error is printed, and shown at the bottom of the open pages, while the last
good build is still served.

Files whose names start with a dot (such as ``.git`` and ``.venv``) are not
watched, and neither are directories named ``venv``, ``node_modules`` or
``__pycache__``, those in ``ignore`` (as it is after the last build, so a
change to it applies at once), or the build directory. Nor are the files a
build writes itself: those in the directories of publications whose recipes
ran (their outputs, logs and other byproducts), and the files that are new
after it. Any other file saved while a build runs (a page, say) is rebuilt
once the build is done; one in a recipe's directory, though, is taken for the
build's, and is rebuilt only when it is next saved.
With ``--current-time``, every build is for that time; otherwise, each is for
the time it runs.


``automata archive``
--------------------

Build the materials, and zip them up (or write them to a directory), with
``materials.json`` describing them. The website, and the build directory, are
untouched.

::

    automata archive [PATH] [--all] [--current-time TIME] [--verbose]
                     [--jobs N]

If ``PATH`` ends in ``.zip``, it is the zip written; by default, one named after
the course in the project directory (e.g. ``dsc-40b-fall-2026-materials.zip``).
The zip's contents are in a folder named like it: each artifact as
``<collection>/<publication>/<artifact>``.

Otherwise, ``PATH`` is a directory, which holds the materials themselves (each
artifact as ``<collection>/<publication>/<artifact>``, and ``materials.json``),
laid out as ``automata pipeline export-materials --to`` writes them, e.g. for a
browsable preview of a branch's materials::

    automata archive --all _preview/materials

An existing directory's contents are replaced, so that withdrawn artifacts
don't linger. To keep from deleting anything else, the directory must be empty
or have been written by ``archive`` or ``export-materials`` (it has a
``materials.json``); otherwise, it is an error, and nothing is built or
changed. So is a ``PATH`` that is a file but not a ``.zip``, a ``.zip`` that
is a directory, one that runs through a file (``notes.txt/out.zip``), or one
that is or contains the project directory.

``--all`` includes the artifacts that are not released yet, or not ready, for
an archive of everything (at the end of a term, say). It reports the build's
progress, as ``automata build`` does, and then what it wrote::

    ✓ Archived 69 artifacts to dsc-40b-fall-2026-materials.zip (48.2 MB).


``automata publish``
--------------------

Build the site, then deploy it to the targets configured under ``publish:`` in
``automata.yaml`` (see :doc:`/guide/deployment`).

::

    automata publish [TARGET] [--dry-run] [--json] [--current-time TIME]
                     [--verbose] [--jobs N]

With no ``TARGET``, publishes to every configured target, in order, and says
what each one changed::

    ✓ Published to github (gh-pages): 3 files changed.
    ✓ Published to server (rsync).

(``nothing changed`` if nothing did; rsync, and an extension's strategy, may
not say.) Each target is reported as soon as it has been published to. If one
fails, publishing stops with an error that names it (``Publish target
"server": ...``): the targets before it were published to, and those after it
weren't. An unknown target or strategy is an error, reported before the site
is built, and so is having no targets (as after ``automata init``, whose
``automata.yaml`` has ``publish: {}``).

``--dry-run`` builds the site, then says what publishing would change, without
publishing: for each target, the files that would be added (``A``), modified
(``M``), or deleted (``D``), relative to the site's root, in order of path::

    Publishing to github (gh-pages) would change 3 files:
      A CNAME
      M index.html
      D materials/homeworks/hw01/old.pdf
    Publishing to server (rsync) would change nothing.

It changes nothing where the site is published (gh-pages and git fetch the
branch, but push nothing; rsync runs with ``--dry-run``), needs no git identity,
and exits with status 0 whether or not anything would change. A target whose
strategy can't do a dry run (an extension's strategy may not) is an error,
reported before the site is built.

``--json``, with or without ``--dry-run``, prints what each target changed (or
would change) as JSON instead (and the rest of the output goes to stderr),
e.g. for a CI job that comments on a pull request::

    {
      "targets": {
        "github": {
          "strategy": "gh-pages",
          "dry_run": true,
          "changes": [
            {
              "status": "added",
              "path": "CNAME"
            },
            {
              "status": "modified",
              "path": "index.html"
            }
          ]
        }
      }
    }

A ``status`` is ``added``, ``modified``, or ``deleted``; ``changes`` is ``null``
for a target whose strategy doesn't report them. An error (including one
loading the project or reading ``--current-time``) is printed as ``{"error":
"..."}``, with status 1; if a target failed, the error names it, and the
targets before it in order were published to.


``automata resolve``
--------------------

Print the materials, resolved, as JSON: every collection and publication,
with their metadata, and every artifact, with its recipe, release time, and
whether it is ready. Builds nothing. It is written as ``materials.json`` is: a
date is ``{"__date__": "2026-01-05"}`` and a datetime
``{"__datetime__": "2026-01-05T23:59:00"}``, so that they can be told from
strings.

::

    automata resolve [TARGET] [--template FILE]

``TARGET`` limits it to one collection or publication: its key (such as
``homeworks`` or ``homeworks/hw01``), or the path of its directory or YAML file
(such as ``homeworks/hw01/publication.yaml``). This is useful for debugging:
it shows each publication fully resolved, with its variables interpolated and
its defaults applied. A key that names nothing is an error. (In Python,
:meth:`Automata.discover` gives all the materials, resolved.)

``--template FILE`` prints, instead of JSON, *FILE* with each ``${ ... }`` in it
replaced by its value, for the publication ``TARGET`` (which must be a
publication, not a collection), e.g. to write a homework's due date into a
file its LaTeX ``\input``\ s (see :ref:`metadata-in-materials`). The expressions
are Jinja's, with ``publication`` (its ``metadata``, and its ``artifacts``,
each with a ``release_time``), ``vars`` and ``course``::

    \newcommand{\duedate}{${ publication.metadata.due.strftime("%A, %B %-d") }}
    \newcommand{\pubnumber}{${ "%02d" | format(publication.metadata.number) }}

Dates and datetimes are Python's, so ``strftime`` formats them. Only ``${ ... }``
is special (Jinja's ``{% ... %}`` and ``{# ... #}`` are not, as LaTeX is full
of ``{%`` and ``{#1}``); the rest of the file, including its last newline, is
printed as it is. A name or key that isn't defined, a syntax error, or a value
misused (such as ``format`` given a string where it needs a number) is an
error, located as ``FILE:LINE``, with exit status 1 and nothing printed on
stdout.


``automata status``
-------------------

Show what is released and what is scheduled to be. It reports what the
materials say, as of now (or ``--current-time``); it doesn't look at any build,
since the site may be built and deployed elsewhere. Builds nothing.

::

    automata status [--verbose] [--json] [--current-time TIME]

Each artifact is *released* (its release time has passed, or it has none, and
it is ready), *scheduled* (its release time is in the future), *not ready*
(``ready: false``), *left out* (``missing_ok: true``, no recipe, and its file
doesn't exist: a build leaves it out, which is not an error, so it is shown
with a neutral ``–``), or *missing* (no recipe, and its file doesn't exist,
which fails the build: ``✗``). The summary gives the number in each state and the next releases (the first five;
it says how many more there are)::

    Artifacts  ● 69 released  ◷ 4 scheduled  ○ 7 not ready

    Next releases
      homeworks/hw05/solution.pdf   Wed 2026-10-28 00:00   in 3 days
      exams/midterm/exam.pdf        Fri 2026-10-30 00:00   in 5 days
      exams/final/exam.pdf          Sun 2026-12-13 00:00   in 7 weeks

``--verbose`` / ``-v`` lists every artifact and its state as well, by
collection. ``--json`` prints the full status as JSON, for programs; an error
is printed as JSON too (``{"error": "..."}``).


``automata calendar``
---------------------

Show week by week the dates in the materials' metadata (for example, each
homework's release and due dates, and each lecture's date), and events of their
own (exams, holidays), as a table in the terminal, or written as an HTML page or
a PDF. Which dates, how they are labeled, and each category's color are set in
the ``calendar`` section of ``automata.yaml`` (see :doc:`/guide/configuration`);
without it, this is an error. Its categories are its collections and event
groups. Builds nothing.

::

    automata calendar [CATEGORY]... [--key KEY]... [--all-weeks]
                      [--from DATE] [--to DATE]
                      [--no-highlight-today] [--html FILE] [--pdf FILE]
                      [--ics FILE] [--json] [--current-time TIME]

Naming categories shows only those (e.g. ``automata calendar exams holidays``),
and ``--key`` (or ``-k``) shows only dates under the named metadata keys (glob patterns),
e.g. ``--key due`` for just the due dates, and no events (nor their legend
items); it may be given more than once. The calendar starts with the
current week; ``--all-weeks`` shows every week, and ``--from`` and ``--to``
(``YYYY-MM-DD``) set the dates shown: ``--to`` alone shows every date up to
it, and a ``--to`` before ``--from`` is an error. The calendar's weeks are the
course's: each row starts on the weekday of ``first_week_start`` (so a course
whose first week starts on a Monday has rows from Monday to Sunday), and week
N has the days of the schedule's week N. Weeks before the first are aligned
the same way, and unnumbered. The calendar is titled with the course's name and term.
``--html``, ``--pdf`` and ``--ics`` write the calendar to files instead of
printing it (``--ics`` as an iCalendar file, which calendar apps can import or
subscribe to; its events keep their identities when dates change, so that a
subscribed calendar updates them, and their UIDs name the course and term,
e.g. ``exams/0@dsc-40b-fall-2026.automata``, so that two courses' calendars
don't clash; use ``--all-weeks`` to include past weeks); ``--json`` prints it as JSON, for programs. Dates
before the current time are shown dimmed, and today is highlighted (unless
``--no-highlight-today``). In the HTML, clicking a category in the legend
hides its dates, or shows them again, and a button switches between light and
dark themes (by default, the system's). In the terminal, upcoming dates are
drawn as rounded pills, whose ends need a `Nerd Font <https://www.nerdfonts.com>`_.
If nothing matches, the message says what was looked for, and over which dates.


``automata check``
------------------

Check the project for problems, without building anything, and report every
problem found, not just the first. Exits with status 1 if there are any.

::

    automata check [--json] [--current-time TIME]

It checks, each on its own:

- ``automata.yaml``, including ``website.elements`` (unknown elements, and
  configurations that don't match their element's schema, such as a
  schedule's ``week_order`` other than ``this_week_first`` or
  ``chronological``, whether or not a page uses them), and, in a schedule
  configured there, events, announcements and
  ``no_primary_activities_messages`` entries in none of its weeks (building
  fails on all but the events, which it doesn't show);
- the materials, one collection at a time, and released artifacts without a
  recipe whose file doesn't exist;
- each page's frontmatter and template syntax;
- the syntax of the theme's and extensions' templates;
- the publish targets: that each has a ``strategy`` that exists and,
  optionally, a ``config`` mapping, and nothing else, and the options in its
  ``config``: their names, their types, and the required ones (for the
  built-in strategies, and an extension's strategy with a ``check``). Nothing
  is looked up, so a missing remote is found only by ``automata publish``.

The problems are listed by area::

    $ automata check
    pages:
      /path/to/course/website/content/notes.md:2: Expected an expression, got 'end of statement block'
    publish:
      publish.mirror: Unknown publish strategy: 'rsink'. Available: gh-pages, git, rsync
    2 problems found.

or, if there are none, ``No problems found.`` Some problems can only be found
by building (a failing recipe, for example). An error loading the project
(in ``automata.yaml``, say) is reported as a problem in the area
``configuration``. ``--json`` prints ``{"problems": [{"area": ..., "message":
...}, ...]}``.


``automata pipeline``
---------------------

Run the stages of the pipeline one at a time, in this order; ``automata
build`` runs them all. Useful for debugging a build.

``automata pipeline clean``
^^^^^^^^^^^^^^^^^^^^^^^^^^^

Empty the build directory, keeping top-level entries whose names start with a
dot (such as ``.git``). Refuses, with an error, if the build directory is or
contains the project or content directory; lies outside the project or inside
the content directory; contains an ``automata.yaml`` file or course materials;
or is, contains, or lies inside a directory extension.

::

    automata pipeline clean

``automata pipeline build-materials``
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Discover and build materials (run recipes, check release times).

::

    automata pipeline build-materials [--current-time TIME] [--verbose]
                                      [--jobs N]

``automata pipeline export-materials``
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Discover, build, and export materials to the build directory.

::

    automata pipeline export-materials [--all] [--to DIR] [--current-time TIME]
                                       [--verbose] [--jobs N]

``--all`` includes the artifacts that are not released yet, or not ready (so
their recipes run too). ``--to DIR`` exports to ``DIR`` instead of the build
directory: each artifact goes to ``DIR/<collection>/<publication>/<artifact>``,
with ``DIR/materials.json`` describing them. Together, they export every
material, for instance to preview them::

    automata pipeline export-materials --all --to _materials

An artifact whose destination would be its own source (``--to .`` from the
project directory, say) is an error, as is a directory artifact with a broken
symbolic link in it, or one to a directory containing it; the error comes
before that artifact's destination is deleted or written.

``automata pipeline render-website``
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Render the website from the materials written by a previous ``automata
pipeline export-materials``. Fails if there are no exported materials (for
example, after ``automata pipeline clean``).

::

    automata pipeline render-website [--current-time TIME]
