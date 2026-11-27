"""Provides parse_collection(), which builds an empty Collection from a dict."""

import pathlib
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, cast

import smartconfig

from ..util.resolution import explain, resolve
from ..util.yaml import value_at
from ._types import Collection, PublicationSchema, UnbuiltArtifact
from .exceptions import DiscoveryError


# A collection's templates are copied into publication.yaml by !use, and evaluated
# there as plain values; a template inside one would be copied as a template, into
# a field that can't take one. smartconfig allows templates inside templates, so
# automata rejects them here, when collection.yaml is read, naming the template
# around it.
def _template_without_inner_templates(
    config: Any, keypath: smartconfig.types.KeyPath
) -> smartconfig.types.Schema:
    """The schema of a collection template's value: anything, but without a
    ``!template`` inside it.

    Parameters
    ----------
    config : Any
        The template's value, as written.
    keypath : KeyPath
        The template's keypath.

    Returns
    -------
    Schema
        ``{"type": "any"}``.

    Raises
    ------
    smartconfig.exceptions.UnexpectedTemplateError
        If there is a ``!template`` inside *config*; its ``enclosing`` is the
        template's keypath.

    """

    def check(value: Any, at: tuple[str, ...]) -> None:
        if isinstance(value, dict):
            if "__template__" in value:
                raise smartconfig.exceptions.UnexpectedTemplateError(
                    "A collection's template can't contain a template.",
                    at,
                    enclosing=tuple(keypath),
                )
            for key, item in value.items():
                check(item, (*at, str(key)))
        elif isinstance(value, list):
            for i, item in enumerate(value):
                check(item, (*at, str(i)))

    check(config, tuple(keypath))
    return {"type": "any"}


# the smartconfig schema describing a valid collection.
COLLECTION_SCHEMA = {
    "type": "dict",
    "required_keys": {
        "publication_schema": {
            "type": "dict",
            "required_keys": {
                "required_artifacts": {
                    "type": "list",
                    "element_schema": {"type": "string"},
                }
            },
            "optional_keys": {
                "optional_artifacts": {
                    "type": "list",
                    "element_schema": {"type": "string"},
                    "default": [],
                },
                "metadata_schema": {
                    "type": "dict",
                    "extra_keys_schema": {"type": "any"},
                    "default": None,
                    "nullable": True,
                },
                "allow_unspecified_artifacts": {
                    "type": "boolean",
                    "default": False,
                },
                "is_ordered": {"type": "boolean", "default": False},
            },
        }
    },
    "optional_keys": {
        # each template is only copied by !use (so has no parameters), and must
        # be written as one: a plain value here would be evaluated too early.
        # Templates inside it are not allowed.
        "templates": {
            "type": "dict",
            "extra_keys_schema": {
                "type": "template",
                "schema": _template_without_inner_templates,
                "parameters": [],
            },
            "nullable": True,
            "default": None,
        },
    },
}


def _resolve_collection(
    raw_contents: smartconfig.types.ConfigurationDict,
    vars: Optional[Mapping[str, Any]],
    source: pathlib.Path,
    course: Optional[Mapping[str, Any]] = None,
    line_of: Optional[Callable[[Sequence[Any]], Optional[int]]] = None,
) -> dict:
    """Resolves (interpolates and parses) raw collection contents.

    Parameters
    ----------
    raw_contents : smartconfig.types.ConfigurationDict
        The raw dictionary describing the collection.
    vars : Optional[Mapping[str, Any]]
        A dictionary of variables available during interpolation through the
        ``${vars}`` variable.
    source : Path
        The file that the data was read from, used for error messages.
    line_of : Callable[[Sequence[Any]], int | None] | None
        The line of a keypath in *source*, for error messages that mention a
        second place in it.

    Returns
    -------
    dict
        The resolved dictionary.

    Raises
    ------
    DiscoveryError
        If the collection contents are invalid.

    """
    contents = cast(smartconfig.types.ConfigurationDict, raw_contents)

    try:
        resolved: Dict[str, Any] = resolve(
            contents,
            COLLECTION_SCHEMA,
            global_variables={
                "vars": vars if vars is not None else {},
                "course": course if course is not None else {},
            },
        )
    except smartconfig.exceptions.ResolutionError as exc:
        reason = explain(
            exc,
            exc.keypath,
            located=value_at(raw_contents, exc.keypath),
            line_of=line_of,
        )
        raise DiscoveryError.at(reason, tuple(exc.keypath), source) from None

    _validate_metadata_schema(resolved["publication_schema"]["metadata_schema"], source)

    return cast(Dict[str, Any], resolved)


def _validate_metadata_schema(
    metadata_schema: Optional[Mapping[str, str]],
    source: pathlib.Path,
):
    """Ensures that the publication metadata schema provided is valid.

    If the function runs without raising an exception, the schema is valid.
    Otherwise, it raises a DiscoveryError.

    Parameters
    ----------
    metadata_schema : Optional[Mapping[str, str]]
        The metadata schema to validate. If the schema is None, this function
        automatically returns.
    source : Path
        The file that the data was read from, used for error messages.

    Raises
    ------
    DiscoveryError
        If the metadata schema is invalid.

    """
    if metadata_schema is None:
        return

    try:
        smartconfig.validate_schema({"type": "dict", **metadata_schema})
    except smartconfig.exceptions.InvalidSchemaError as exc:
        keypath = ("publication_schema", "metadata_schema", *exc.keypath)
        raise DiscoveryError.at(exc.reason, keypath, source) from None


def parse_collection(
    raw_contents: dict,
    *,
    source: pathlib.Path,
    vars: Optional[Mapping[str, Any]] = None,
    course: Optional[Mapping[str, Any]] = None,
    line_of: Optional[Callable[[Sequence[Any]], Optional[int]]] = None,
) -> tuple[Collection[UnbuiltArtifact], Optional[dict]]:
    """Build a :class:`Collection` from a "raw" dictionary of collection contents.

    If the contents include a ``publications`` key, the raw (unresolved) publications
    dict is extracted and returned separately. It is not included in the smartconfig
    resolution of the collection itself, because each publication needs its own
    resolution pass in order to validate the publication schema defined in the
    collection specification against each publication individually.

    Parameters
    ----------
    raw_contents : dict
        The parsed YAML dictionary from a ``collection.yaml`` file.
    source : Path
        The file that the data was read from, used for error messages.
    vars : Optional[Mapping[str, Any]]
        A dictionary of variables available during interpolation through the
        ``${vars}`` variable. If None, no variables will be made available.
    line_of : Callable[[Sequence[Any]], int | None] | None
        The line of a keypath in *source*, for error messages that mention a
        second place in it (e.g., the template a ``!template`` is inside).

    Returns
    -------
    tuple[Collection, Optional[dict]]
        The collection object (with no attached publications) and the raw
        inline publications dict, or ``None`` if no ``publications`` key
        was present.

    """
    if vars is None:
        vars = {}

    if not isinstance(raw_contents, dict):
        found = "empty" if raw_contents is None else f"a {type(raw_contents).__name__}"
        raise DiscoveryError(
            f"must be a mapping with a publication_schema key, but it is {found}.",
            source,
        )

    raw_publications = raw_contents.pop("publications", None)

    resolved = _resolve_collection(
        raw_contents, vars, source, course=course, line_of=line_of
    )

    publication_schema = PublicationSchema(**resolved["publication_schema"])
    templates = resolved.get("templates")
    collection = Collection(
        publication_schema=publication_schema, publications={}, templates=templates
    )
    return collection, raw_publications
