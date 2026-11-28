Creating Custom Elements
========================

Elements are Python classes that generate HTML. An extension lists them in its
``elements``, and they become available in pages as
``${ elements.my_element(config) }``.


Writing an element
------------------

An element is a subclass of ``Element`` from ``automata.website``. It declares
a ``schema``, and either names a Jinja2 ``template`` or overrides ``render``:

.. code-block:: python

    from automata.website import Element

    class Badge(Element):
        schema = {
            "type": "dict",
            "required_keys": {"label": {"type": "string"}},
            "optional_keys": {"tone": {"type": "string", "default": "info"}},
        }
        template = "elements/badge.html"

The template (provided by the theme or extension):

.. code-block:: html

    <span class="badge badge-${ element_config.tone }">
        ${ element_config.label }
    </span>

``schema`` is the smartconfig schema of the element's configuration, or
``{"type": "any"}`` if it takes any configuration. An element always receives
its configuration resolved against it, with types converted and defaults filled
in. Its entry in ``website.elements`` is resolved when the project is loaded,
and a configuration passed in a page when the page calls the element (see
:ref:`element-configuration`). An element class without a schema is an error.

The template is given the configuration as ``element_config``, the render
context as ``context``, the render context's fields (``vars``, ``course``,
``url_for``, ``materials``, ...), and whatever ``template_vars(config)``
returns (nothing by default). It may use the ``md_to_html`` filter, which
renders a Markdown string as HTML (a single paragraph without its ``<p>``, so
that it can go inline). Each line of the rendered template has its leading
whitespace removed, so that the Markdown renderer doesn't read indented HTML as
a code block, except inside ``<pre>``, whose indentation is kept.

An element that has no template overrides ``render(config)``, which returns
the element's HTML:

.. code-block:: python

    class Greeting(Element):
        schema = {
            "type": "dict",
            "optional_keys": {"name": {"type": "string", "default": "World"}},
        }

        def render(self, config):
            return f'<p class="greeting">Hello, {config["name"]}!</p>'

Usage in a page:

.. code-block:: markdown

    ${ elements.greeting({"name": "Students"}) }


.. _element-configuration:

Configuration and template fields
---------------------------------

An element's entry in ``website.elements`` is resolved against its schema once,
when the project is loaded: ``automata.yaml`` is read a second time, once the
theme and extensions (and so the elements) are known. Types are converted,
defaults filled in, and mistakes reported with their file and line, whether or
not a page uses the element. A ``${ ... }`` in a value is filled in then, from
``automata.yaml`` (``vars``, ``course``, and so on), and the value isn't
filled in again when the element is rendered. A configuration passed in a page,
as in ``${ elements.badge({"label": "New"}) }``, is resolved when the page
calls the element, and an error in it is reported as one in "the configuration
passed to elements.badge".

A value that can only be known when the element is rendered (because it uses
``publication``, say, or ``url_for``) is a *template field*, declared in the
schema with ``template_field(inner, parameters=())`` from
``automata.website``. Its value must be written with ``!template``; without it,
reading ``automata.yaml`` fails with an error saying to add it. Every other
field is plain: it is read when ``automata.yaml`` is read, and a ``!template``
on it is an error. In a configuration passed in a page, a template field is
written ``{"__template__": "..."}`` instead (for the ``deadlines`` element
below):

.. code-block:: markdown

    ${ elements.deadlines({
        "collection": "homeworks",
        "label": {"__template__": "HW ${ publication.metadata.number }"}
    }) }

``inner`` is the schema of the filled-in value (``{"type": "string"}``,
``{"type": "date"}``, ...). ``parameters`` are the names the template is given
besides the render context's, which every template field gets: ``materials``,
``url_for``, ``elements``, ``current_time``, ``vars``, ``course``,
``base_path``, ``frontmatter``, ``theme`` and ``extensions``
(``automata.website.RENDER_CONTEXT_NAMES``). Further keyword arguments, such as
``nullable`` and ``default``, are added to the schema. In the resolved
configuration, a template field is a ``smartconfig.types.Template``.
``evaluate(template, context, **parameters)`` fills it in with the render
context's fields and the given parameters. A mistake in the template raises
``automata.util.resolution.TemplateError``, located where the template was
written.

