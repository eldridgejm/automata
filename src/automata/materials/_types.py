"""This module provides types for representing materials in an `automata` course."""

import dataclasses
import datetime
import json
import pathlib
import re
import typing

# material hierarchy nodes =============================================================

# These types represent nodes in the "materials hierarchy".

# artifacts ----------------------------------------------------------------------------


@dataclasses.dataclass
class Artifact:
    """Base class for all artifact types."""


@dataclasses.dataclass
class UnbuiltArtifact(Artifact):
    """Represents an unbuilt artifact and the information necessary to build it.

    Attributes
    ----------
    workdir : pathlib.Path
        Absolute path to the working directory used to build the artifact.
    path : str
        Path (relative to the workdir) of the path produced by the build. The artifact
        can be a single file, or it may be an entire directory.
    recipe : Optional[str]
        Command used to build the artifact. If None, no command is necessary.
    release_time: Union[datetime.datetime, None]
        Time/date the artifact should be made public. If None, it is always
        available.
    ready : bool
        Whether or not the artifact is ready for publication. Default: True.
    missing_ok : bool
        If True and no file exists at the above path after building, then no
        error is raised and the result of the build is `None`. Default: False.

    """

    workdir: pathlib.Path
    path: str
    recipe: typing.Optional[str] = None
    release_time: typing.Optional[datetime.datetime] = None
    ready: bool = True
    missing_ok: bool = False


@dataclasses.dataclass
class BuiltArtifact(Artifact):
    """Represents the result of building an artifact.

    Attributes
    ----------
    workdir : pathlib.Path
        Absolute path to the working directory used to build the artifact.
    path : str
        Path (relative to the workdir) of the artifact produced by the build.
    returncode : int
        The build process's return code. If None, there was no process. Default: None.
    stdout : str
        The build process's stdout. If None, there was no process. Default: None.
    stderr : str
        The build process's stderr. If None, there was no process. Default: None.

    """

    workdir: pathlib.Path
    path: str
    returncode: typing.Optional[int] = None
    stdout: typing.Optional[str] = None
    stderr: typing.Optional[str] = None


@dataclasses.dataclass
class ExportedArtifact(Artifact):
    """Represents an exported artifact.

    Attributes
    ----------
    path : str
        The path to the artifact relative to the output directory.

    """

    path: str


def _artifact_from_dict(
    dct,
) -> UnbuiltArtifact | BuiltArtifact | ExportedArtifact:
    """Given a dictionary representing an artifact, converts it to the appropriate type.

    Works by inferring the artifact type (UnbuiltArtifact, BuiltArtifact, or
    ExportedArtifact) from the dictionary's keys.


    Parameters
    ----------
    dct : Dict
        A dictionary containing the attributes of an artifact. Must be either
        an UnbuiltArtifact, BuiltArtifact, or ExportedArtifact.

    Returns
    -------
    UnbuiltArtifact, ExportedArtifact, BuiltArtifact

    """
    if "recipe" in dct:
        type_ = UnbuiltArtifact
        dct["workdir"] = pathlib.Path(dct["workdir"])
    elif "returncode" in dct:
        type_ = BuiltArtifact  # type: ignore
        dct["workdir"] = pathlib.Path(dct["workdir"])
    else:
        type_ = ExportedArtifact  # type: ignore

    return type_(**dct)


# publication, collection, universe ----------------------------------------------------

# the following are "Internal Nodes" of the universe -> collection ->
# publication -> artifact hierarchy. They all share the following attributes
# and methods:
#
#   ._children: the nodes directly under the node in question in the hierarchy
#   ._replace_children(new_children): replaces the node's current children with
#       new children, creating a new node.
#   ._deep_asdict(): returns a dictionary of all of the node's attributes.


