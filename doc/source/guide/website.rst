Creating Website Pages
======================

The website is generated from files in the content directory. automata processes
three types of files:

- **Markdown** (``.md``) --- converted to HTML, wrapped in a template.
- **HTML** (``.html``) --- variable-interpolated, wrapped in a template, but
  not converted as Markdown, so that its blank lines and indentation are kept
  as they are.
- **Other files** --- copied as-is to the build directory.


Content directory structure
---------------------------

.. code-block:: text

    content/
        index.md
        syllabus.md
        staff.html
        images/
            logo.png
        data/
            grades.csv

The directory structure is preserved in the output. ``content/index.md``
becomes ``_build/index.html``, ``content/syllabus.md`` becomes
``_build/syllabus.html``, and ``content/images/logo.png`` is copied to
``_build/images/logo.png``.

Some files are not published:

- Hidden files and directories, whose names start with ``.`` (``.DS_Store``,
  ``.git/``), except ``.nojekyll`` and ``.well-known/``. List others to
  publish in ``website.include_hidden`` (see :doc:`configuration`).
- Editor lock and backup files: ``.#name`` and ``name~``.
- Symlinks to nothing. Other symlinks are followed, so a symlink to a
  directory publishes what is in it (a symlink to a directory that contains
  it is not followed again).

Two files can't become the same file in the built site, and names that
differ only in case count as the same, since they are the same file on a
case-insensitive filesystem such as macOS's: ``Notes.md`` and ``notes.html``
are an error. So is a file that would become a file the exported materials are
written to, such as ``content/materials/hw/hw01/hw.pdf``.

Materials can't be in the content directory, since everything in it is copied
into the site: a ``collection.yaml`` or ``publication.yaml`` under it is an
error (``automata check`` reports it too). Keep the materials elsewhere in the
project; their artifacts are copied into the site's ``materials/`` directory
(``website.materials_directory_name``) when they are released.


Template syntax
---------------

Pages use Jinja2 syntax with custom delimiters:

- ``${ expression }`` for variable interpolation
- ``{% ... %}`` for control flow (if, for, etc.)

Nothing else is special. In particular, pages have no Jinja comments: ``{#``
and ``#}`` are kept as written, so a MathJax macro's ``{#1}`` is safe.

Because ``${`` starts an expression, displayed math that begins with a brace,
``$${x}$$``, is read as one. Write it between ``\[`` and ``\]`` instead (in
Markdown, ``\\[`` and ``\\]``), or put a space after the opening ``$$``:
``$$ {x}$$``.

A page can include and import the theme's templates (and those of
extensions), for instance to use a macro the theme defines:

.. code-block:: text

    {% import "macros.html" as m %}
    ${ m.badge("New") }

    {% include "parts/note.html" %}

An included or imported template is read with the page's syntax, except that
its Jinja comments are still comments.

Available variables in pages:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Variable
     - Description
   * - ``vars``
     - The ``vars`` dictionary from ``automata.yaml``.
   * - ``course``
     - The ``course`` section of ``automata.yaml`` (``course.name``,
       ``course.title``, ``course.term``, ``course.first_week_start``, ...).
   * - ``materials``
     - The materials universe (collections, publications, artifacts).
   * - ``elements``
     - The elements of the theme and extensions (e.g.,
       ``elements.schedule()``; see `Using elements`_).
   * - ``url_for(path)``
     - Generates a URL respecting the site's ``base_path`` (see
       `The url_for function`_).
   * - ``base_path``
     - The site's base path, as the page sees it: with a relative
       ``base_path`` (``"."``), it is relative to the page (``..`` in a
       page one directory down).
   * - ``current_time``
     - The current datetime (or the time given with ``--current-time``).
   * - ``theme``
     - The theme extension. Its config is ``theme.config``.
   * - ``extensions``
     - All loaded extensions (including the theme), keyed by name. For
       example, ``extensions["practice-problems"].config``.
   * - ``frontmatter``
     - The current page's frontmatter (see below).

A dotted name finds a mapping's key before its methods, as in configuration
files: with ``vars: {items: Bring a pencil}``, ``${ vars.items }`` is
``Bring a pencil``, not the dictionary's ``items`` method. A method is found
when no key has its name, so ``${ vars.keys() }`` and ``{% for key, value in
vars.items() %}`` work for a ``vars`` without such keys.

Example page:

.. code-block:: markdown

    # ${ course.name }

    Welcome to the course website.

    ## Materials

    {% for name, collection in materials.collections.items() %}
    - **${ name }**: ${ collection.publications | length } publications
    {% endfor %}


