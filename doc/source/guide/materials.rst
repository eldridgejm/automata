Defining Materials
==================

Materials are described by files next to them: a ``collection.yaml`` for each
collection, and a ``publication.yaml`` for each publication. automata discovers
them by walking the project directory (skipping the build directory, the
content directory, hidden directories, and those listed under ``ignore``).
Materials can't be in the content directory, whose files are copied into the
site as they are: a ``collection.yaml`` or ``publication.yaml`` there is an
error.


Directory structure
-------------------

.. code-block:: text

    my-course/
        automata.yaml
        homeworks/
            collection.yaml
            hw01/
                publication.yaml
                homework.tex
            hw02/
                publication.yaml
                homework.tex
        lectures/
            collection.yaml
            01-introduction/
                publication.yaml
                slides.tex

Each collection directory contains a ``collection.yaml`` and subdirectories,
each containing a ``publication.yaml``. A collection is named by its path
relative to the project (``homeworks``), and a publication by its path relative
to its collection (``hw01``); a publication can be deeper in its collection
(``2026/hw01``). A publication's directory usually holds its files too, though
an artifact's ``path`` (relative to the publication's directory) can point
elsewhere.

A ``publication.yaml`` that isn't inside any collection belongs to the
``default`` collection, which takes any artifacts and has no metadata schema.
So a collection's directory can't be named ``default`` (in any case, since
``Default`` would be exported onto it on macOS).

Collections can't be nested, nor publications, and a collection can't be inside
a publication. Discovery follows symbolic links to directories, but walks each
directory only once.


.. _publication-schemas:

``collection.yaml``
-------------------

Defines the schema for all publications in the collection:

.. code-block:: yaml

    publication_schema:
      required_artifacts:
        - homework.pdf
        - solution.pdf

      optional_artifacts:
        - template.zip

      metadata_schema:
        required_keys:
          number: { type: integer }
          due: { type: datetime }
          topic: { type: string }
        optional_keys:
          weight: { type: float, default: 1.0 }

      is_ordered: true

Fields:

- ``required_artifacts`` (required): Artifact names that every publication
  must have. Write ``[]`` for none.
- ``optional_artifacts``: Artifact names that publications may have. Default:
  ``[]``.
- ``metadata_schema``: The schema of each publication's ``metadata``: its
  ``required_keys`` and ``optional_keys``, each mapping a key to its schema (a
  ``type`` --- ``string``, ``integer``, ``float``, ``boolean``, ``date``,
  ``datetime``, ``list``, ``dict``, or ``any`` --- and optionally
  ``nullable`` and a ``default``). An optional key without a ``default`` is
  left out of a publication that doesn't give it. Without a
  ``metadata_schema``, the metadata isn't checked. Default: none.
- ``allow_unspecified_artifacts``: If ``true``, publications may contain
  artifacts not listed above. Default: ``false``.
- ``is_ordered``: If ``true``, the publications are in the order of their
  directory names, and each but the first has access to the one before it as
  ``previous`` (see :ref:`relative-dates`). Default: ``false``.

.. _collection-templates:

Collections may also define **templates**: values shared by their
publications, filled in for each publication that uses them. Each one must be
written with ``!template``, so that it isn't filled in when ``collection.yaml``
is read (an entry without it is an error); in it, ``this`` is the publication
using the template:

.. code-block:: yaml

    publication_schema:
      ...

    templates:
      title: !template "Homework ${ this.metadata.number }"
      recipe: !template "latexmk -pdf hw${ this.metadata.number }.tex"

A publication uses a template with ``!use``, in place of the value:

.. code-block:: yaml

    metadata:
      number: 3
      title: !use templates.title       # "Homework 3"
    artifacts:
      homework.pdf:
        recipe: !use templates.recipe   # "latexmk -pdf hw3.tex"

A template can also be a mapping (for instance, a publication's whole
``artifacts``), written with ``!template`` after its key:

.. code-block:: yaml

    templates:
      artifacts: !template
        homework.pdf:
          recipe: "latexmk -pdf hw${ this.metadata.number }.tex"
          ready: false

A publication uses it, overriding some of its values:

.. code-block:: yaml

    artifacts: !use
      template: templates.artifacts
      overrides:
        homework.pdf:
          ready: true

Use templates with ``!use``. Interpolating one, as in
``${ templates.title }``, is an error, and so is a ``!template`` inside a
template: the whole template is already filled in later, and what it copies
into ``publication.yaml`` can't be a template. Templates are used
only while the materials are discovered: they aren't written to
``materials.json``.


``publication.yaml``
--------------------

Defines a single publication's metadata and artifacts. ``artifacts`` is
required (``artifacts: {}`` for a publication with none); ``metadata`` is
checked against the collection's ``metadata_schema``. It may be left out,
which is the same as ``metadata: {}``: the schema's defaults apply, and a
missing required key is an error. Its values can use
``vars``, ``course``, the publication itself as ``this`` (as in
``${ this.metadata.due }``), and, in an ordered collection, ``previous``.

.. code-block:: yaml

    metadata:
      number: 1
      due: 2026-01-15 23:59:00
      topic: "Introduction"

    artifacts:
      homework.pdf:
        recipe: latexmk -pdf homework.tex
        path: homework.pdf
      solution.pdf:
        recipe: latexmk -pdf solution.tex
        path: solution.pdf
        ready: false

An artifact's key is also where it is exported to (inside the publication's
directory in the output), so it must be a relative path: ``homework.pdf``,
``data/hw.csv``, or ``problems/`` for a directory. A key that is absolute or has
an empty, ``.`` or ``..`` part is an error.

Artifact fields:

.. list-table::
   :header-rows: 1
   :widths: 20 15 65

   * - Field
     - Default
     - Description
   * - ``path``
     - artifact key
     - Path to the produced file or directory, relative to the publication
       directory.
   * - ``recipe``
     - ``null``
     - Shell command to build the artifact. Run from the publication directory.
       Without one, the file must already exist.
   * - ``release_time``
     - ``null``
     - When the artifact is published: a datetime (with a time, see
       :ref:`date-phrases`) in the course's time zone. Until then, its recipe
       isn't run and it isn't exported. Without one, it is published at once.
   * - ``ready``
     - ``true``
     - Set to ``false`` to leave this artifact out of the build: its recipe
       isn't run and it isn't exported, whatever its ``release_time``.
   * - ``missing_ok``
     - ``false``
     - If ``true``, no error when the file doesn't exist after building; the
       artifact is left out.

An artifact that is left out (not released yet, not ready, or missing) is
missing only from its publication's ``artifacts``: the publication and its
metadata are still exported, for the website to show.


.. _metadata-in-materials:

Using a publication's metadata in its files
-------------------------------------------