@dataclasses.dataclass
class Publication[
    ArtifactType: (
        UnbuiltArtifact,
        BuiltArtifact,
        ExportedArtifact,
        UnbuiltArtifact | BuiltArtifact | ExportedArtifact,
    )
]:
    """Represents a publication, which is a collection of artifacts.

    For example, in a typical course with homework assignments, "Homework 01"
    might be a publication, "Homework 02" would be another, and so on. Each
    publication might contain one or more artifacts. For example, one artifact
    in might be a PDF file containing the homework questions and another
    artifact could be a PDF file containing the solutions.

    A publication can have user-defined metadata associated with it. For example, a
    homework assignment might have a "due_date" key in its metadata, noting
    when the assignment is due.

    Attributes
    ----------
    metadata: Dict[str, Any]
        The metadata dictionary containing user-defined information about the
        publication. For example, if the publication is a homework assignment,
        this might contain its topic and due date.

    """

    metadata: typing.MutableMapping[str, typing.Any]
    artifacts: typing.MutableMapping[str, ArtifactType]

    def _deep_asdict(self) -> dict:
        """A dictionary representation of the publication and its children."""
        return {
            "metadata": self.metadata,
            "artifacts": {
                k: dataclasses.asdict(a) for (k, a) in self.artifacts.items()
            },
        }

    @classmethod
    def _deep_fromdict(cls, dct) -> "Publication":
        """Recursively constructs a Publication and its children from a dictionary."""
        artifacts: list[tuple[str, ArtifactType]] = list(dct["artifacts"].items())
        return cls(
            metadata=dct["metadata"],
            artifacts={k: _artifact_from_dict(d) for (k, d) in artifacts},  # type: ignore
        )

    @property
    def _children(
        self,
    ) -> typing.Mapping[str, ArtifactType]:
        """The artifacts contained in the publication."""
        return self.artifacts

    def _replace_children(self, new_children) -> "Publication":
        """Make a new Publication with the same attributes but the given artifacts."""
        return dataclasses.replace(self, artifacts=new_children)


@dataclasses.dataclass
class Collection[
    ArtifactType: (
        UnbuiltArtifact,
        BuiltArtifact,
        ExportedArtifact,
        UnbuiltArtifact | BuiltArtifact | ExportedArtifact,
    )
]:
    """Represents a collection of publications.

    Attributes
    ----------
    publication_schema : PublicationSchema
        A schema used to validate the publications within the collection.
    publications : MutableMapping[str, Publication]
        The publications in the collection.
    templates : Optional[Mapping[str, smartconfig.types.Template]]
        The collection's templates, which publications copy with ``!use``. They
        are used only during discovery, and are not serialized.

    """

    publication_schema: "PublicationSchema"
    publications: typing.MutableMapping[str, Publication[ArtifactType]]
    templates: typing.Optional[typing.Mapping[str, typing.Any]] = None

    def _deep_asdict(self) -> dict:
        """A dictionary representation of the collection and its children."""
        return {
            "publication_schema": self.publication_schema._asdict(),
            "publications": {
                k: p._deep_asdict() for (k, p) in self.publications.items()
            },
            # templates are only used while discovering, and have no JSON form,
            # so they are left out of materials.json
        }

    @classmethod
    def _deep_fromdict(cls, dct) -> "Collection":
        """Recursively constructs a Collection and its children from a dictionary."""
        return cls(
            publication_schema=PublicationSchema(**dct["publication_schema"]),
            publications={
                k: Publication._deep_fromdict(d)
                for (k, d) in dct["publications"].items()
            },
            # templates aren't serialized; any in an older file are ignored
        )

    @property
    def _children(self) -> typing.Mapping[str, Publication[ArtifactType]]:
        """The publications contained in the collection."""
        return self.publications

    def _replace_children(self, new_children) -> "Collection":
        """Make a new Collection with the same attributes but the given publications."""
        return dataclasses.replace(self, publications=new_children)


@dataclasses.dataclass
class Universe[
    ArtifactType: (
        UnbuiltArtifact,
        BuiltArtifact,
        ExportedArtifact,
        UnbuiltArtifact | BuiltArtifact | ExportedArtifact,
    )
]:
    """Container of all course materials."""

    collections: typing.MutableMapping[str, Collection[ArtifactType]]

    @property
    def _children(self) -> typing.Mapping[str, Collection[ArtifactType]]:
        """The collections contained in the universe."""
        return self.collections

    def _replace_children(self, new_children):
        """Make a new Universe with the same attributes but the given collections."""
        return dataclasses.replace(self, collections=new_children)

    def merge(self, other: "Universe[ArtifactType]") -> "Universe[ArtifactType]":
        """Merge this universe onto another, returning a new Universe.

        Raises ``KeyError`` if any collection key appears in both universes.
        """
        overlapping = self.collections.keys() & other.collections.keys()
        if overlapping:
            raise KeyError(f"Collection keys overlap between universes: {overlapping}")
        return type(self)({**other.collections, **self.collections})

    def _deep_asdict(self):
        """A dictionary representation of the universe and its children."""
        return {
            "collections": {k: p._deep_asdict() for (k, p) in self.collections.items()},
        }

    @classmethod
    def _deep_fromdict(cls, dct) -> "Universe":
        """Recursively constructs a Universe and its children from a dictionary."""
        return cls(
            collections={
                k: Collection._deep_fromdict(d) for (k, d) in dct["collections"].items()
            },
        )


