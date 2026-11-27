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


def parse_collection(
    raw_contents: dict,
    *,
    source: pathlib.Path,
    vars: Mapping[str, Any],
    course: Optional[Mapping[str, Any]] = None,
    line_of: Optional[Callable[[Sequence[Any]], Optional[int]]] = None,
) -> Collection[UnbuiltArtifact]:
    """Build a :class:`Collection` from a "raw" dictionary of collection contents.

    The collection has no publications: they are read from their own
    ``publication.yaml`` files, and added to it later.

    Parameters
    ----------
    raw_contents : dict
        The parsed YAML dictionary from a ``collection.yaml`` file.
    source : Path
        The file that the data was read from, used for error messages.
    vars : Mapping[str, Any]
        A dictionary of variables available during interpolation through the
        ``${vars}`` variable.
    line_of : Callable[[Sequence[Any]], int | None] | None
        The line of a keypath in *source*, for error messages that mention a
        second place in it (e.g., the template a ``!template`` is inside).

    Returns
    -------
    Collection
        The collection, with no publications.

    Raises
    ------
    DiscoveryError
        If the collection contents are invalid.

    """
    if not isinstance(raw_contents, dict):
        found = "empty" if raw_contents is None else f"a {type(raw_contents).__name__}"
        raise DiscoveryError(
            f"must be a mapping with a publication_schema key, but it is {found}.",
            source,
        )

    try:
        resolved: Dict[str, Any] = resolve(
            cast(smartconfig.types.ConfigurationDict, raw_contents),
            COLLECTION_SCHEMA,
            global_variables={
                "vars": vars,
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

    # the schema each publication's metadata is resolved with must be valid
    metadata_schema = resolved["publication_schema"]["metadata_schema"]
    if metadata_schema is not None:
        try:
            smartconfig.validate_schema({"type": "dict", **metadata_schema})
        except smartconfig.exceptions.InvalidSchemaError as exc:
            keypath = ("publication_schema", "metadata_schema", *exc.keypath)
            raise DiscoveryError.at(exc.reason, keypath, source) from None

    publication_schema = PublicationSchema(**resolved["publication_schema"])
    templates = resolved.get("templates")
    return Collection(
        publication_schema=publication_schema, publications={}, templates=templates
    )
