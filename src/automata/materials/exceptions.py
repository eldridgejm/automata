"""Exceptions used in :mod:`automata.materials`."""

from ..exceptions import Error as _Error
from ..util.resolution import ConfigError


class MaterialsError(_Error):
    """Generic error, and base class for all exceptions in this module."""


class DiscoveryError(MaterialsError, ConfigError):
    """A ``collection.yaml`` or ``publication.yaml`` file is not valid.

    A :class:`~automata.util.resolution.ConfigError`: raised by the code that
    reads a file's contents with the keypath of the problem in it, and located
    in the file by :func:`~automata.util.resolution.located`; or raised with
    the file (``DiscoveryError(reason, file=path)``) for a problem with the
    file as a whole. Its string is ``FILE:LINE: KEYPATH: REASON``, without
    what isn't known.

    """


class ExportError(MaterialsError):
    """An artifact can't be exported: its destination is outside the output
    directory or overlaps its source, or it is a directory with a broken or
    looping symbolic link in it. Raised before anything is deleted or copied."""


class BuildError(MaterialsError):
    """Problem while building an artifact.

    The message names the artifact by its key path (e.g.
    ``homeworks/01-intro/homework.pdf``) once :func:`automata.materials.build`
    has recorded it in :attr:`key_path`, and by *fallback_name* otherwise.

    Parameters
    ----------
    summary : str
        A one-line summary containing ``{name}`` where the artifact's name
        goes (other braces doubled, as for :meth:`str.format`).
    fallback_name : str
        The name to use when the key path is not known.
    details : str
        Further lines (the recipe, its directory, its output).

    """

    def __init__(self, summary: str, *, fallback_name: str, details: str = ""):
        self.summary = summary
        self.fallback_name = fallback_name
        self.details = details
        self.key_path: list[str] = []
        super().__init__(summary)

    @property
    def name(self) -> str:
        return "/".join(self.key_path) or self.fallback_name

    def __str__(self) -> str:
        return self.summary.format(name=self.name) + self.details