Markdown
--------

A Markdown page is filled in first and then converted, so what its ``${ ... }``
and ``{% ... %}`` produce is read as Markdown too. The conversion is
`mistune <https://mistune.lepture.com>`_'s, with HTML passed through as it is,
and three directives:

- ``.. toc::`` --- a table of contents of the page's headings (which then get
  ids, ``toc_1``, ``toc_2``, ...).
- ``.. note::``, ``.. warning::``, and the other admonitions (``attention``,
  ``caution``, ``danger``, ``error``, ``hint``, ``important``, ``tip``),
  whose text after ``::`` is the title.
- ``.. details:: Title`` --- a collapsible section; the title can use
  Markdown (by default, it is "Click to expand").

.. code-block:: markdown

    .. warning:: Late submissions

       Homeworks are due at 11:59 PM.

    .. details:: **Solution**

       The answer is 42.

Tables (``| a | b |``) and strikethrough (``~~text~~``) are not converted;
write a table in HTML. Headings have no ids unless the page has a
``.. toc::``.


Frontmatter
-----------

Pages can include YAML frontmatter between ``---`` delimiters, each on a line
of its own at the start of the page (a byte order mark before it, and spaces
after a ``---``, are ignored):

.. code-block:: markdown

    ---
    vars:
      title: "Syllabus"
      author: "Jane Doe"
    template: page.html
    ---

    # ${ frontmatter.vars.title }

    By ${ frontmatter.vars.author }

Frontmatter fields:

- ``vars``: Page-specific variables, accessible via ``frontmatter.vars``.
- ``template``: Which theme template to use. Defaults to ``page.html``. The
  default theme also has ``cards.html``, for a page of cards such as the
  schedule (see :doc:`../extensions/themes`).

Any other key is an error.

Inside the frontmatter, ``vars`` and ``course`` are those of ``automata.yaml``,
as everywhere else, and the frontmatter refers to itself as ``this``, as a
publication does in ``publication.yaml``:

.. code-block:: markdown

    ---
    vars:
      title: "${ course.name } Syllabus"
      heading: "${ this.vars.title } (updated weekly)"
    ---

    # ${ frontmatter.vars.heading }


Using elements
--------------

The theme and extensions provide callable **elements** that generate HTML. The
default theme includes (see `The default theme's elements`_):

- ``elements.schedule(config)`` --- renders a weekly course schedule (see
  :doc:`schedule`).
- ``elements.listing(config)`` --- renders a table of publications.
- ``elements.people(config)`` --- renders a staff directory.
- ``elements.date_pill(config)`` --- renders a date-sensitive label.
- ``elements.button(config)`` --- renders a styled button.

Example:

.. code-block:: markdown

    ---
    template: cards.html
    ---

    ${ elements.schedule() }


.. _configuring-elements:

Configuring elements
^^^^^^^^^^^^^^^^^^^^

An element's configuration comes from one of two places:

- **The call.** ``${ elements.button({"label": "Zoom", "url": "..."}) }`` uses
  exactly the configuration passed. Anything set for the element in
  ``automata.yaml`` is ignored; the two are not merged.
- **automata.yaml.** ``${ elements.schedule() }``, called without a
  configuration, uses ``website.elements.schedule``:

  .. code-block:: yaml

      website:
        elements:
          schedule: !include "schedule.yaml"

  If the element has no entry there, it receives an empty configuration, so
  it renders with its defaults or raises an error naming its missing required
  keys.

Configuring an element that no extension provides (for example, a misspelled
name) is an error.

The configuration in ``automata.yaml`` is checked when the file is read, and a
``${ ... }`` in it is filled in then. Some values are different each time they
are used, such as a listing's ``cell_content``, which is different for each
publication. These are *template fields*: in ``automata.yaml`` they are written
with ``!template`` (see :ref:`interpolation`), and in a configuration passed in
a page, where there is no ``!template``, as ``{"__template__": "..."}``:

.. code-block:: markdown

    ${ elements.listing({
        "collection": "homeworks",
        "columns": [
            {
                "heading": "Homework",
                "cell_content": {"__template__": "HW ${ publication.metadata.number }"}
            }
        ]
    }) }

(The ``${ ... }`` inside the string is not filled in by the page, since it is
part of a string in an expression; the listing fills it in for each
publication.) Writing a template field without ``!template`` or
``__template__``, or another value with it, is an error that says which to
do.


The default theme's elements
^^^^^^^^^^^^^^^^^^^^^^^^^^^^