def node_type_name(node: Collection | Publication | Artifact) -> str:
    """Get the type name of a node for hook args.

    Parameters
    ----------
    node : Collection | Publication | Artifact
        A node in the materials hierarchy.

    Returns
    -------
    str
        One of "collection", "publication", or "artifact".

    """
    if isinstance(node, Collection):
        return "collection"
    elif isinstance(node, Publication):
        return "publication"
    else:
        return "artifact"


# other ================================================================================

# publication schema -------------------------------------------------------------------


class PublicationSchema(typing.NamedTuple):
    """Represents a schema used to validate publications.

    Collections can have a schema that defines the required and optional
    artifacts and metadata that the publications within the collection must
    contain. This class is used to represent that schema.

    Attributes
    ----------
    required_artifacts : typing.Collection[str]
        Names of artifacts that publications must contain.
    optional_artifacts : Optional[typing.Collection[str]]
        Names of artifacts that publication are permitted to contain. Default: empty
        list.
    metadata_schema : Optional[Mapping[str, Any]]
        A dictionary describing a schema used to validate publication metadata.
        In the style of the cerberus library
        (https://docs.python-cerberus.org/en/stable/). If None, no validation
        will be performed. Default: None.
    allow_unspecified_artifacts : Boolean, optional
        Is it permissible for a publication to have unknown artifacts? Default: False.
    is_ordered : Boolean, optional
        Should the publications be considered ordered by their keys? Default: False

    Example
    -------

    The following schema requires that all publications contain a "homework.pdf"
    artifact and a "solution.pdf" artifact. The metadata for each publication must
    contain a "due_date" key with a value that is a string.

    >>> schema = PublicationSchema(
    ...     required_artifacts=["homework.pdf", "solution.pdf"],
    ...     metadata_schema={
    ...         "due_date": {"type": "string"}
    ...     }
    ... )

    """

    required_artifacts: typing.Collection[str]
    optional_artifacts: typing.Optional[typing.Collection[str]] = None
    metadata_schema: typing.Optional[typing.Mapping[str, typing.Mapping]] = None
    allow_unspecified_artifacts: typing.Optional[bool] = False
    is_ordered: bool = False


# serialize() and deserialize() --------------------------------------------------------


def serialize(node) -> str:
    """Serialize the universe/collection/publication/artifact to JSON.

    Parameters
    ----------
    node : Union[Universe, Collection, Publication, Artifact]
        The thing to serialize as JSON.

    Returns
    -------
    str
        The object serialized as JSON.

    """

    def object_serializer(o):
        """Generic serializer for unknown objects."""
        return str(o)

    if isinstance(node, Artifact):
        dct = dataclasses.asdict(node)
    else:
        dct = node._deep_asdict()

    return json.dumps(dct, default=object_serializer, indent=4)


# the forms serialize() writes dates and datetimes in: str() of a date, or of a
# datetime (with microseconds and an offset, if it has them)
_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATETIME_PATTERN = re.compile(
    r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(\.\d{6})?([+-]\d{2}:\d{2})?"
)


def _convert_to_time(s: str) -> datetime.date | datetime.datetime:
    """Convert a string written by serialize() to a date or datetime object.

    Only the exact forms serialize() writes are converted: other strings that
    look like dates (e.g. "20250101" or "2025-W40", which
    ``datetime.date.fromisoformat`` also accepts) stay strings.

    Raises
    ------
    ValueError
        If the string is not a date or datetime in those forms.

    """
    if _DATE_PATTERN.fullmatch(s):
        return datetime.date.fromisoformat(s)
    if _DATETIME_PATTERN.fullmatch(s):
        return datetime.datetime.fromisoformat(s)
    raise ValueError("Not a time.")


def deserialize(s: str) -> Universe | Collection | Publication | Artifact:
    """Reconstruct a universe/collection/publication/artifact from JSON.

    Parameters
    ----------
    s : str
        The JSON to deserialize.

    Returns
    -------
    Universe/Collection/Publication/Artifact
        The reconstructed object; its type is inferred from the string.

    """

    # we need to pass a hook to json.loads in order to automatically convert
    # datestring to date/datetime objects
    def hook(pairs):
        """Hook for json.loads to convert date/time-like values."""
        d = {}
        for k, v in pairs:
            if isinstance(v, str):
                try:
                    d[k] = _convert_to_time(v)
                except ValueError:
                    d[k] = v
            else:
                d[k] = v
        return d

    dct = json.loads(s, object_pairs_hook=hook)

    # infer what we're reconstructing
    if "collections" in dct:
        type_ = Universe
    elif "publications" in dct:
        type_ = Collection  # type: ignore
    elif "artifacts" in dct:
        type_ = Publication  # type: ignore
    else:
        return _artifact_from_dict(dct)

    return type_._deep_fromdict(dct)
