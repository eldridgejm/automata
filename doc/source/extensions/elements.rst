Creating Custom Elements
========================

Elements are callable Python classes that generate HTML. They are registered via
the ``on_render_collect`` hook and become available in pages as
``${ elements.my_element(config) }``.


Basic element
-------------

The simplest element is a class that inherits from ``Element``:

.. code-block:: python

    from automata.website import Element

    class Greeting(Element):
        schema = {"type": "any"}

        def __call__(self, config):
            name = config.get("name", "World")
            return f'<p class="greeting">Hello, {name}!</p>'

Every element declares a ``schema``: the smartconfig schema of its
configuration, or ``{"type": "any"}`` if it takes any configuration. Its entry
in ``website.elements`` is checked against it when the project is loaded (see
:ref:`element-configuration`), so an element class without one is an error.

Usage in a page:

.. code-block:: markdown

    ${ elements.greeting({"name": "Students"}) }


Template element
----------------

For elements that render Jinja2 templates, use ``TemplateElement``:

.. code-block:: python

    from automata.website import TemplateElement

    class Badge(TemplateElement):
        schema = {
            "type": "dict",
            "required_keys": {"label": {"type": "string"}},
            "optional_keys": {"tone": {"type": "string", "default": "info"}},
        }
        template = "elements/badge.html"

        def template_vars(self, config):
            return {}

The template (provided by the theme or extension):

.. code-block:: html

    <span class="badge badge-${ element_config.tone }">
        ${ element_config.label }
    </span>

``TemplateElement`` handles schema validation and default application
automatically. The resolved config is available in the template as
``element_config``.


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
as in ``${ elements.badge({"label": "New"}) }``, is resolved when the element is
called.

A value that can only be known when the element is rendered (because it uses
``publication``, say, or ``url_for``) is a *template field*, declared in the
schema with ``template_field(inner, parameters=())`` from
``automata.website``. Its value must be written with ``!template``; without it,
reading ``automata.yaml`` fails with an error saying to add it. Every other
field is plain: it is read when ``automata.yaml`` is read, and a ``!template``
on it is an error.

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

    from automata.website import TemplateElement, evaluate, template_field

    class Deadlines(TemplateElement):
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
                **super().template_vars(config),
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

Element templates used to have a ``resolve()`` helper, which filled in a
``${ ... }`` in a value a second time, at render. It has been removed, and
calling it is an error: declare a template field instead, and use the
evaluated value directly in the template.


Registering elements as an extension
-------------------------------------

Elements are contributed via the ``on_render_collect`` hook:

.. code-block:: python

    from automata.extensions import Extension
    from automata.hooks import WebsiteInputs

    def _collect(inputs: WebsiteInputs) -> WebsiteInputs:
        inputs.elements["greeting"] = Greeting
        inputs.elements["badge"] = Badge
        return inputs

    my_elements = Extension(
        name="my-elements",
        hooks={"on_render_collect": _collect},
    )

If the module exports it as ``extension`` and registers it in the
``automata.extensions`` entry point group, users can list it under
``extensions`` in ``automata.yaml``. Alternatively, a theme can depend on it:

.. code-block:: python

    # my_theme/__init__.py
    from importlib.resources import files
    from automata.extensions import extension_from_directory
    from my_elements import my_elements

    def make_extension(config):
        return extension_from_directory(
            "my-theme", files(__name__), config=config, dependencies=[my_elements]
        )


Registering elements from a theme
---------------------------------

A theme built with ``make_extension`` can also contribute elements from its own
``on_render_collect`` hook. To combine this with the directory layout, wrap the
hook of the extension built by ``extension_from_directory``:

.. code-block:: python

    # my_theme/__init__.py
    from importlib.resources import files
    from automata.extensions import extension_from_directory

    from ._greeting import Greeting

    def make_extension(config):
        ext = extension_from_directory("my-theme", files(__name__), config=config)
        collect_files = ext.hooks["on_render_collect"]

        def collect(inputs):
            inputs = collect_files(inputs)
            inputs.elements["greeting"] = Greeting
            return inputs

        ext.hooks["on_render_collect"] = collect
        return ext

A directory extension loaded by path (e.g., ``./my-theme``) can provide
elements only from an ``extension.py`` file (see
:ref:`overview <extensions-with-python>`); an ``elements/`` subdirectory on its
own is not loaded.


Element context
---------------

All elements receive a Jinja2 environment and a ``RenderContext`` on
construction. This gives access to:

- ``self.context.materials`` --- the materials universe
- ``self.context.vars`` --- the ``vars`` section of ``automata.yaml``
- ``self.context.course`` --- the ``course`` section of ``automata.yaml``
- ``self.context.url_for`` --- URL generation
- ``self.context.current_time`` --- the current datetime
- ``self.context.base_path`` --- the site's base URL path
- ``self.context.theme`` --- the theme ``Extension`` (e.g.,
  ``self.context.theme.config``)
- ``self.context.extensions`` --- all loaded extensions, keyed by name
- ``self.jinja_env`` --- the Jinja2 environment (for rendering templates)


Builtin elements
----------------

automata ships with two reusable elements as standalone extensions:

- ``automata.builtin.elements.listing_extension`` --- the ``listing`` element,
  which renders a table of publications from a collection.
- ``automata.builtin.elements.schedule_extension`` --- the ``schedule`` element,
  which renders a week-by-week course schedule.

The default theme depends on both and also provides ``button``, ``date_pill``,
and ``people`` elements.