These are the elements of the default theme other than the schedule, which has
a page of its own (:doc:`schedule`). The examples are from the example course
in ``examples/full-course``: ``listing`` and ``people`` are its entries in
``website.elements`` (the same configuration can be passed in a page instead,
with ``{"__template__": ...}`` in place of ``!template``), and ``date_pill``
and ``button`` are called in its pages.

``listing``
"""""""""""

A table with a row for each publication of a collection, in the order of their
keys (their directory names):

.. literalinclude:: ../../../examples/full-course/automata.yaml
   :language: yaml
   :start-at: listing:
   :end-before: # the course staff
   :dedent: 4

``homeworks.md`` places it with ``${ elements.listing() }``.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Key
     - Description
   * - ``collection``
     - The collection's name. Required.
   * - ``columns``
     - The columns, each with a ``heading`` and a ``cell_content``, a
       template field filled in for each publication (as ``publication``).
       Required.
   * - ``columns[].requires``
     - Optional. What the publication must have for ``cell_content`` to be
       used: ``artifacts`` (names of artifacts it has, so released ones),
       ``metadata`` (keys it has), ``non_null_metadata`` (keys it has, not
       ``null``). A publication without one of them gets
       ``cell_content_if_missing``, a template field, instead. Without
       ``cell_content_if_missing``, ``requires`` has no effect.
   * - ``numbered``
     - Whether the first column numbers the rows. Defaults to ``false``.

``people``
""""""""""

The course staff, in groups, each with a heading:

.. literalinclude:: ../../../examples/full-course/automata.yaml
   :language: yaml
   :start-at: people:
   :end-before: content_directory:
   :dedent: 4

``staff.md`` places it with ``${ elements.people() }``.

Each group has a ``group`` (its heading) and ``members``. Each member has a
``name``, and may have a ``role``, a ``website`` (which the name links to), a
``photo`` and an ``about``, which is HTML. The first letters of a group and of
a role are capitalized (``instructors`` is shown as "Instructors"). ``photo``
is a path in the site, which goes through ``url_for`` (so ``images/jane.svg``
is found from a page in any directory), or a URL, which is used as written.

``date_pill``
"""""""""""""

A date and a text that depends on it: ``text_before`` until the end of
``date``, highlighted on the day itself, and ``text_after`` once it has
passed:

.. literalinclude:: ../../../examples/full-course/website/content/homeworks.md
   :language: markdown
   :start-at: ${ elements.date_pill
   :end-at: }) }

``date``, ``text_before`` and ``text_after`` are required. ``text_class``, the
CSS classes of the text, defaults to ``"text-sm"``. Like everything that
depends on the time, the text changes when the site is next built.

``button``
""""""""""

A link styled as a button, with a ``label`` and a ``url`` (both required):

.. literalinclude:: ../../../examples/full-course/website/content/staff.md
   :language: markdown
   :start-at: ${ elements.button
   :end-at: ${ elements.button

The ``url`` is used as written; pass a path in the site through ``url_for``.


The ``url_for`` function
------------------------

Use ``url_for`` to generate URLs that respect the site's ``base_path``:

.. code-block:: html

    <a href="${ url_for('syllabus.html') }">Syllabus</a>
    <img src="${ url_for('images/logo.png') }">

With the default ``base_path`` of ``"/"``, ``url_for('about.html')`` produces
``/about.html``. With ``base_path: "/course/"``, it produces
``/course/about.html``. With a relative ``base_path``, ``"."``, it produces a
URL relative to the page: ``./about.html`` in ``index.md``, and
``../about.html`` in ``notes/week1.md``, so the site works wherever it is
served from, or opened as files.

A URL with a scheme (``https://...``, ``mailto:...``, in any case) or a
protocol-relative one (``//cdn.example.com/...``) is returned unchanged, so
navigation links can point outside the site.

Artifact paths in ``materials`` already go through ``url_for``, and their
characters that have a meaning in URLs (a space, ``#``, ``?``) are
percent-encoded, so a file named ``hw #1.pdf`` links correctly.


Raw files (no rendering)
------------------------

Files ending in the ``no_render_suffix`` (default: ``.no_render``) are copied
without rendering, with the suffix stripped. Only pages (``.md`` and ``.html``)
are rendered, so this is useful for a page that should be published as it is,
for instance because it contains template syntax that should not be
interpreted:

.. code-block:: text

    content/
        template.html.no_render    -->    _build/template.html
        notes.md.no_render         -->    _build/notes.md

Keep the file's own extension before the suffix: ``notes.no_render`` becomes
``notes``, with no extension, which web servers usually send as a download
rather than show. (A file named just ``.no_render`` is a hidden file, and so is
not published.)
