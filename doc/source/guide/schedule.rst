The Schedule Element
====================

The ``schedule`` element renders a week-by-week course schedule. It is one of
the most powerful features of automata, automatically organizing lectures,
homeworks, and other activities into a weekly view.


Basic usage
-----------

In ``automata.yaml``, configure the schedule under ``website.elements``:

.. code-block:: yaml

    website:
      elements:
        schedule: !include "schedule.yaml"

Then place it in a page:

.. code-block:: markdown

    ${ elements.schedule() }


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
Activities are placed into weeks by their ``start_displaying_on`` dates.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Field
     - Description
   * - ``week_order``
     - Display order: ``"this_week_first"`` (the current week at top, then
       the past weeks, most recent first, then the future weeks) or
       ``"chronological"`` (the first week first). Dividers mark the past
       weeks (in ``"this_week_first"`` order) and the future weeks.
   * - ``week_topics``
     - List of topic labels, one per week, which also sets how many weeks
       there are. ``week_topics[0]`` labels the first week, numbered
       ``course.first_week_number`` (week 1 by default; week 0 in a course
       whose first week is week 0).
   * - ``events``
     - List of ``{name, date}`` objects displayed as standalone events in
       the appropriate week. An event in none of the weeks (in finals week,
       say, with no topic for it) is not shown: ``automata check`` reports it
       as a problem, and the build warns about it, as it does about an
       activity being shown that is in none of the weeks.
   * - ``announcements``
     - List of ``{week, content}`` objects. ``week: null`` displays in the
       latest week (before the first week starts, in the first week). ``urgent: true`` adds emphasis. ``start_displaying_on`` (a
       date, optional) hides the announcement until that date; like a release
       time, it takes effect when the site is next built.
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
       place of either message above, e.g. ``{week: 9, message: "No lectures: Thanksgiving"}``.


Activity collections
--------------------

Activities are derived from materials collections.
``primary_activity_collections`` appear prominently (e.g., lectures);
``secondary_activity_collections`` appear in a sidebar or compact form (e.g.,
homeworks).

Each entry maps a collection to a display format:

.. code-block:: yaml

    primary_activity_collections:
      - collection: lectures               # which collection
        for_each_publication: !template    # how to display each publication
          start_displaying_on: ...         # when to show it
          title: ...                       # display title
          resources: [...]                 # what to show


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
the resource is displayed. The examples are entries of ``resources`` inside
``for_each_publication``, so their ``${ ... }`` is filled in for each
publication:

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
        [${ publication.metadata.reading.title }](${ publication.metadata.reading.url })

``html``
^^^^^^^^

Raw HTML content:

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

Links derived from publication metadata (e.g., video links):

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
