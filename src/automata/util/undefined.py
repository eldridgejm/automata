"""A Jinja ``undefined`` class whose messages say what is missing.

automata has its own copy because smartconfig, from 0.6.0 on, no longer exports
its ``StrictUndefined``, which automata used as the ``undefined`` class of its own
Jinja environments (page templates, elements, ``automata resolve --template``).
Those environments render plain dicts, dataclasses, and other objects, never
smartconfig's internal containers, so only the generic messages are kept here;
their wording matches smartconfig's.
"""

import difflib
from collections.abc import Iterable, Mapping

import jinja2
import jinja2.utils


def _did_you_mean(name: str, candidates: Iterable[str]) -> str | None:
    """A ' Did you mean "x"?' suggestion of a close candidate, or None."""
    matches = difflib.get_close_matches(name, list(candidates), n=1)
    return f' Did you mean "{matches[0]}"?' if matches else None


def _describe_keys(keys: list[str], limit: int = 10) -> str:
    """A sentence listing a mapping's keys, for an undefined key's message."""
    if not keys:
        return " It is empty."
    listed = ", ".join(f'"{key}"' for key in keys[:limit])
    if len(keys) > limit:
        listed += f", and {len(keys) - limit} more"
    return f" Its keys are {listed}."


class StrictUndefined(jinja2.StrictUndefined):
    """A StrictUndefined whose messages say what is missing and suggest a fix.

    Without this, a reference like ``${ meta.topc }`` reports ``'dict object'
    has no attribute 'topc'``. With it, the message names the mapping's type and
    suggests a close key (or lists the keys), or, for another object, suggests a
    close attribute.

    This is a copy of the generic part of smartconfig's class of the same name,
    which smartconfig stopped exporting in 0.6.0.
    """

    @property
    def _undefined_message(self) -> str:
        # this must never raise AttributeError: Python would then fall back to
        # Undefined.__getattr__, which asks for this message again, forever
        obj = self._undefined_obj
        name = self._undefined_name
        if obj is jinja2.utils.missing or not isinstance(name, str):
            return super()._undefined_message

        if isinstance(obj, Mapping):
            keys = [str(k) for k in obj]
            message = f'The {type(obj).__name__} has no key "{name}".'
            return message + (_did_you_mean(name, keys) or _describe_keys(keys))

        attributes = [a for a in dir(obj) if not a.startswith("_")]
        message = f'The {type(obj).__name__} object has no attribute "{name}".'
        return message + (_did_you_mean(name, attributes) or "")
