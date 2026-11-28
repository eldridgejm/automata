Configuration
=============

All configuration lives in ``automata.yaml`` at the project root. The
materials aren't configured here: each collection and publication is described
by a ``collection.yaml`` or ``publication.yaml`` next to it (see
:doc:`materials`).


Top-level structure
-------------------

.. code-block:: yaml

    # The course (required)
    course:
      name: "DSC 80"
      title: "The Practice and Application of Data Science"
      term: "Spring 2026"
      first_week_start: 2026-03-30
      timezone: America/Los_Angeles

    # Variables available throughout the project
    vars:
      office_hours: "Wednesdays, 2-4 PM"

    # Extensions to load (optional)
    extensions:
      - my-extension

    # Directories not searched for materials (optional)
    ignore:
      - _previous

    # How the materials are built (optional)
    build:
      jobs: 4

    # The dates `automata calendar` shows (optional)
    calendar:
      collections:
        ...
      events:
        ...

    # Website generation settings (required)
    website:
      theme: default
      content_directory: content
      build_directory: _build

    # Where `automata publish` deploys the site (optional)
    publish:
      github:
        strategy: gh-pages

Any other top-level key is an error.


``course``
----------

The course (required). It is available everywhere ``vars`` is, as ``course``
(e.g. ``${ course.name }``), and automata uses it: the default theme's titles
are the course's name and title (unless set in the theme's config), and its
weeks are the schedule's and ``automata calendar``'s. Times are in the course's ``timezone``, whatever the
time zone of the machine that builds the site.

.. list-table::
   :widths: 25 15 60
   :header-rows: 1

   * - Key
     - Default
     - Description
   * - ``name``
     - (required)
     - The course's name, e.g. ``"DSC 80"``.
   * - ``title``
     - (required)
     - The course's title, e.g. ``"The Practice and Application of Data
       Science"``.
   * - ``term``
     - (required)
     - The term, e.g. ``"Spring 2026"``.
   * - ``first_week_start``
     - (required)
     - The first day of the first week, e.g. ``2026-03-30``. Each week is
       seven days from it, starting on its weekday (a Monday, here), and weeks
       are numbered from it, in the schedule and in ``automata calendar``
       alike.
   * - ``timezone``
     - (required)
     - The course's time zone, as named in the IANA time zone database, e.g.
       ``America/Los_Angeles``. Times without an offset (release times, due
       dates, ``--current-time``) are in it, a time with an offset (e.g.
       ``2026-01-15T12:00:00-08:00``) is converted to it, and the current time
       is read in it, so that a build on a server in another time zone (such
       as a CI runner on UTC) releases materials when they should be. A time
       with an offset given to a date field (such as
       ``start_displaying_on``) is the course-local date. A time without an
       offset that the clocks skip when daylight saving time starts (such as
       02:30 on the day they jump from 02:00 to 03:00) is an error; one in the
       hour repeated when it ends is the first of the two (give an offset for
       the second). ``--current-time +N`` is the same time of day *N* days
       from now, even across a change.
   * - ``first_week_number``
     - ``1``
     - The first week's number (``0`` for a course with a week 0).
   * - ``instructors``
     - ``[]``
     - The instructors' names.
   * - ``url``
     - ``null``
     - The course's website.


``vars``
--------

A dictionary of variables available for interpolation everywhere: in
``automata.yaml`` itself, in ``collection.yaml`` and ``publication.yaml``
files, and in website pages.

.. code-block:: yaml

    vars:
      office_hours: "Wednesdays, 2-4 PM"
      midterm_date: 2026-04-30

Variables can be nested:

.. code-block:: yaml

    vars:
      gradescope:
        url: https://www.gradescope.com/courses/123456
        code: "ABC123"

Referenced as ``${ vars.gradescope.url }``. (The course's name, title, and
term belong in ``course``.)

A ``${ ... }`` in ``automata.yaml`` can refer to any value in the file by its
keys, such as ``${ vars.midterm_date }``, ``${ course.term }``, or
``${ website.base_path }``. Names that are filled in later, such as
``publication``, can be used only in a template (see :ref:`interpolation`).


``extensions``
--------------

A list of extensions to load, in addition to the theme (which is set with
``website.theme``). Each entry can be:

- **A string** --- an entry point name (no slashes) or a directory path (with
  slashes):

  .. code-block:: yaml

      extensions:
        - my-extension             # entry point
        - ./practice-problems      # local directory

