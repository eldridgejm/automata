"""automata: course websites and materials from YAML, Markdown and recipes.

A course is a directory with an ``automata.yaml``: its collections and
publications are described by ``collection.yaml`` and ``publication.yaml``
files beside the materials, and its website by the pages of a content
directory. automata builds the materials with their recipes, releases them on
schedule, and renders the website listing them. The entry points are the
``automata`` command and :class:`Automata`.

The agent cheat sheet, a compact summary of everything a course's files can
say and the commands to run, is ``docs/agent_cheatsheet.rst``, in the
directory next to this file. The rest of the documentation is in that same
``docs/`` directory, with example courses in ``docs/examples/``. (In a source
checkout, such as an editable install, the
pages are in the repository's ``doc/source/`` instead.)

"""

from . import exceptions
from ._automata import Automata
from ._calendar import Calendar, CalendarEntry, EventEntry, PublicationEntry
from ._check import Problem
from ._status import ArtifactStatus, Status

__all__ = [
    "Automata",
    "ArtifactStatus",
    "Calendar",
    "CalendarEntry",
    "EventEntry",
    "PublicationEntry",
    "Problem",
    "Status",
    "exceptions",
]
