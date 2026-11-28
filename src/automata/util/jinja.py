"""The Jinja environment that automata renders course content in.

Jinja looks up ``a.b`` as Python's ``getattr(a, "b")`` first and only then as
``a["b"]``. So a key named like a method of a dict (``items``, ``keys``,
``values``, ``get``, ``copy``, ...) gives the method in a page or template,
while smartconfig, resolving a configuration file, gives the key. automata's
environments find a mapping's key first, as smartconfig does, so that
``${ vars.items }`` means the same thing everywhere.
"""

from collections.abc import Mapping
from typing import Any

import jinja2


class Environment(jinja2.Environment):
    """A Jinja environment in which ``a.b`` on a mapping with the key ``b`` is
    ``a["b"]``.

    A mapping's methods are found only when no key has their name, so
    ``${ vars.keys() }`` and ``{% for k, v in d.items() %}`` still work. Other
    objects, and mappings without the key, are looked up as Jinja does.

    ``getitem`` (``a["b"]``) is not overridden: Jinja already tries the item
    first there.
    """

    def getattr(self, obj: Any, attribute: str) -> Any:
        if isinstance(obj, Mapping) and attribute in obj:
            return obj[attribute]
        return super().getattr(obj, attribute)
