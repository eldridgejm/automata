Agent Reference
=================

This page is intended for AI agents. It summarizes, on one page, what an agent
needs to work on a course that uses automata: the project's layout, every key
of ``automata.yaml``, ``collection.yaml`` and ``publication.yaml``, pages and
their frontmatter, the names each file can use, the built-in elements, and the
commands to run. One of the quickest ways to start using automata with an agent
is to point the agent at this page (see `Telling an agent about automata`_ at
the end for a snippet to include in a course's ``AGENTS.md`` or
``CLAUDE.md``). Each section ends with the page that covers its topic in full.
Those pages are in the same directory as this one: ``automata/docs/`` in the
installed package, or ``doc/source/`` in a checkout of automata's repository.
Three complete example courses are in ``examples/`` beside them
(``simple-course``, ``latex-course`` and ``full-course``, which uses every
feature); the pages include their files by path.

The examples are the files of one small course, each shown with its path. The
recipes are stand-ins (``echo``) for what a course would run (``latexmk -pdf
homework.tex``, ``make``). automata's tests write these files to a project,
check it, build it, and run the console sessions shown, so the examples are
correct as written.


The configuration language
--------------------------

automata's configuration files (``automata.yaml``, ``collection.yaml``,
``publication.yaml``, the files they ``!include``, and page frontmatter) are
YAML, resolved by the smartconfig library. smartconfig adds ``${ ... }``
interpolation (Jinja expressions; **not** Jinja's ``{{ ... }}``, which is kept
as literal text), function calls, and schemas. Don't guess its syntax: read
smartconfig's own cheat sheet, installed with it. Print its path with::

    python -c "import smartconfig, pathlib; print(pathlib.Path(smartconfig.__file__).parent / 'docs' / 'agent_cheatsheet.rst')"

