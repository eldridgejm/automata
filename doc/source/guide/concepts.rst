Core Concepts
=============

Before diving into the details of automata, it's helpful to understand its core
concepts.

The materials hierarchy
-----------------------

automata organizes your course materials into a three-level hierarchy consisting
of **artifacts**, **publications**, and **collections**.

**Artifacts** are individual files distributed to students: for example, a
homework PDF, a solution PDF, a starter code zipfile, etc.

**Publications** are coherent groupings of artifacts with metadata. For
example, "Homework 01" is a publication containing a homework PDF and a solution
PDF, with metadata like the due date and the topic.

**Collections** are groups of related publications. In a typical course,
"Homeworks," "Lectures," and "Exams" might be collections. You can create as many
collections with whatever names you like.

Neither nests: a collection can't be inside another collection or a
publication, and a publication can't be inside another publication.

The **Universe** is the name automata gives to the top-level container holding
all collections.


The build pipeline
------------------

When you run ``automata build``, these steps happen in sequence:

0. **Clean.** The build directory is emptied (keeping entries such as
   ``.git``), so it holds only what this build produces. (Set
   ``website.clean_build_directory`` to ``false`` to skip this step.)

1. **Discover.** automata finds all materials: the ``collection.yaml`` and
   ``publication.yaml`` files in the project (outside the build and content
   directories, hidden directories, and those listed under ``ignore``).

2. **Build materials.** For artifacts with recipes, automata runs
   the shell commands to produce artifact files. An artifact whose release
   time is in the future, or that has ``ready: false``, is skipped: its recipe
   isn't run, and it isn't exported. Its publication is still exported, with
   its metadata and its other artifacts, so a schedule can list a lecture
   before its slides are posted.

3. **Export.** The resulting artifacts are copied into the build directory
   (under ``materials/``, by default) and a ``materials.json`` manifest is written.

4. **Render website.** The website is rendered using the content directory,
   the exported materials, the theme templates, and any extensions.

.. _interpolation:

Variable interpolation
----------------------

automata uses a Jinja2-based interpolation system. Variables defined in the
``vars`` section of ``automata.yaml``, and the ``course`` section, are
available everywhere:

- In ``automata.yaml`` itself
- In ``collection.yaml`` and ``publication.yaml`` files
- In website pages (Markdown and HTML)

The template syntax uses ``${ ... }`` for variable substitution and
``{% ... %}`` for control flow:

.. code-block:: markdown

    # ${ course.name }: ${ course.title }

    {% if course.term == "Spring 2026" %}
    Office hours are on Tuesdays.
    {% endif %}

In configuration files (``automata.yaml``, ``collection.yaml``,
``publication.yaml``, and page frontmatter), a ``${ ... }`` inserts a single
value: a string, a number, a date, and so on. **Inserting a whole mapping or
list is an error**, since its text would be meaningless. Insert one of its keys
or elements instead, turn it into text with a filter, or, to copy the whole
value, write it with ``!splice``:

.. code-block:: yaml

    vars:
      midterm: {room: CENTR 115, topics: [Sorting, Graphs]}
      title: ${ vars.midterm }                       # error: a mapping
      room: ${ vars.midterm.room }                   # "CENTR 115"
      first_topic: ${ vars.midterm.topics[0] }       # "Sorting"
      topics: ${ vars.midterm.topics | join(", ") }  # "Sorting, Graphs"
      final: !splice vars.midterm                    # the whole mapping

A template (see :doc:`materials`) is used with ``!use`` instead. Error
messages call these by their function names, ``__splice__`` and ``__use__``.

A ``${ ... }`` in ``automata.yaml`` is filled in once, when the file is read.
Some values can't be: a schedule entry is different for each lecture, and a
calendar label for each publication. Such a value is written with
``!template``, which leaves it as written, to be filled in later by whatever
uses it, once each time, with names of its own (such as ``publication``). The
value can be a whole mapping, with ``!template`` after its key:

.. code-block:: yaml

    for_each_publication: !template
      title: "Lecture ${ publication.metadata.number }"
      start_displaying_on: "${ publication.metadata.date }"
      ...

Only values meant to be templates can be written this way, and they must be:
``!template`` on any other value whose type is known, such as a schedule
announcement's ``content``, is an error, and so is a template written without
it. Inside a template, everything is filled in with it, so a ``!template``
there is an error too, except on a value that is a template of its own (such as
a schedule's ``for_each_link``). See :ref:`schedule-templates` for the
schedule's templates, and :doc:`configuration` for the calendar's.
