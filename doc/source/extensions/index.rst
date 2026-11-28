Creating Extensions
===================

Extensions are the primary way to customize automata. A theme is an extension.
A plugin that adds custom elements is an extension. An extension is an
``Extension`` object: what it adds to the site (templates, static files,
elements, pages), publish strategies, CLI commands, its configuration, and
**hooks** --- callables registered on hook points in the pipeline.

.. toctree::
   :maxdepth: 2

   overview
   themes
   elements
   hooks