(Run it in the course's environment, e.g. with ``uv run python``.) What
automata adds:

- **Tags are function calls.** A YAML tag ``!name value`` is read as the
  one-key mapping ``{"__name__": value}``, smartconfig's form of a function
  call. So every smartconfig function is available as a tag (``!if``,
  ``!let``, ``!raw``, ``!splice``, ``!template``, ``!use``, ``!list.loop``,
  ``!datetime.parse``, ...), and so is automata's ``!include`` (below). Where
  ``!template`` and ``!use`` go is set by automata (see `Read now, or filled
  in later`_). Error messages name tags by their function names
  (``__splice__``, ``__use__``). A tag applies to the value
  after it, which may be a whole mapping: ``key: !template`` followed by an
  indented block.
- **The root and the names.** In each file, ``${ ... }`` names are looked up
  from that file's root and in its global variables. Which names a file has is
  listed in `Read now, or filled in later`_.
- **Interpolation gives one value.** The result of a ``${ ... }`` is a string,
  converted to the field's type. Inserting a mapping or list is an error: insert one key or
  element, use a filter (``${ vars.topics | join(", ") }``), or copy it whole
  with ``!splice <keypath>``.
- **Date phrases.** A field typed ``date`` or ``datetime`` also accepts a date
  phrase: ``3 days after <date>``, ``2 weeks before <date>``, ``first tuesday,
  thursday after <date>`` (or ``first tuesday or thursday after``), each
  optionally ending ``at HH:MM`` or ``at HH:MM:SS``. A ``datetime`` field needs
  a time: a date alone, or a phrase from a date, is an error. A phrase from a
  datetime keeps its time of day. Elsewhere (``vars``, a field of type
  ``any``) a phrase stays a string, unless written with ``!datetime.parse``.
  YAML dates (``2026-10-23``) and datetimes (``2026-10-02 23:59:00``) are
  read as dates and datetimes, in ``vars`` too.
- **Time zone.** Times without an offset are in ``course.timezone``. A time
  with an offset is converted to it; given to a date field, it is the
  course-local date.
- ``!include path`` is the contents of another YAML file, relative to the
  file that includes it (the path may use ``${ ... }``). It works in
  ``automata.yaml``, ``collection.yaml``, ``publication.yaml`` and the files
  they include. In a collection's template, the path is relative to
  ``collection.yaml``. A cycle of includes is an error. Errors in an included
  file are reported with its own file and line.

Full details: guide/concepts.rst (Variable interpolation),
guide/configuration.rst (Including external files) and guide/materials.rst
(Date phrases); smartconfig's agent_cheatsheet.rst.


The project
-----------

A project is a directory with an ``automata.yaml``. Commands run from it or any
directory inside it (automata searches upward). The example course's files:

.. code-block:: text
    :name: example-course-files

    automata.yaml
    website/schedule.yaml
    website/content/index.md
    website/content/homeworks.md
    homeworks/collection.yaml
    homeworks/homework.txt.template
    homeworks/01/publication.yaml
    homeworks/02/publication.yaml
    lectures/collection.yaml
    lectures/01-intro/publication.yaml
    lectures/02-sorting/publication.yaml
    extensions/head/templates/parts/head-custom.html

**Discovery** walks the project for ``collection.yaml`` and
``publication.yaml`` files. It skips directories whose names start with a dot,
the build directory, the content directory, and those matched by ``ignore``;
it follows symbolic links to directories, walking each directory once.

- A **collection** is a directory with a ``collection.yaml``, named by its path
  relative to the project (``homeworks``). A name ``default``, in any case, is
  an error.
- A **publication** is a directory with a ``publication.yaml`` inside a
  collection, named by its path relative to the collection (``01``, or deeper,
  ``2026/hw01``). A ``publication.yaml`` in no collection belongs to the
  ``default`` collection, which takes any artifacts and has no metadata schema.
- Collections don't nest, publications don't nest, and a collection can't be
  inside a publication.
- Publications are in the order of their keys, compared as text: ``10`` comes
  before ``9``, so number directories with leading zeros (``01``, ``02``, ...).
- A ``collection.yaml`` or ``publication.yaml`` inside the content directory is
  an error, since the content directory is copied into the site as it is.

**A build** (``automata build``) empties the build directory (keeping entries
starting with a dot), discovers the materials, runs the recipes of the
artifacts that are released, copies those artifacts into
``<build_directory>/materials/<collection>/<publication>/<artifact>`` with a
``materials.json``, and renders the pages of the content directory. The site is
static, so a release time takes effect when the site is next built.

Full details: guide/concepts.rst and guide/materials.rst.


``automata.yaml``
-----------------

.. code-block:: yaml
    :caption: automata.yaml

    course:
      name: DSC 10
      title: Principles of Data Science
      term: Fall 2026
      first_week_start: 2026-09-21
      timezone: America/Los_Angeles

    vars:
      first_lecture: 2026-09-22
      first_homework_due: 2026-10-02 23:59:00
      midterm: 2026-10-23
      # a phrase is a date only in a date field, or with !datetime.parse
      final: !datetime.parse 7 weeks after ${ vars.midterm } at 08:00

    extensions:
      - ./extensions/head

    ignore:
      - _previous

    website:
      theme:
        use: default
        config:
          navigation:
            - text: Schedule
              url: index.html
            - text: Homeworks
              url: homeworks.html
      content_directory: website/content
      build_directory: _build
      base_path: "."
      elements:
        schedule: !include website/schedule.yaml
        listing:
          collection: homeworks
          columns:
            - heading: Homework
              cell_content: !template "HW ${ publication.metadata.number }"
            - heading: Due
              cell_content: !template "${ publication.metadata.due.strftime('%b %-d') }"
            - heading: Solution
              cell_content: !template '<a href="${ publication.artifacts["solution.pdf"].path }">PDF</a>'
              requires:
                artifacts: [solution.pdf]
                cell_content_if_missing: !template "Not released yet"

    calendar:
      collections:
        homeworks:
          dates:
            due: !template "HW ${ publication.metadata.number } due"
      events:
        exams:
          dates:
            - label: Midterm
              date: ${ vars.midterm }
            - label: Final
              date: ${ vars.final }

    publish:
      github:
        strategy: gh-pages

``course`` and ``website`` are required; any top-level key not below is an
error. Every key, with its default:

``course`` (required)
    ``name``, ``title``, ``term`` (strings), ``first_week_start`` (a date; each week
    starts on its weekday, and weeks are numbered from it, in the schedule and
    the calendar) and ``timezone`` (an IANA name,
    like ``America/Los_Angeles``) are required. ``first_week_number`` (``1``;
    ``0`` for a course with a week 0), ``instructors`` (a list of strings,
    ``[]``), ``url`` (``null``).

``vars`` (``{}``)
    Anything: values for the rest of the project, as ``${ vars.<key> }``.

``extensions`` (``[]``)
    Each entry is an entry point name (no slash: ``my-extension``), a directory
    path (with a slash: ``./extensions/head``; the extension is named after the
    directory), or ``{use: <name or path>, config: {...}}``. The theme can't be
    listed here.

``ignore`` (``[]``)
    Directories that discovery skips and ``automata serve`` doesn't watch:
    paths relative to the project, which may be globs (``past-*``) and may
    start with ``./``.

``build``
    ``jobs`` (``null``, one per CPU): how many recipes run at once, at least 1.
    The recipes of one publication, or of publications in the same directory,
    still run one at a time, in order. The ``--jobs`` option overrides it.

``website`` (required)
    ``theme`` (required): a name (``default``), a directory path, or ``{use,
    config}``. ``content_directory`` and ``build_directory`` (required): paths
    relative to the project. ``base_path`` (``"/"``; ``"."`` makes every link
    relative, so the site works wherever it is served; ``"/course/"`` for a
    subdirectory). ``materials_directory_name`` (``"materials"``).
    ``clean_build_directory`` (``true``: empty the build directory before each
    build; automata refuses to if it is or contains the project, the content
    directory, materials or an extension, or lies outside the project).
    ``no_render_suffix`` (``".no_render"``: a file ``x.html.no_render`` is
    copied as ``x.html`` without rendering; ``null`` turns it off). ``include_hidden`` (``[]``: hidden files of the content
    directory to publish, as paths or globs; ``.nojekyll`` and
    ``.well-known/`` always are). ``elements`` (``{}``: each element's
    configuration, by name; see `Elements`_).

``calendar`` (optional; ``automata calendar`` is an error without it)
    ``collections``: for each collection, ``dates``, mapping a metadata key
    whose value is a date or datetime to a label (a template, with
    ``publication``, ``vars`` and ``course``; with no label, an entry is
    labeled like ``01 due``), and an optional ``color``. ``events``: groups,
    each with ``dates``, a list of ``{label, date, end}`` (``end`` is the last
    day of an event over several days; a date gives an all-day entry, a
    datetime a timed one), and an optional ``color``. A label of an event is a
    plain value, not a template. A group can't share a name with a collection.

``publish`` (``{}``)
    Targets, by name, each with a ``strategy`` and an optional ``config``.
    ``gh-pages``: ``repository`` (``org/name``, pushed to over SSH; by default
    the project's ``origin``), ``branch`` (``gh-pages``). ``git``: ``url`` or
    ``remote`` (``origin``), not both, and ``branch`` (required). Both also take
    ``message``, ``user_name`` and ``user_email``. ``rsync``: ``host`` and
    ``remote_path`` (required), ``user``, ``delete`` (``true``; must be a real
    boolean). Every other option is a string: quote a branch like ``"2026"``.

Full details: guide/configuration.rst and guide/deployment.rst.


Collections and publications
----------------------------

.. code-block:: yaml
    :caption: homeworks/collection.yaml

    publication_schema:
      required_artifacts: [homework.pdf, solution.pdf]
      metadata_schema:
        required_keys:
          number: {type: integer}
          due: {type: datetime}
      is_ordered: true

    templates:
      artifacts: !template
        homework.pdf:
          recipe: automata resolve . --template ../homework.txt.template > homework.pdf
        solution.pdf:
          recipe: echo "Solution ${ this.metadata.number }" > solution.pdf
          release_time: 1 day after ${ this.metadata.due }

.. code-block:: yaml
    :caption: homeworks/01/publication.yaml

    metadata:
      number: 1
      due: ${ vars.first_homework_due }

    artifacts: !use templates.artifacts

.. code-block:: yaml
    :caption: homeworks/02/publication.yaml

    metadata:
      number: ${ previous.metadata.number + 1 }
      due: 7 days after ${ previous.metadata.due }

    artifacts: !use
      template: templates.artifacts
      overrides:
        solution.pdf:
          ready: false

Homework 2 is due 2026-10-09 23:59, and its solution would be released a day
later, but it isn't ready.

.. code-block:: yaml
    :caption: lectures/collection.yaml

    publication_schema:
      required_artifacts: [slides.pdf]
      optional_artifacts: [notes.pdf]
      metadata_schema:
        required_keys:
          number: {type: integer}
          topic: {type: string}
          date: {type: date}
        optional_keys:
          videos: {type: any, default: []}
      is_ordered: true

.. code-block:: yaml
    :caption: lectures/01-intro/publication.yaml

    metadata:
      number: 1
      topic: Introduction
      date: ${ vars.first_lecture }
      videos:
        - {title: Part 1, url: "https://example.com/1"}

    artifacts:
      slides.pdf:
        recipe: echo "Lecture ${ this.metadata.number }" > slides.pdf
        release_time: ${ this.metadata.date } at 08:00
      notes.pdf:
        path: handwritten/notes.pdf
        missing_ok: true

.. code-block:: yaml
    :caption: lectures/02-sorting/publication.yaml

    metadata:
      number: ${ previous.metadata.number + 1 }
      topic: Sorting
      date: first tuesday, thursday after ${ previous.metadata.date }

    artifacts:
      slides.pdf:
        recipe: echo "Lecture ${ this.metadata.number }" > slides.pdf
        release_time: ${ this.metadata.date } at 08:00

Lecture 2 is on 2026-09-24, the Thursday after lecture 1.

``collection.yaml`` has ``publication_schema`` (required) and
``templates``. Under ``publication_schema``:

- ``required_artifacts`` (required; ``[]`` for none): the artifacts every
  publication must have. ``optional_artifacts`` (``[]``): those it may have.
  ``allow_unspecified_artifacts`` (``false``): allow any others too.
- ``metadata_schema`` (none: the metadata isn't checked): a smartconfig dict
  schema without its ``type``: ``required_keys`` and ``optional_keys``, each
  mapping a key to a schema (``type`` ``string``, ``integer``, ``float``,
  ``boolean``, ``date``, ``datetime``, ``list`` with ``element_schema``,
  ``dict``, or ``any``; ``nullable``; ``default``, only under
  ``optional_keys``), and ``extra_keys_schema`` to allow other keys. A key in
  neither is an error. An optional key without a default is left out.
- ``is_ordered`` (``false``): each publication but the first can use the one
  before it as ``previous``.
- ``templates``: named values shared by the publications, each written with
  ``!template`` (a plain value is an error). A publication pastes one with
  ``!use templates.<name>``, or ``!use {template: templates.<name>, overrides:
  {...}}``, which deep-merges the overrides into it. The pasted value is
  resolved as if written in ``publication.yaml``, so ``this`` in it is the
  publication using it. Interpolating a template (``${ templates.x }``) is an
  error, as is a ``!template`` inside one.

``publication.yaml`` has ``artifacts`` (required; ``{}`` for none) and
``metadata`` (``{}``, checked against the collection's ``metadata_schema``,
with its defaults). No other key is allowed. A publication refers to itself as
``this`` (``${ this.metadata.date }``, not ``${ metadata.date }``).

An artifact's key is the path it is exported to, relative to the
publication's directory in the site (``homework.pdf``, ``data/hw.csv``, or
``problems/`` for a directory); an absolute key, or one with an empty, ``.`` or
``..`` part, is an error. Its keys:

``path`` (the key)
    The file or directory the recipe makes, relative to the publication's
    directory.
``recipe`` (``null``)
    A shell command, run in the publication's directory. Without one, the file
    must exist.
``release_time`` (``null``: released at once)
    A ``datetime``, so with a time. Until then the recipe doesn't run and the
    artifact isn't exported.
``ready`` (``true``)
    ``false`` leaves the artifact out, whatever its release time.
``missing_ok`` (``false``)
    ``true``: no error if the file doesn't exist after building; the artifact
    is left out.

An artifact left out is missing only from its publication's ``artifacts``: the
publication and its metadata are still exported, so the schedule can list a
lecture before its slides are posted.

**Metadata in a material's own files.** ``automata resolve <publication>
--template FILE`` prints *FILE* with each ``${ ... }`` filled in from
``publication``, ``vars`` and ``course``; only ``${ ... }`` is special, so the
file can be LaTeX. A recipe runs it in the publication's directory, which it
names as ``.``:

.. code-block:: text
    :caption: homeworks/homework.txt.template

    Homework ${ "%02d" | format(publication.metadata.number) }, due ${ publication.metadata.due.strftime("%A, %B %-d at %-I:%M %p") }.

A name that isn't defined is an error, never a blank.

Full details: guide/materials.rst.


Read now, or filled in later
----------------------------

A ``${ ... }`` in a configuration file is filled in once, when the file is
read. A value used once per publication (a schedule entry, a table cell, a
calendar label) can't be: it is a **template**, written with ``!template``
after its key, kept as written, and filled in later, each time it is used,
with names of its own (such as ``publication``). In a configuration passed to
an element in a page, where there are no tags, a template is written
``{"__template__": "..."}``.

Which keys are which is fixed by automata, not by the author: a template key
written without ``!template`` is an error that says to add it, and
``!template`` on any other key is an error that says to remove it. Inside a
template, everything is filled in with it, so a ``!template`` inside one is an
error too, except on a key that is a template of its own (``for_each_link``'s
``text`` and ``url``).

The templates, and what each is filled in with:

``templates.<name>`` in ``collection.yaml``
    The names of ``publication.yaml``, once for each ``!use``.
``calendar.collections.<collection>.dates.<key>``
    ``publication``, ``vars`` and ``course``.
The schedule's ``for_each_publication``
    ``publication`` and the render context (below).
The schedule's ``for_each_link.text`` and ``for_each_link.url``
    ``link``, and the names of the ``for_each_publication`` around them.
The schedule's ``extra_primary_activities`` and ``extra_secondary_activities``
    The render context. Each whole list is one template.
The listing's ``columns[].cell_content`` and ``columns[].requires.cell_content_if_missing``
    ``publication`` and the render context.
An extension's element
    What its schema declares with ``template_field``.

Everything else is read when its file is read. The names each place can use:

- ``automata.yaml`` (and files it includes), outside templates: any key of
  ``automata.yaml`` by its full keypath from the root: ``${ vars.midterm }``,
  ``${ course.name }``, ``${ website.base_path }``.
- ``collection.yaml``: ``vars``, ``course``.
- ``publication.yaml``: ``this`` (the publication), ``vars``, ``course``,
  ``previous`` (in an ordered collection, but for the first publication), and
  ``templates`` (only with ``!use``).
- A page's frontmatter: ``this`` (the frontmatter), ``vars``, ``course``.
- A page's body, and the *render context* every element template gets:
  ``vars``, ``course``, ``materials``, ``elements``, ``url_for``,
  ``base_path``, ``current_time``, ``frontmatter``, ``theme``, ``extensions``.
- ``automata resolve --template FILE``: ``publication``, ``vars``, ``course``.

A publication (``publication``, or
``materials.collections["homeworks"].publications["01"]``) has ``metadata``
(its dates are dates, so ``.strftime`` works) and ``artifacts``. In the website
(pages, elements and their templates), ``artifacts`` holds only the artifacts
released and built, each with a ``path`` that is already a URL through
``url_for``. In ``automata resolve --template``, it holds every artifact, each
with its ``release_time``.

Full details: guide/concepts.rst, guide/schedule.rst (Templates) and
extensions/elements.rst (Configuration and template fields).


Pages
-----

.. code-block:: markdown
    :caption: website/content/index.md

    ---
    template: cards.html
    ---

    ${ elements.schedule() }

.. code-block:: markdown
    :caption: website/content/homeworks.md

    ---
    vars:
      title: Homeworks in ${ course.name }
    ---

    # ${ frontmatter.vars.title }

    ${ elements.listing() }

    {% for key, hw in materials.collections.homeworks.publications.items() %}
    - [Homework ${ hw.metadata.number }](${ hw.artifacts["homework.pdf"].path })
      is due ${ hw.metadata.due.strftime("%A, %B %-d") }.
    {% endfor %}

    ${ elements.listing({
        "collection": "lectures",
        "columns": [
            {"heading": "Lecture",
             "cell_content": {"__template__": "${ publication.metadata.topic }"}}
        ]
    }) }

The content directory's files become the site, keeping their paths:
``x.md`` is filled in, converted from Markdown and wrapped in its template, as
``x.html``; ``x.html`` is filled in and wrapped, but not converted; any other
file is copied. Hidden files (but ``.nojekyll``, ``.well-known/`` and
``include_hidden``), editor lock and backup files (``.#x``, ``x~``) and broken
symlinks are not published. Two files that would become the same file,
ignoring case (``Notes.md`` and ``notes.html``), are an error.

- **Syntax.** A page is a Jinja template with ``${ ... }`` for expressions and
  ``{% ... %}`` for statements. Nothing else is special: ``{{ ... }}`` and
  ``{# ... #}`` are kept as written. ``$${x}$$`` starts an expression; write
  ``\[{x}\]`` (``\\[{x}\\]`` in Markdown) or ``$$ {x}$$``. A page can
  ``{% include %}`` and ``{% import %}`` the theme's and extensions'
  templates.
- **Frontmatter**, between ``---`` lines at the top, has only ``vars``
  (``frontmatter.vars`` in the page) and ``template`` (``page.html``; the
  default theme also has ``cards.html``, for the schedule). Any other key is an
  error.
- **Markdown** is mistune's, with HTML passed through and the directives
  ``.. toc::``, ``.. note::`` (and ``warning``, ``tip``, ``important``, ...)
  and ``.. details:: Title``. Tables and ``~~strikethrough~~`` are not
  converted: write tables in HTML.
- **Links.** ``url_for("homeworks.html")`` makes a link that respects
  ``base_path``; a URL with a scheme (``https:``, ``mailto:``) or starting
  ``//`` is kept as it is. Artifact ``path``\ s in ``materials`` already went
  through it.

Full details: guide/website.rst.


Elements
--------

An element is called in a page as ``${ elements.<name>(config) }``. Called
without a configuration, it uses its entry in ``website.elements``, which is
checked when ``automata.yaml`` is read, whether or not a page uses it; called
with one, it uses exactly that one (the two aren't merged). Configuring an
element that no extension provides is an error. The default theme's elements:

``schedule``
~~~~~~~~~~~~

The week-by-week schedule:

.. code-block:: yaml
    :caption: website/schedule.yaml

    week_topics:
      - Introduction
      - Sorting
      - Searching
      - Recursion
      - Midterm

    primary_activity_collections:
      - collection: lectures
        for_each_publication: !template
          title: "Lecture ${ publication.metadata.number }: ${ publication.metadata.topic }"
          start_displaying_on: ${ publication.metadata.date }
          resources:
            - type: artifact_links
              links:
                - text: Slides
                  artifact: slides.pdf
            - type: metadata_links
              title: Videos
              metadata_key_for_links: videos
              for_each_link:
                text: !template "${ link.title }"
                url: !template "${ link.url }"

    secondary_activity_collections:
      - collection: homeworks
        for_each_publication: !template
          title: "Homework ${ publication.metadata.number }"
          start_displaying_on: 6 days before ${ publication.metadata.due }
          due_datetime: ${ publication.metadata.due }
          resources:
            - type: artifact_links
              links:
                - text: Homework
                  artifact: homework.pdf
                - text: Solution
                  artifact: solution.pdf

    extra_primary_activities: !template
      - title: Midterm review
        start_displaying_on: 2 days before ${ vars.midterm }
        resources:
          - type: markdown
            markdown: "Bring your questions. [Homeworks](${ url_for('homeworks.html') })"

    events:
      - name: Midterm
        date: ${ vars.midterm }

    announcements:
      - week: 1
        content: Welcome to ${ course.name }!

- ``week_topics`` (required): one label per week, which also sets the number
  of weeks. The first labels the week of ``course.first_week_start``, numbered
  ``course.first_week_number``.
- ``primary_activity_collections``, ``secondary_activity_collections``
  (required; ``[]`` for none): each ``{collection, for_each_publication}``.
  Primary activities (lectures) are shown prominently, secondary ones
  (homeworks) beside them.
- An **activity** (what ``for_each_publication`` gives, or an entry of
  ``extra_*_activities``): ``title`` (Markdown), ``start_displaying_on`` (a
  date; hidden until then) and ``resources`` (a list, may be empty) are
  required; ``due_datetime`` (shown as "Due ..."), and ``week_range_start``,
  ``week_range_end`` (dates: shown in the current week while between them)
  are optional. It is shown in the week of ``start_displaying_on``.
- A **resource** has a ``type`` and optional ``title`` and ``icon`` (a Lucide
  icon name). ``artifact_links``: ``links`` of ``{text, artifact}``; links to
  artifacts not released are hidden. ``links``: ``links`` of ``{text, url}``.
  ``metadata_links``: ``metadata_key_for_links``, and ``for_each_link`` with
  templates ``text`` and ``url``, filled in for each entry of that metadata
  list as ``link``. ``markdown``: ``markdown``. ``html``: ``html``. The kinds
  of links take a ``style``: ``numbered``, ``bulleted`` or ``buttons``. Extra
  activities can only use ``html``, ``markdown`` and ``links``.
- ``extra_primary_activities``, ``extra_secondary_activities`` (optional):
  each a list of activities, the whole list one template.
- ``week_order``: ``this_week_first`` (default) or ``chronological``;
  anything else is an error when ``automata.yaml`` is read.
- ``events``: ``{name, date}``, shown in their week. An event in none of the
  weeks is a problem ``automata check`` reports.
- ``announcements``: ``{week, content}`` (Markdown), optional ``urgent``
  (``false``) and ``start_displaying_on``. ``week`` must be one of the
  schedule's weeks (``automata check`` reports one that isn't); ``null``
  shows it in the latest week so far.
- ``no_primary_activities_message`` (``"No lectures this week :("``),
  ``primary_activities_not_yet_displayed_message`` (``"Lectures not yet
  posted..."``), each ``null`` for none, and ``no_primary_activities_messages``,
  a list of ``{week, message}`` for one week's own.

``listing``
~~~~~~~~~~~

A table, a row per publication of ``collection``, in order (see the example's
``automata.yaml`` and ``homeworks.md``).
``collection`` and ``columns`` are required; each column has a ``heading`` and
a ``cell_content`` template. A column's ``requires`` (``artifacts``,
``metadata``, ``non_null_metadata``: lists of names) says what a publication
needs for ``cell_content``; one without gets ``cell_content_if_missing``, a
template. ``numbered`` (``false``) numbers the rows.

``people``, ``date_pill``, ``button``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``people`` is a list of groups, each ``{group, members}``; a member has a
``name`` and optional ``role``, ``website``, ``photo`` (a path in the site, or
a URL) and ``about`` (HTML).

``date_pill``: ``date``, ``text_before`` (until the end of the date) and
``text_after`` (after it) are required; ``text_class`` (``"text-sm"``).

``button``: ``label`` and ``url`` (used as written; pass a path in the
site through ``url_for``).

Full details: guide/schedule.rst and guide/website.rst (Using elements).


Themes, extensions and hooks
----------------------------

The theme (``website.theme``) and the extensions each add templates, static
files, elements, pages, publish strategies, hooks and commands. They are
combined theme first, then the extensions in order: a later one's template,
static file or element of the same name wins. The course's own pages and files
win over all of them.

- **The default theme's** ``config`` (all optional): ``short_title`` and
  ``long_title`` (by default ``course.name`` and ``course.title``),
  ``navigation`` (a list of ``{text, url}``; ``text`` is HTML, ``url`` goes
  through ``url_for``), ``rebuild_tailwind`` (``true``: rebuilds its CSS with
  npm after each build; without npm, a warning, and the pre-built CSS),
  ``math`` (``false``; ``true`` loads MathJax) and ``highlight_code``
  (``false``). To add to every page's ``<head>``, override its empty template
  ``parts/head-custom.html``, as the example course's extension does (below).
- **A directory extension** is a directory listed by path, named after it:
  ``templates/`` (templates, by their path inside it), ``static/`` (files
  copied into the site at their path inside it), ``schema.json`` (its config's
  schema), and ``hooks/<hook point>`` files, each a shell command. It runs no
  Python unless it has an ``extension.py``, which exports
  ``make_extension(config)`` (and may export ``schema``) or ``extension``.
  Templates read an extension's config as ``extensions["<name>"].config``, and
  the theme's as ``theme.config``.
- **Hooks.** A ``hooks/`` command runs from the project directory with the
  hook's arguments as JSON on stdin, and ``AUTOMATA_PROJECT_DIR`` and
  ``AUTOMATA_EXTENSION_DIR`` set; a nonzero exit stops the build. The hook
  points: ``on_render_pre`` (before pages are read: the place to generate
  pages into the content directory), ``on_render_post`` (after the site is
  written), ``on_publish_pre``, ``on_publish_post``, ``on_discover_collection``,
  ``on_discover_publication``, ``on_discover_skip``, ``on_build_materials_node``,
  ``on_build_artifact_too_soon``, ``on_build_artifact_not_ready``,
  ``on_build_artifact_missing``, ``on_build_artifact_recipe``,
  ``on_build_artifact_recipe_done``, ``on_build_artifact_success``,
  ``on_build_waiting_for_recipes``, ``on_export_node``, ``on_export_copy``. In
  Python there is also ``on_render_extra_pages``, which adds pages in memory.
- **Commands.** An extension can add commands, run as ``automata <extension>
  <command>``; ``automata --help`` lists them under "Extensions".

.. code-block:: html
    :caption: extensions/head/templates/parts/head-custom.html

    <meta name="robots" content="noindex">

Full details: extensions/overview.rst, extensions/themes.rst,
extensions/hooks.rst and extensions/elements.rst.


Commands
--------

Every command takes ``--help``. An error is one ``Error: ...`` line on stderr,
with exit status 1. Commands that take ``--current-time TIME`` (an ISO time in
the course's time zone, or ``+N``/``-N`` days from now) act as if it were then.

``automata check [--json]``
    Checks everything without building, and reports every problem with its
    file and line: ``automata.yaml`` and the elements' configurations, each
    collection, released artifacts without a recipe whose file is missing,
    each page's frontmatter and syntax, the theme's and extensions' templates,
    and the publish targets' options. Run it after every change. Some mistakes
    are found only by building (a failing recipe, a misspelled name inside a
    template).
``automata status [--verbose] [--json]``
    What is released, scheduled (and when), not ready, left out (``missing_ok``
    with no file: not an error) or missing (an error). Builds nothing.
``automata resolve [TARGET] [--template FILE]``
    Prints the materials (or one collection or publication, by key or path)
    resolved, as JSON, with dates as ``{"__date__": "2026-01-05"}`` and
    datetimes as ``{"__datetime__": "..."}``. With ``--template``, see
    `Collections and publications`_. Builds nothing.
``automata build [--verbose] [--jobs N]``
    Builds the site into the build directory. A failed recipe's error names the
    artifact and shows the end of its output; ``--verbose`` shows all of it.
``automata serve [--port PORT] [--no-open]``
    Builds, serves the site at ``http://127.0.0.1:8000``, and rebuilds when a
    file changes, until stopped. It never exits on its own: run it in the
    background, with ``--no-open``.
``automata calendar [CATEGORY]... [--key KEY] [--all-weeks] [--html FILE] [--pdf FILE] [--ics FILE] [--json]``
    The ``calendar`` section's dates, week by week.
``automata archive [PATH] [--all]``
    Builds the materials into a zip (or a directory), without the website.
    ``--all`` includes those not released or not ready.
``automata pipeline clean|build-materials|export-materials|render-website``
    The build's steps, one at a time, for debugging.
``automata init``
    Creates ``automata.yaml`` and a ``website/`` directory in a directory that
    isn't in a project.
``automata publish [TARGET] [--dry-run] [--json]``
    Builds the site and pushes it to the ``publish`` targets: it changes the
    live site. **Don't run it unless told to**, and ask before running even
    ``--dry-run``, which contacts the targets.

In the example course:

.. code-block:: console

    $ automata check
    No problems found.
    $ automata resolve homeworks/02 --template homeworks/homework.txt.template
    Homework 02, due Friday, October 9 at 11:59 PM.

Full details: reference/cli.rst.


Common mistakes
---------------

- Writing ``{{ x }}``: it is kept as written, in pages and configuration
  alike. Write ``${ x }``.
- Writing ``extra_primary_activities`` or ``extra_secondary_activities``
  without ``!template`` after the key, or ``for_each_publication``, a
  ``cell_content`` or a calendar label without it. These are templates; the
  error says where to add it.
- Writing ``!template`` on a value that isn't a template (an announcement's
  ``content``, an event's label), or inside a template (a collection's
  template, ``for_each_publication``): the error says to remove it.
- Using ``publication``, ``url_for``, ``materials`` or ``elements`` outside a
  template, as in a schedule announcement: these exist only when templates are
  filled in.
- Giving a ``release_time`` (or any ``datetime`` field) a date only:
  ``release_time: ${ this.metadata.date }`` is an error when ``date`` is a
  date. Add a time: ``${ this.metadata.date } at 08:00``.
- Writing ``${ metadata.due }`` in ``publication.yaml``: the publication is
  ``this``. Write ``${ this.metadata.due }``.
- Writing ``${ templates.artifacts }``: a template is pasted with ``!use
  templates.artifacts``.
- Inserting a mapping or list with ``${ ... }``: use one of its keys, a filter,
  or ``!splice``.
- Adding a metadata key that the collection's ``metadata_schema`` doesn't list,
  an artifact that isn't in ``required_artifacts`` or ``optional_artifacts``, a
  key other than ``metadata`` and ``artifacts`` in ``publication.yaml``, or a
  key other than ``vars`` and ``template`` in frontmatter: each is an
  "unexpected extra key" error. Add the key to the schema, or move it (a page's
  title goes under ``vars``).
- Writing a boolean as ``yes``, ``no``, ``on``, ``off`` or ``"false"``: these
  are strings, and an error in a boolean field. Write ``true`` or ``false``.
- Using ``previous`` in a collection without ``is_ordered: true``, or in its
  first publication.
- Numbering publication directories without leading zeros: ``10`` sorts before
  ``9``, so ``previous`` and the listing's order go wrong.
- Leaving a schedule event (a midterm, say) outside the weeks of
  ``week_topics``: it isn't shown, and ``automata check`` reports it. Add a
  week. An announcement for a week the schedule doesn't have fails the build,
  and ``check`` reports it too.
- Expecting a ``vars`` value written as a phrase (``3 days after
  2026-10-01``) to be a date in a page: it is a string. Write a date, or use
  ``!datetime.parse``.
- Writing displayed math as ``$${x}$$`` in a page: ``${`` starts an
  expression.
- Putting a ``collection.yaml`` or ``publication.yaml`` in the content
  directory, or naming a collection ``default``.
- Editing files in the build directory: each build empties it. Change the
  sources and build again.
- Running ``automata serve`` in the foreground (it never exits), or
  ``automata publish`` at all without being told to.


Telling an agent about automata
-------------------------------

A course whose website and materials are built by automata can paste this into
its ``AGENTS.md`` or ``CLAUDE.md``:

.. code-block:: markdown

    ## automata

    This course's website and materials are built by automata, from
    `automata.yaml`, the `collection.yaml` and `publication.yaml` files beside
    the materials, and the pages in the website's content directory. Before
    editing any of these, read automata's agent reference, which is installed
    with the package. Print its path with:

        python -c "import automata, pathlib; print(pathlib.Path(automata.__file__).parent / 'docs' / 'agent_reference.rst')"

    (Run it in the course's environment, e.g. with `uv run python`. If
    automata was installed with `uv tool install`, run it with
    `"$(uv tool dir)/automata/bin/python"`.) The other pages of automata's
    documentation are in the same directory. automata's configuration files
    are resolved by smartconfig, whose syntax (`${...}`, not `{{ }}`; function
    calls; schemas) is in smartconfig's own cheat sheet:

        python -c "import smartconfig, pathlib; print(pathlib.Path(smartconfig.__file__).parent / 'docs' / 'agent_cheatsheet.rst')"

    Run `automata check` after every change. Never run `automata publish`
    unless asked to: it changes the live site.