- **A dictionary** with ``use`` and optional ``config``:

  .. code-block:: yaml

      extensions:
        - use: ./practice-problems
          config:
            show_answers: false

Names are looked up in the ``automata.extensions`` entry point group. A
directory extension is named after its directory (``practice-problems``
above). Listing a theme here is an error; use ``website.theme`` instead.

The theme is applied first, then the extensions in order. Later extensions
override earlier ones (and the theme) for templates, static files, and elements
with the same name.

Templates can read an extension's config through ``extensions``, keyed by name
(e.g., ``${ extensions["practice-problems"].config.show_answers }``).


``ignore``
----------

Directories that aren't searched for materials (collections and publications),
for example an archive of a past term's materials whose configuration no
longer resolves. Each is a path relative to the project directory, and may be
a glob; everything inside a matching directory is skipped too. ``automata
serve`` doesn't watch them either. Optional; by default, nothing is ignored.

.. code-block:: yaml

    ignore:
      - _previous          # the directory _previous
      - past-*             # past-2024, past-2025, ...
      - notes/drafts       # only notes/drafts, not drafts elsewhere

A path may also be written with ``./`` (``./_previous``). A symlinked
directory is matched by its own path in the project, not by where it points.

Directories whose names start with a dot (such as ``.git``), the build
directory, and the content directory are always skipped, without being listed
(materials in the content directory are an error; see :doc:`materials`).
``automata serve`` also never watches directories named ``venv``,
``node_modules`` or ``__pycache__``, wherever they are.


``build``
---------

How the materials are built. Optional.

``jobs``
    How many recipes run at once. By default (or ``null``), one per CPU.
    The recipes of one publication run one at a time, in their order, since
    they share a directory (a homework's PDFs, say, are built in the same
    ``_build``); so do the recipes of different publications that run in the
    same directory. Set it to ``1`` to build the materials one at a time, in
    order, for example if a publication's recipe uses something another
    publication's recipe builds, or to watch each recipe's output as it runs
    with ``--verbose``.

    .. code-block:: yaml

        build:
          jobs: 1

    The ``--jobs`` option of ``automata build``, ``serve``, ``publish``,
    ``archive``, and ``pipeline build-materials`` and ``export-materials``
    overrides it (see :doc:`/reference/cli`). However many run at once, the
    same artifacts are built and skipped, and the build hooks fire in the same
    order, but for ``on_build_artifact_recipe`` (see
    :doc:`/extensions/hooks`). If a recipe fails, no more are started, and
    automata waits for those still running to finish (saying which) before
    reporting the failure.


``website``
-----------

Website generation settings:

.. list-table::
   :header-rows: 1
   :widths: 30 15 55

   * - Field
     - Default
     - Description
   * - ``theme``
     - *(required)*
     - Theme to use. A string --- an ``automata.themes`` entry point name
       (e.g., ``"default"``) or a directory path --- or a dict with ``use``
       and ``config`` keys. The theme's config is available in templates as
       ``theme.config``.
   * - ``content_directory``
     - *(required)*
     - Path to the directory containing pages (Markdown, HTML, static files).
       Materials can't be in it: a ``collection.yaml`` or ``publication.yaml``
       under it is an error, since everything in it is copied into the site.
   * - ``build_directory``
     - *(required)*
     - Path to the output directory.
   * - ``clean_build_directory``
     - ``true``
     - Empty the build directory before each build, so it holds only what the
       current build produces. Without this, an artifact that is un-released
       (or a page that is deleted) would stay in the build directory and be
       published again. Top-level entries starting with a dot (e.g., ``.git``)
       are kept. As a safeguard, automata refuses to clean a build directory
       that is or contains the project or content directory; lies outside the
       project or inside the content directory; contains an ``automata.yaml``
       file or course materials (a ``collection.yaml`` or
       ``publication.yaml``, other than copies exported with the materials);
       or is, contains, or lies inside a directory extension. To build outside
       the project, set this to ``false``.
   * - ``materials_directory_name``
     - ``"materials"``
     - Name of the subdirectory within the build directory where materials are
       placed.
   * - ``no_render_suffix``
     - ``".no_render"``
     - Files ending in this suffix (e.g. ``template.html.no_render``) are
       copied without rendering, with the suffix removed. Set to ``null`` to
       disable.
   * - ``include_hidden``
     - ``[]``
     - Hidden files and directories (names starting with ``.``) in the content
       directory to publish, as paths or glob patterns relative to it (e.g.
       ``[.htaccess, "**/.htaccess"]``). Other hidden entries are skipped,
       except ``.nojekyll`` and ``.well-known/``. Everything in an included
       directory is published, except its own hidden entries.
   * - ``base_path``
     - ``"/"``
     - URL base path for the site. Set to ``"."`` for relative URLs, or
       ``"/course/"`` when deploying to a subdirectory.
   * - ``elements``
     - ``{}``
     - Element configurations, keyed by element name. An element called in a
       page without a configuration (e.g., ``${ elements.schedule() }``) uses
       its entry here. See :ref:`configuring-elements`.