A homework can print its own due date and number, as ``publication.yaml`` gives
them, so that they are written once. ``automata
resolve TARGET --template FILE`` prints *FILE* with each ``${ ... }`` in it
replaced, computed from the publication (as ``publication``), ``vars`` and
``course``; nothing else in the file is special, so a LaTeX template can use
braces, ``{%`` and ``#1`` freely. For example, ``vars.tex.template``, shared by
the homeworks:

.. code-block:: latex

    \newcommand{\duedate}{${ publication.metadata.due.strftime("%A, %B %-d") }}
    \newcommand{\duehour}{${ publication.metadata.due.strftime("%I:%M %p") }}
    \newcommand{\pubnumber}{${ "%02d" | format(publication.metadata.number) }}

Dates and datetimes (keys typed ``date`` or ``datetime`` in the schema) are
dates, formatted with ``strftime``; ``format`` formats a number (``"%02d"``
gives ``02``). ``publication.artifacts["homework.pdf"].release_time`` is an
artifact's release time. A name or key that isn't defined is an error, never a
blank, so a homework can't be built without its due date.

The recipe writes the file before building; the publication is named by its
directory, ``.``, since a recipe runs there:

.. code-block:: yaml

    artifacts:
      homework.pdf:
        recipe: >-
          automata resolve . --template ../vars.tex.template > _vars.tex
          && latexmk -pdf homework.tex

and ``homework.tex`` reads it with ``\input{_vars.tex}`` and uses
``\duedate``. From a Makefile, write it to a new file and move it into place,
so that a failure leaves no half-written file:

.. code-block:: make

    _vars.tex: publication.yaml ../vars.tex.template
    	automata resolve . --template ../vars.tex.template > $@.new
    	mv $@.new $@


.. _relative-dates:

Relative dates with ``previous``
--------------------------------

In ordered collections (``is_ordered: true``), each publication has access to
the previous publication via the ``previous`` variable. This enables computing
dates relative to each other:

.. code-block:: yaml

    # lectures/02-time_complexity/publication.yaml
    metadata:
      number: 2
      date: first tuesday, thursday after ${ previous.metadata.date }
      topic: "Time Complexity"

This computes the date of lecture 2 as the first Tuesday or Thursday after the
date of lecture 1. By defining lecture 1's date in terms of
``${ vars.date_of_first_lecture }``, changing one variable in ``automata.yaml``
cascades through the entire lecture schedule.


.. _date-phrases:

Date phrases
------------

Any field whose type is ``date`` or ``datetime`` accepts, besides an ISO date
like ``2026-10-06`` (for a ``date``) or ``2026-10-06 23:59:00`` (for a
``datetime``), a *date phrase*. This includes
``release_time`` and any metadata key declared ``type: date`` or
``type: datetime`` in ``collection.yaml``:

.. code-block:: yaml

    metadata:
      due: ${ vars.first_homework_due } at 23:59:00
      released: 7 days before ${ this.metadata.due } at 00:00:00
    artifacts:
      solution.pdf:
        release_time: 1 day after ${ this.metadata.due }

The forms are:

- **Offsets:** ``3 days after <date>``, ``2 weeks before <date>``.
- **Weekdays:** ``first tuesday, thursday after <date>`` (or
  ``first tuesday or thursday after <date>``).
- **A time of day:** any form may end with ``at HH:MM`` or ``at HH:MM:SS``,
  e.g. ``2026-10-06 at 23:59``.

A string that is a valid ISO date is always read as that date; only other
strings are read as phrases. If a phrase can't be read, the error names the
field and shows the text, e.g. ``Cannot read "7 dyas before 2026-10-06" as a
date or a date phrase``.

Datetimes need a time
^^^^^^^^^^^^^^^^^^^^^

A ``datetime`` field must say what time it means. A date alone is an error,
whether quoted or not, and so is a phrase that gives only a date, since
midnight is often not what was meant (for a due date, say):

.. code-block:: yaml

    due: 2026-10-06                      # error: no time
    due: 3 days after 2026-10-06         # error: no time
    due: 2026-10-06 23:59:00             # fine
    due: 3 days after 2026-10-06 at 23:59:00   # fine
    due: 3 days after 2026-10-06 at 23:59      # fine

A phrase can also take its time from the datetime it starts from, so it needs
no ``at``. Here ``release_time`` is 3 days after the midterm, at the same time
of day:

.. code-block:: yaml

    metadata:
      midterm: 2026-06-10 13:00:00
    artifacts:
      solution.pdf:
        release_time: 3 days after ${ this.metadata.midterm }   # 2026-06-13 13:00:00

This works whenever the referenced value is a datetime, including one at
midnight. If it is only a date (say, a variable ``midterm: 2026-06-10``), the
phrase gives only a date, and needs an ``at``.

Phrases are recognized only in fields typed as dates. Elsewhere, such as in
``vars`` or a field of type ``any``, a phrase is kept as a string; it is read
as a date where it is used in a date field. To get a date in an untyped place,
use the explicit function ``__datetime.parse__`` (or the YAML tag
``!datetime.parse``), which accepts the same phrases.
