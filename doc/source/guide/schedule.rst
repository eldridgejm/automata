The Schedule Element
====================

The ``schedule`` element renders a week-by-week course schedule: each week's
topic, events and announcements, and its activities, made from the
publications of collections (lectures, homeworks, ...) and shown once their
dates come.


Basic usage
-----------

In ``automata.yaml``, configure the schedule under ``website.elements``:

.. code-block:: yaml

    website:
      elements:
        schedule: !include "schedule.yaml"

Then place it in a page:

.. code-block:: markdown

    ---
    template: cards.html
    ---

    ${ elements.schedule() }

In the default theme, ``cards.html`` lays the weeks out as cards on the page's
background, rather than as the text of an article, as ``page.html`` would.


Schedule configuration
----------------------

The schedule configuration is typically in a separate YAML file included with
``!include``. Here is a complete example:

.. code-block:: yaml

    week_order: this_week_first

    week_topics:
      - Introduction
      - Data Structures
      - Algorithms
      - Graphs
      - Final Exams

    events:
      - name: Midterm Review
        date: "2026-04-18"
      - name: Midterm Exam
        date: "2026-04-20"

    announcements:
      - week: 2
        urgent: true
        content: |
          **Reminder:** Homework 1 is due Friday!

      - week: null
        content: |
          This appears in the latest (current) week.

    primary_activity_collections:
      - collection: lectures
        for_each_publication: !template
          start_displaying_on: "${ publication.metadata.date }"
          title: "Lecture ${ publication.metadata.number } - ${ publication.metadata.topic }"
          resources:
            - type: artifact_links
              title: Slides
              links:
                - text: PDF
                  artifact: slides.pdf

    secondary_activity_collections:
      - collection: homeworks
        for_each_publication: !template
          start_displaying_on: "${ publication.metadata.released }"
          due_datetime: "${ publication.metadata.due }"
          title: "Homework ${ publication.metadata.number }"
          resources:
            - type: artifact_links
              links:
                - text: Instructions
                  artifact: homework.pdf
                - text: Solution
                  artifact: solution.pdf


Configuration fields
--------------------

The weeks are numbered from the course's ``first_week_start`` and
``first_week_number``, in the ``course`` section of ``automata.yaml`` (see
:doc:`configuration`); the schedule has no settings of its own for them.

``week_topics``, ``primary_activity_collections`` and
``secondary_activity_collections`` are required (a list of collections can be
empty, ``[]``); the other fields are optional.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Field
     - Description
   * - ``week_topics``
     - List of topic labels, one per week, which also sets how many weeks
       there are. ``week_topics[0]`` labels the first week, numbered
       ``course.first_week_number`` (week 1 by default; week 0 in a course
       whose first week is week 0).
   * - ``primary_activity_collections``, ``secondary_activity_collections``
     - The collections whose publications are activities (see `Activity
       collections`_).
   * - ``extra_primary_activities``, ``extra_secondary_activities``
     - Activities of no collection, each list a template (see `Extra
       activities`_). Default: none.
   * - ``week_order``
     - Display order: ``"this_week_first"`` (the default: the current week at
       top, then the past weeks, most recent first, then the future weeks) or
       ``"chronological"`` (the first week first). Dividers mark the past
       weeks (in ``"this_week_first"`` order) and the future weeks.
   * - ``events``
     - List of ``{name, date}`` objects, each shown in its week as "*name* on
       *date*" (once it has passed, "*name* was on *date*"). An event in none
       of the weeks (in finals week, say, with no topic for it) is not shown:
       ``automata check`` reports it as a problem, and the build warns about
       it, as it does about an activity being shown that is in none of the
       weeks.
   * - ``announcements``
     - List of ``{week, content}`` objects; ``content`` is Markdown, and
       ``week`` must be one of the schedule's weeks. ``week: null`` displays
       in the latest week (before the first week starts, in the first week).
       ``urgent: true`` adds emphasis. ``start_displaying_on`` (a date,
       optional) hides the announcement until that date; like a release time,
       it takes effect when the site is next built.
   * - ``no_primary_activities_message``
     - Shown (as Markdown), centered, in place of the primary activities in a
       week that has none. Defaults to ``"No lectures this week :("``;
       ``null`` shows nothing.
   * - ``primary_activities_not_yet_displayed_message``
     - Shown instead in a week whose primary activities are not displayed yet
       (their ``start_displaying_on`` is in the future). Defaults to
       ``"Lectures not yet posted..."``; ``null`` shows nothing.
   * - ``no_primary_activities_messages``
     - List of ``{week, message}`` objects: a week's own message, used in
       place of either message above, e.g.
       ``{week: 9, message: "No lectures: Thanksgiving"}``.