``publish``
-----------

Where ``automata publish`` deploys the site: targets keyed by name, each with
a ``strategy`` and its ``config``. Optional; see :doc:`deployment`.


``calendar``
------------

The dates that ``automata calendar`` shows (it is an error to run it without
this section). It has two parts, each optional: ``collections``, whose dates
come from the publications' metadata, and ``events``, dates of their own that
aren't publications (exams without files, holidays, and so on).

Under ``collections``, for each collection, ``dates`` maps metadata keys to
labels: each publication with a date (or date and time) under the key gets an
entry on that day. A label must be written with ``!template``, since it is
filled in for each publication, and can use ``publication``, ``vars`` and
``course``; with no label, the entry is labeled like ``hw01 due``. ``color`` (optional) is the collection's color; otherwise one is
chosen from a palette:

.. code-block:: yaml

    calendar:
      collections:
        lectures:
          dates:
            date: !template "Lecture ${ publication.metadata.number }: ${ publication.metadata.topic }"
        homeworks:
          dates:
            released: !template "HW ${ publication.metadata.number } released"
            due:

Publications without the key are left out. A key that no publication in the
collection has, or a value that isn't a date, is an error.

Under ``events``, events are in named groups. Each group has a list of
``dates``, each with a ``label`` and a ``date``, and optionally a ``color``. A
date (like ``2026-10-26``, or a phrase like ``first monday after
${ vars.start }``) makes an all-day entry; a date and time (like
``${ vars.final_date } at 08:00:00``) a timed one. An all-day event over
several days gives its last day as ``end``:

.. code-block:: yaml

    calendar:
      events:
        exams:
          color: "#e15759"
          dates:
            - label: "Midterm"
              date: ${ vars.midterm_date }
            - label: "Final"
              date: ${ vars.final_date } at 08:00:00
        holidays:
          dates:
            - label: "Thanksgiving break"
              date: 2026-11-26
              end: 2026-11-27

Collections and event groups are the calendar's *categories*: each has its own
color and legend item, and ``automata calendar exams holidays`` shows only the
categories named. So a group can't have the same name as a collection in the
calendar. An event's label is a plain value, read with the rest of
``automata.yaml`` (so it can refer to ``vars`` and ``course``, as in
``"${ course.name } final"``); writing it with ``!template`` is an error.

A mistake in the calendar's shape, such as a misspelled key or a label that
isn't a template, is reported when ``automata.yaml`` is read, by any command.
A mistake inside a label, such as a misspelled name, is reported by
``automata calendar``, with the file and line of the label.


Including external files
------------------------

Use ``!include`` to split configuration across files:

.. code-block:: yaml

    website:
      elements:
        schedule: !include "schedule.yaml"

The value is the included file's contents, read as UTF-8. ``!include`` works in
``automata.yaml``, ``collection.yaml`` and ``publication.yaml``, and in the
files they include. The path may use variables
(``!include "${ vars.shared }"``). A relative path is resolved relative to the
file containing the ``!include``, and included files can include others, but
not themselves: a file that includes itself, directly or through other files,
is an error naming the files. An ``!include`` inside a ``!raw`` value is kept
as written.

``!include "schedule.yaml"`` is shorthand for a mapping with the single key
``__include__``, which can also be written out:

.. code-block:: yaml

    schedule:
      __include__: "schedule.yaml"

An error in an included file is reported with that file and line.

In ``collection.yaml``, an ``!include`` in a template (see
:ref:`templates <collection-templates>`) is relative to ``collection.yaml``
too, though the template is filled in later, for each publication that uses
it. The example course's exams share their policies this way. Since the
template is the include, it is written out, after ``!template``:

.. literalinclude:: ../../../examples/full-course/exams/collection.yaml
   :language: yaml
   :start-at: templates:

and the midterm reads its topics from a file beside its ``publication.yaml``:

.. literalinclude:: ../../../examples/full-course/exams/midterm/publication.yaml
   :language: yaml
   :start-at: metadata:
   :end-before: artifacts:
