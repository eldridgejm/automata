Creating a Theme
================

A theme is an extension that provides HTML templates, static files (CSS, JS),
and optionally custom elements: the ``templates``, ``static_files`` and
``elements`` of its ``Extension``. Other extensions' templates, static files
and elements of the same name override the theme's (see
:doc:`overview`).

A theme's elements are subclasses of ``automata.website.Element`` (see
:doc:`elements`). An element that names a ``template`` finds it among the
templates of the theme and the extensions, such as ``elements/badge.html`` in
a theme's ``templates/`` directory.

A site has exactly one theme, set with ``website.theme`` in ``automata.yaml``.
A theme must provide a ``page.html`` template; this is checked when the theme
is loaded.


Theme directory layout
----------------------

The simplest way to create a theme is as a directory:

.. code-block:: text

    my-theme/
        templates/
            page.html        # required: the default page template
            base.html        # optional: base template for inheritance
        static/              # optional: files copied into the site
            static/
                style.css    # becomes static/style.css in the site
        hooks/
            on_render_post   # optional: shell script hooks
        schema.json          # optional: config validation schema

Point ``website.theme`` at the directory with a path containing a slash:

.. code-block:: yaml

    website:
      theme: ./my-theme

When loaded, this directory is converted into an ``Extension`` named after the
directory (here, ``my-theme``), whose ``templates`` and ``static_files`` are
the files in ``templates/`` and ``static/``. A template's name is its path in
``templates/`` (``parts/sidebar.html``). A static file's path in the site is
its path in ``static/``, so ``static/style.css`` would be the site's
``style.css``; putting the theme's files in a ``static/static/`` directory, as
the default theme does, keeps them in the site's ``static/`` directory, apart
from the course's pages.

A directory theme of plain files cannot provide elements or Python hooks. For
those, add an ``extension.py`` to the directory (see
:ref:`extensions-with-python`), or package the theme with a
``make_extension`` function (see `Distributing a theme as a package`_).


Templates
---------

Templates use Jinja2 with custom delimiters:

- ``${ expression }`` for output
- ``{% ... %}`` for control flow
- ``{# ... #}`` for comments (in templates; pages have no comments)

Pages can ``{% include %}`` and ``{% import %}`` templates, for instance a
theme's macros.

As in pages and configuration files, a dotted name finds a mapping's key
before its methods: ``${ vars.items }`` is the key ``items`` of ``vars`` if it
has one, and ``vars.items()`` is the method only if it doesn't. This holds
in page templates and element templates alike.

Templates don't escape what they output, since most of it is HTML (a page's
``content``, an element's output). Escape a value that goes in an attribute
with the ``e`` filter, so that a ``"`` or ``&`` in it doesn't end the
attribute early: ``<img src="${ person.photo | e }" alt="${ person.name | e }">``.
The default theme does this for every value from the configuration that it
puts in an attribute.

The ``page.html`` template is required: it is the template of a page whose
frontmatter names none. A page whose frontmatter has ``template: cards.html``
is wrapped in ``cards.html`` instead, which is then an error if no extension
provides it. Every page template receives:

- ``content`` --- the rendered page content (HTML)
- ``base_url_path`` --- the page's base path, ending in ``/``
- All fields from the render context (``vars``, ``course``, ``materials``,
  ``elements``, ``url_for``, ``current_time``, ``base_path``,
  ``frontmatter``, ``theme``, ``extensions``)

Minimal ``page.html``:

.. code-block:: html

    <!DOCTYPE html>
    <html>
    <head>
        <title>${ theme.config.short_title }</title>
        <link href="${ url_for('static/style.css') }" rel="stylesheet">
    </head>
    <body>
        ${ content }
    </body>
    </html>

Templates can use inheritance:

.. code-block:: html

    {# base.html #}
    <!DOCTYPE html>
    <html>
    <body>
        <header>{% block header %}{% endblock %}</header>
        <main>{% block main %}${ content }{% endblock %}</main>
    </body>
    </html>

    {# page.html #}
    {% extends "base.html" %}
    {% block header %}<h1>${ theme.config.short_title }</h1>{% endblock %}


Theme configuration
-------------------

Themes can define a ``schema.json`` to validate configuration passed by users:

.. code-block:: json

    {
        "type": "dict",
        "required_keys": {
            "short_title": {"type": "string"},
            "long_title": {"type": "string"}
        },
        "optional_keys": {
            "navigation": {
                "type": "list",
                "element_schema": {
                    "type": "dict",
                    "required_keys": {
                        "text": {"type": "string"},
                        "url": {"type": "string"}
                    }
                },
                "default": []
            }
        }
    }

Users pass configuration with ``use`` and ``config``:

.. code-block:: yaml

    website:
      theme:
        use: ./my-theme
        config:
          short_title: "DSC 80"
          long_title: "The Practice and Application of Data Science"

The config is validated even when none is given, so defaults are always
applied and missing required keys are reported.

In templates, the theme is available as ``theme``: its resolved config is
``theme.config`` and its name is ``theme.name``. Every loaded extension
(including the theme) is also available in
``extensions``, keyed by name. Names containing hyphens need bracket syntax:

.. code-block:: html

    {% if extensions["practice-problems"].config.show_answers %}
        ...
    {% endif %}

The ``vars`` variable contains only the ``vars`` section of ``automata.yaml``;
extension config is not placed in it.


Post-generation hooks
---------------------

A directory theme can run shell commands after the website is generated by
placing a file in ``hooks/`` named after the hook point. The file's content is
the command; the hook args are piped to it as JSON on stdin:

.. code-block:: text

    # my-theme/hooks/on_render_post
    echo "Site built at $(jq -r .build_directory)"

Any observer hook point can be used this way. The command runs from the
project root, with ``AUTOMATA_PROJECT_DIR`` and ``AUTOMATA_EXTENSION_DIR`` set,
and a nonzero exit status stops the build (see :doc:`hooks`).

A packaged theme can instead register a Python callable on
``on_render_post`` in ``make_extension``, closing over its config. The
default theme does this to rebuild Tailwind CSS:

.. code-block:: python

    from automata.hooks import RenderPostHookArgs

    def make_extension(config):
        def post_render(args: RenderPostHookArgs) -> None:
            if config["rebuild_tailwind"]:
                ...  # rebuild CSS in args.build_directory

        return Extension(
            name="my-theme",
            templates=templates,
            hooks={"on_render_post": post_render},
            config=config,
        )


Distributing a theme as a package
----------------------------------

1. Create a Python package for the theme.

2. Register the entry point in the ``automata.themes`` group in
   ``pyproject.toml``:

   .. code-block:: toml

       [project.entry-points."automata.themes"]
       my-theme = "my_package.themes.custom"

3. The module must export either ``make_extension(config)``, which returns an
   ``Extension`` built for the given (validated) config, or ``extension``, an
   ``Extension`` that takes no configuration. See :doc:`overview`.

   To reuse the directory layout above, ship ``templates/``, ``static/``, and
   ``schema.json`` as package resources and build the extension from them:

   .. code-block:: python

       # my_package/themes/custom/__init__.py
       from importlib.resources import files
       from automata.extensions import extension_from_directory

       def make_extension(config):
           return extension_from_directory("my-theme", files(__name__), config=config)

   Here ``extension_from_directory`` validates the config against
   ``schema.json`` in the package directory, so the theme's
   ``Extension.config`` (``theme.config`` in templates) is validated, with
   its defaults. ``make_extension`` itself is given the config as written,
   though, unless the module also exports the schema, so code in it that reads
   ``config`` (a hook closing over it, say) should export it, as the default
   theme does:

   .. code-block:: python

       import json

       schema = json.loads((files(__name__) / "schema.json").read_text())

4. To use the built-in elements, import their classes and list them among the
   theme's elements, and provide their templates (``elements/listing.html``,
   ``elements/schedule.html``; see :doc:`elements`):

   .. code-block:: python

       import dataclasses

       from automata.builtin.elements import Listing, Schedule

       def make_extension(config):
           theme = extension_from_directory("my-theme", files(__name__), config=config)
           return dataclasses.replace(
               theme, elements={"listing": Listing, "schedule": Schedule}
           )

5. Users install your package and reference the theme by name:

   .. code-block:: yaml

       website:
         theme:
           use: my-theme
           config:
             short_title: "DSC 80"
             long_title: "The Practice and Application of Data Science"


The default theme
-----------------

The built-in ``default`` theme provides:

- A responsive sidebar layout with Tailwind CSS
- Dark mode toggle
- Mobile-friendly navigation
- Built-in elements: ``schedule``, ``listing``, ``people``, ``date_pill``,
  ``button`` (see :doc:`../guide/website` and :doc:`../guide/schedule`)
- Automatic Tailwind CSS rebuild (requires Node.js)

Configuration, all of it optional:

.. code-block:: yaml

    website:
      theme:
        use: default
        config:
          short_title: "DSC 80"
          long_title: "The Practice and Application of Data Science"
          navigation:
            - text: Home
              url: index.html
            - text: Syllabus
              url: syllabus.html
          rebuild_tailwind: true  # default; set false to skip
          math: false             # default; true loads MathJax
          highlight_code: false   # default; true highlights code blocks

``short_title`` (the browser tab's and the mobile header's title) and
``long_title`` (shown after it above each page) default to ``course.name`` and
``course.title``. ``navigation`` is the sidebar's links (none by default):
each ``url`` goes through ``url_for``, so it can be a path in the site or a
URL outside it, and each ``text`` is HTML, so it can have an icon, as in
``<i data-lucide="home" class="mr-2 text-slate-400"></i> Home``.

``rebuild_tailwind`` rebuilds the theme's CSS after each build, so that the
Tailwind classes used in pages are styled. The first build installs Tailwind
with npm (into ``~/.cache/automata/tailwind/``); without npm, or if the rebuild
fails, the theme's pre-built CSS is used, with a warning.

The theme has two page templates: ``page.html``, the default, which shows the
page as an article, and ``cards.html``, for a page of cards such as the
schedule (choose it with ``template: cards.html`` in a page's frontmatter).
To add to every page's ``<head>`` (a favicon, analytics), override the empty
``parts/head-custom.html`` with an extension's template of that name (see
:doc:`overview`).

``math: true`` loads `MathJax <https://www.mathjax.org>`_ 4, which typesets
math between ``\(`` and ``\)`` inline, and between ``\[`` and ``\]`` or ``$$``
and ``$$`` displayed. (In a Markdown page, Markdown reads ``\(`` as an escaped
``(``, so write ``\\(``, or use ``$$``; an HTML page is not converted as
Markdown.) Displayed math can't begin with a brace right after ``$$``, since
``${`` starts an expression in a page: write ``$${x}$$`` as ``\[{x}\]``
(``\\[{x}\\]`` in Markdown) or as ``$$ {x}$$``. Displayed math that is wider
than the page, as a long equation can
be on a phone, scrolls sideways instead of widening the page.

``highlight_code: true`` loads `highlight.js <https://highlightjs.org>`_ and
highlights each code block that names its language: in Markdown, a fenced
block with a language after its opening backticks (e.g. ``python``), and in
HTML, ``<pre><code class="language-python">``; a block that doesn't name one is
left plain. The colors are GitHub's, light or dark with the
page.

Code blocks have a thin frame, light or dark with the page, and inline code has
no backticks around it (the Tailwind typography plugin would add them).