Activity collections
--------------------

Activities are derived from materials collections.
``primary_activity_collections`` appear prominently (e.g., lectures);
``secondary_activity_collections`` appear in a panel beside them (e.g.,
homeworks).

Each entry maps a collection to a display format:

.. code-block:: yaml

    primary_activity_collections:
      - collection: lectures               # which collection
        for_each_publication: !template    # how to display each publication
          start_displaying_on: ...         # when to show it
          title: ...                       # display title
          resources: [...]                 # what to show

An activity, as ``for_each_publication`` (or an extra activity) gives it, has
these fields:

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Field
     - Description
   * - ``title``
     - The activity's title (Markdown). Required.
   * - ``start_displaying_on``
     - A date: the activity is hidden until then. Required.
   * - ``resources``
     - A list of resources (see `Resource types`_). Required; it can be
       empty.
   * - ``due_datetime``
     - Optional. A date and time, shown as "Due ..." (highlighted within a
       day of it), and "Was due ..." once it has passed.
   * - ``week_range_start``, ``week_range_end``
     - Optional dates. An activity is shown in the week of
       ``start_displaying_on``, unless these are given: then it is shown in
       the current week while the current date is between them, in the week
       of ``week_range_start`` before it, and in the week of
       ``week_range_end`` after it. ``week_range_start`` defaults to
       ``start_displaying_on``, and ``week_range_end`` to
       ``week_range_start``.

For example, a homework shown from its release in the current week, until its
due date, and then in the week it was due:

.. code-block:: yaml

    for_each_publication: !template
      title: "Homework ${ publication.metadata.number }"
      start_displaying_on: "${ publication.metadata.released }"
      week_range_end: "${ publication.metadata.due }"
      due_datetime: "${ publication.metadata.due }"
      resources: []

A week's activities are shown in the order of their collections, then of
their publications' keys, with the extra activities last.


.. _schedule-templates:

Templates
---------

An activity is different for each publication: lecture 2's title isn't lecture
3's. So ``for_each_publication`` is a template: it is written with
``!template`` after the key, and the schedule fills it in once for every
publication in the collection, with ``publication`` being that publication:

.. code-block:: yaml

    for_each_publication: !template
      start_displaying_on: "1 day before ${ publication.metadata.date }"
      title: "Lecture ${ publication.metadata.number }"
      resources:
        - type: artifact_links
          title: Slides
          links:
            - text: PDF
              artifact: slides.pdf

Everything inside it is filled in that way, so nothing inside it is written
with ``!template`` (except ``for_each_link``, below); a ``!template`` there is
an error, which says to remove it. A value with no ``${ ... }``, like
``title: Slides``, is the same for every publication. ``for_each_publication``
written without ``!template`` is an error too, which says where to add it.

A template is filled in when the site is built, and can use ``publication``
and what a page can: ``vars``, ``course``, ``materials``, ``elements``,
``url_for``, and so on (see :ref:`interpolation`). It can't use the other keys
of ``automata.yaml``, such as ``week_topics``. A value that becomes a date
(like ``start_displaying_on``) can be a phrase, such as
``"2 days before ${ publication.metadata.released }"``.