``inner`` can be a whole mapping or list, so one template can hold a whole
block of configuration, as the schedule's ``for_each_publication`` does. Its
structure (keys, types of entries, dynamic schemas) is checked when
``automata.yaml`` is read; its ``${ ... }`` and its conversions (a string to a
date, say) when it is evaluated. A template field inside ``inner`` is a
template of its own, written with its own ``!template``. Evaluating the outer
template gives a ``Template`` there, which sees the outer template's parameters
(and the render context's names) with the values of that evaluation. So its
schema is a plain smartconfig template schema, ``{"type": "template",
"schema": ..., "parameters": [...]}``, whose parameters are only its own, and
it is filled in with ``automata.util.resolution.evaluate_template(template,
{name: value, ...})``, given only those.

For example, an element listing a collection's deadlines, with a label for
each publication:

.. code-block:: python

    from automata.website import Element, evaluate, template_field

    class Deadlines(Element):
        template = "elements/deadlines.html"
        schema = {
            "type": "dict",
            "required_keys": {
                "collection": {"type": "string"},
                # different for each publication, so always a template
                "label": template_field({"type": "string"}, ("publication",)),
            },
            "optional_keys": {
                # plain: read when automata.yaml is read
                "heading": {"type": "string", "default": "Deadlines"},
            },
        }

        def template_vars(self, config):
            collection = self.context.materials.collections[config["collection"]]
            return {
                "heading": config["heading"],
                "labels": [
                    evaluate(config["label"], self.context, publication=publication)
                    for publication in collection.publications.values()
                ],
            }

configured with:

.. code-block:: yaml

    website:
      elements:
        deadlines:
          collection: homeworks
          heading: "${ course.name } deadlines"
          label: !template "HW ${ publication.metadata.number }: ${ publication.metadata.due }"

A few rules follow from templates being smartconfig templates:

- A template is filled in only with its parameters: it can't refer to the
  configuration's other keys, nor to other names of ``automata.yaml`` except
  through ``vars`` and ``course``.
- A template whose value is a mapping can refer to its own keys by name, so its
  top-level keys can't be named like a parameter (``publication``, ``vars``,
  ``url_for``, ...). Such a key is an error when ``automata.yaml`` is read.
- Inside a template, a ``!template`` is allowed only on a template field of
  ``inner`` (see above); on any other field it is an error, which says that the
  template around it is already filled in as a whole.
- A ``${`` in a filled-in value (a publication's metadata, say) is not filled
  in again.
- In an element whose schema is ``{"type": "any"}``, a ``!template`` value is
  a template with no parameters, which ``evaluate`` can't fill in. Declare a
  template field for it instead.


Registering elements as an extension
-------------------------------------

An extension's ``elements`` maps each element's name to its class:

.. code-block:: python

    from automata.extensions import Extension

    my_elements = Extension(
        name="my-elements",
        elements={"greeting": Greeting, "badge": Badge},
    )

If the module exports it as ``extension`` and registers it in the
``automata.extensions`` entry point group, users can list it under
``extensions`` in ``automata.yaml``.


Registering elements from a theme
---------------------------------

A theme lists its elements the same way, whether its own or imported from
another package. To combine this with the directory layout, replace the
elements of the extension built by ``extension_from_directory``:

.. code-block:: python

    # my_theme/__init__.py
    import dataclasses
    from importlib.resources import files

    from automata.extensions import extension_from_directory
    from my_elements import Badge

    from ._greeting import Greeting

    def make_extension(config):
        ext = extension_from_directory("my-theme", files(__name__), config=config)
        return dataclasses.replace(
            ext, elements={"greeting": Greeting, "badge": Badge}
        )

A directory extension loaded by path (e.g., ``./my-theme``) can provide
elements only from an ``extension.py`` file (see
:ref:`overview <extensions-with-python>`); an ``elements/`` subdirectory on its
own is not loaded.


Element context
---------------

All elements receive a Jinja2 environment and a ``RenderContext`` on
construction, once for each page, so the context is the page's. This gives
access to:

- ``self.context.materials`` --- the materials universe
- ``self.context.vars`` --- the ``vars`` section of ``automata.yaml``
- ``self.context.course`` --- the ``course`` section of ``automata.yaml``
- ``self.context.url_for`` --- URL generation
- ``self.context.current_time`` --- the current datetime
- ``self.context.base_path`` --- the site's base URL path, as the page sees it
- ``self.context.frontmatter`` --- the page's frontmatter (e.g.,
  ``self.context.frontmatter.vars``)
- ``self.context.elements`` --- the other elements, bound to the page (e.g.,
  ``self.context.elements["button"]({"label": ..., "url": ...})``)
- ``self.context.theme`` --- the theme ``Extension`` (e.g.,
  ``self.context.theme.config``)
- ``self.context.extensions`` --- all loaded extensions, keyed by name
- ``self.jinja_env`` --- the Jinja2 environment (for rendering templates)


Builtin elements
----------------

automata ships with two reusable element classes, which a theme imports and
lists among its elements (for example, ``elements={"listing": Listing,
"schedule": Schedule}``):

- ``automata.builtin.elements.Listing`` --- the ``listing`` element, which
  renders a table of publications from a collection.
- ``automata.builtin.elements.Schedule`` --- the ``schedule`` element, which
  renders a week-by-week course schedule.

The default theme lists both, and also provides ``button``, ``date_pill``, and
``people`` elements (see :doc:`../guide/website` and :doc:`../guide/schedule`
for their configuration).

The classes compute what to show; the HTML comes from templates that the theme
provides: ``elements/listing.html`` and ``elements/schedule.html``. A theme
that lists one of these classes but lacks its template fails when a page uses
the element. The default theme's templates (in
``src/automata/builtin/themes/default/templates/elements/``) are a starting
point; its ``schedule.html`` also includes ``elements/schedule-events.html``,
``elements/schedule-announcements.html`` and ``parts/title.html``, and uses
the ``button`` and ``date_pill`` elements.
