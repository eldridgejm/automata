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
differ only in case count as the same, since they are on a case-insensitive
filesystem such as macOS's: ``Notes.md`` and ``notes.html`` are an error. So is
a file that would become a file the exported materials are written to, such as
``content/materials/hw/hw01/hw.pdf``.


Template syntax
---------------

Pages use Jinja2 syntax with custom delimiters:

- ``${ expression }`` for variable interpolation
- ``{% ... %}`` for control flow (if, for, etc.)

Nothing else is special. In particular, pages have no Jinja comments: ``{#``
and ``#}`` are kept as written, so a MathJax macro's ``{#1}`` or a heading id
``{#intro}`` is safe.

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
   * - ``materials``
     - The materials universe (collections, publications, artifacts).
   * - ``elements``
     - Theme-provided callable elements (e.g., ``elements.schedule(...)``).
   * - ``url_for(path)``
     - Generates a URL respecting the site's ``base_path``.
   * - ``current_time``
     - The current datetime (or the overridden time).
   * - ``theme``
     - The theme extension. Its config is ``theme.config``.
   * - ``extensions``
     - All loaded extensions (including the theme), keyed by name. For
       example, ``extensions["practice-problems"].config``.
   * - ``frontmatter``
     - The current page's frontmatter (see below).

Example page:

.. code-block:: markdown

    # ${ vars.course_name }

    Welcome to the course website.

    ## Materials

    {% for name, collection in materials.collections.items() %}
    - **${ name }**: ${ collection.publications | length } publications
    {% endfor %}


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
- ``template``: Which theme template to use. Defaults to ``page.html``.

Inside the frontmatter, ``vars`` are the global variables from
``automata.yaml``, as everywhere else, and the frontmatter refers to itself as
``this``, as a publication does in ``publication.yaml``:

.. code-block:: markdown

    ---
    vars:
      title: "${ vars.course_name } Syllabus"
      heading: "${ this.vars.title } (updated weekly)"
    ---

    # ${ frontmatter.vars.heading }


Using elements
--------------

Extensions provide callable **elements** that generate HTML. The default theme
includes:

- ``elements.schedule(config)`` --- renders a weekly course schedule.
- ``elements.listing(config)`` --- renders a table of publications.
- ``elements.people(config)`` --- renders a staff directory.
- ``elements.date_pill(config)`` --- renders a date-sensitive label.
- ``elements.button(config)`` --- renders a styled button.

Example:

.. code-block:: markdown

    ---
    template: page.html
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


The ``url_for`` function
------------------------

Use ``url_for`` to generate URLs that respect the site's ``base_path``:

.. code-block:: html

    <a href="${ url_for('syllabus.html') }">Syllabus</a>
    <img src="${ url_for('images/logo.png') }">

With the default ``base_path`` of ``"/"``, ``url_for('about.html')`` produces
``/about.html``. With ``base_path: "/course/"``, it produces
``/course/about.html``.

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
rather than show. (A file named just ``.no_render`` is copied as it is.)