When ``automata.yaml`` is read, the template's structure is checked: an
unknown key, a resource without a ``type`` or with an unsupported one, or a
missing ``title`` is reported then. Its ``${ ... }`` and its dates are not:
a misspelled name, or a value that isn't a date, is reported when the site is
built, with the template's file and line and the publication it was being
filled in for (and so not at all while the collection has no publications).
The value it fills in is used as it is: a ``${`` in a publication's metadata
is not filled in again.

The ``text`` and ``url`` under a ``metadata_links`` resource's
``for_each_link`` are templates of their own, inside
``for_each_publication``'s, written with ``!template``: they are filled in once
for each link (as ``link``). They can use ``publication`` and the other names
too.

Everything else in the schedule (``week_topics``, ``events``,
``announcements``, and so on) is read when ``automata.yaml`` is read, like the
rest of the configuration. A ``${ ... }`` there can refer to ``vars``,
``course`` and the rest of ``automata.yaml``, but not to ``publication``,
``url_for`` or ``elements``, which only a template has.


Resource types
--------------

Each activity can have multiple resources. The ``type`` field determines how
the resource is displayed. Every resource can also have a ``title`` (Markdown),
shown as a label beside it, and an ``icon`` (see `Icons`_). A resource of links
has a ``style``: ``numbered`` (the default for ``links`` and
``metadata_links``), ``bulleted``, or ``buttons`` (the default for
``artifact_links``); a single numbered or bulleted link is shown without a
number or bullet. A resource with nothing to show (no links, or empty text) is
left out.

The examples are entries of ``resources`` inside ``for_each_publication``, so
their ``${ ... }`` is filled in for each publication:

``artifact_links``
^^^^^^^^^^^^^^^^^^

Links to artifact files:

.. code-block:: yaml

    - type: artifact_links
      title: Slides
      icon: projector
      links:
        - text: PDF
          artifact: slides.pdf
        - text: Markdown
          artifact: slides.md

Links to artifacts that don't exist yet (not released, not ready) are
automatically hidden.

``markdown``
^^^^^^^^^^^^

Rendered Markdown content:

.. code-block:: yaml

    - type: markdown
      title: Reading
      icon: book-open
      markdown: |
        {% if "reading" in publication.metadata %}
        [${ publication.metadata.reading.title }](${ publication.metadata.reading.url })
        {% endif %}

(Without the ``{% if %}``, a publication with no ``reading`` in its metadata
would be an error, naming the publication.)

``html``
^^^^^^^^

Raw HTML content (without a ``title``, it is shown as a note, in smaller
text):

.. code-block:: yaml

    - type: html
      html: |
        ${ elements.button({"label": "Join Session", "url": "https://example.com"}) }

``links``
^^^^^^^^^

Static links (not tied to artifacts):

.. code-block:: yaml

    - type: links
      title: References
      icon: link
      links:
        - text: Textbook
          url: https://example.com/textbook
        - text: Python Docs
          url: https://docs.python.org

``metadata_links``
^^^^^^^^^^^^^^^^^^

Links derived from publication metadata (e.g., video links): one for each
entry of the list ``publication.metadata[metadata_key_for_links]`` (none if
the publication has no such key), with its ``text`` and ``url`` filled in from
that entry, as ``link``:

.. code-block:: yaml

    - type: metadata_links
      title: Videos
      icon: film
      metadata_key_for_links: videos
      for_each_link:
        text: !template "${ link.title }"
        url: !template "${ link.url }"


Extra activities
----------------

Activities not tied to a collection:

.. code-block:: yaml

    extra_primary_activities: !template
      - title: Exam Review Session
        start_displaying_on: "2026-04-18"
        resources:
          - type: markdown
            markdown: |
              Join us for a review session!

    extra_secondary_activities: !template
      - title: Extra Credit
        start_displaying_on: "2026-04-22"
        due_datetime: "2026-04-30 23:59:00"
        resources:
          - type: markdown
            markdown: |
              Complete the bonus exercise for extra credit.

Each list is one template, written with ``!template`` after the key, and
filled in once when the site is built. So, as in ``for_each_publication``,
nothing inside it is written with ``!template``, and it can use ``url_for``,
``elements`` and the other names a page can, but not ``publication``: an extra
activity has none. For the same reason it can use only the ``html``,
``markdown`` and ``links`` resource types. Leaving a list out means no extra
activities of that kind.


Icons
-----

Resource entries can include an ``icon`` field. The default theme uses
`Lucide icons <https://lucide.dev/icons>`_. Use the icon name (e.g.,
``projector``, ``book-open``, ``film``, ``link``).
