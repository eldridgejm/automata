"""Provides parse_publication(), which builds a Publication from raw parsed YAML."""

import pathlib
from typing import (
    Any,
    Callable,
    Dict,
    Mapping,
    MutableMapping,
    Optional,
    Sequence,
    cast,
)

import smartconfig

from ..util.resolution import explain, resolve
from ..util.yaml import SourceMap, value_at
from ._types import Publication, PublicationSchema, UnbuiltArtifact
from .exceptions import DiscoveryError


def _make_publication_schema(publication_schema: PublicationSchema) -> dict:
    """Construct a smartconfig schema for validating and resolving a publication.

    A function is necessary here in order to dynamically convert the
    PublicationSchema object given as input into a smartconfig schema
    dictionary.

    Parameters
    ----------
    publication_schema : PublicationSchema
        The schema that describes the necessary artifacts of the publication
        and what metadata it should have.

    Returns
    -------
    dict
        The smartconfig schema for the publication.

    """
    artifact_schema = {
        "type": "dict",
        "optional_keys": {
            "path": {"type": "string", "nullable": True, "default": None},
            "recipe": {"type": "string", "nullable": True, "default": None},
            "ready": {"type": "boolean", "default": True},
            "missing_ok": {"type": "boolean", "default": False},
            "release_time": {"type": "datetime", "nullable": True, "default": None},
        },
    }

    artifacts_schema: dict[str, Any] = {
        "type": "dict",
        "required_keys": {},
        "optional_keys": {},
    }

    if publication_schema.required_artifacts is not None:
        for artifact_key in publication_schema.required_artifacts:
            artifacts_schema["required_keys"][artifact_key] = artifact_schema

    if publication_schema.optional_artifacts is not None:
        for artifact_key in publication_schema.optional_artifacts:
            artifacts_schema["optional_keys"][artifact_key] = artifact_schema

    if publication_schema.allow_unspecified_artifacts:
        artifacts_schema["extra_keys_schema"] = artifact_schema

    schema: dict[str, Any] = {
        "type": "dict",
        "required_keys": {"artifacts": artifacts_schema},
        "optional_keys": {},
    }

    if publication_schema.metadata_schema is not None:
        schema["optional_keys"]["metadata"] = {
            "type": "dict",
            **publication_schema.metadata_schema,
            # a publication without metadata gets the schema's defaults, or a
            # "missing key" error for a required key
            "default": {},
        }
    else:
        schema["optional_keys"]["metadata"] = {"type": "any", "default": {}}

    return schema


_NO_PREVIOUS = (
    "'previous' is undefined: only publications in an ordered collection "
    "(with is_ordered: true in its schema) have a previous one, and the first "
    "of them has none."
)


def _check_artifact_key(key: str) -> None:
    """Raise a DiscoveryError if the artifact key *key* isn't a relative path
    inside its publication (it is where the artifact is exported to)."""
    # an absolute key starts with an empty part; a directory's may end with "/"
    normalized = key.replace("\\", "/")
    segments = normalized.removesuffix("/").split("/")
    if any(segment in ("", ".", "..") for segment in segments):
        raise DiscoveryError(
            f"The artifact key {key!r} isn't a relative path inside the "
            f"publication. An artifact is exported to its key, so the key must "
            f"be a relative path with no empty, '.' or '..' parts (e.g. "
            f"'homework.pdf', 'data/hw.csv' or 'problems/').",
            ("artifacts", key),
        )


def parse_publication(
    raw_contents: smartconfig.types.ConfigurationDict,
    workdir: pathlib.Path,
    *,
    publication_schema: PublicationSchema,
    vars: Mapping[str, Any],
    course: Optional[Mapping[str, Any]] = None,
    previous: Optional[Publication] = None,
    templates: Optional[Mapping[str, Any]] = None,
    line_of: Optional[Callable[[Sequence[Any]], Optional[int]]] = None,
    source_map: SourceMap | None = None,
) -> Publication[UnbuiltArtifact]:
    """Create a :class:`Publication` from raw (pre-YAML-parsed) contents.

    Parameters
    ----------
    raw_contents : smartconfig.types.ConfigurationDict
        The raw dictionary describing the publication (same structure as a
        parsed publication.yaml).
    workdir : Path
        The working directory for artifact recipes and paths.
    publication_schema : PublicationSchema
        A schema that describes the necessary artifacts of the publication and
        what metadata it should have.
    vars : Mapping[str, Any]
        A dictionary of variables that will be available during interpolation
        through the ``${vars}`` variable.
    previous : Optional[Publication]
        The previous publication, available during interpolation through the
        ``${previous}`` variable. Default: None.
    line_of : Callable[[Sequence[Any]], int | None] | None
        The line of a keypath of the publication, for error messages that
        mention a second place in it (e.g., the template a ``!template`` is
        inside). Default: None.
    source_map : SourceMap | None
        The source map of ``publication.yaml``. If it names the file, the
        publication can ``!include`` files, relative to it, and the source map
        of each included file is added to it. Default: None.

    Returns
    -------
    Publication
        The publication, along with its artifacts as :class:`UnbuiltArtifact` objects.

    Raises
    ------
    DiscoveryError
        If the publication's contents are invalid, with the keypath of the
        problem (to be located in the file, see
        :func:`automata.util.resolution.located`).

    """
    # the publication is resolved as "this", beside the previous publication and
    # the templates it may refer to
    combined_dict: dict[str, Any] = {"this": raw_contents}
    combined_schema: dict[str, Any] = {
        "type": "dict",
        "required_keys": {"this": _make_publication_schema(publication_schema)},
        "optional_keys": {},
    }
    if previous is not None:
        # the previous publication is already resolved: marked raw, its values
        # (e.g. a !raw "${OUT}") aren't interpolated a second time
        combined_dict["previous"] = {"__raw__": previous._deep_asdict()}
        combined_schema["optional_keys"]["previous"] = {"type": "any"}
    if templates is not None:
        combined_dict["templates"] = templates
        combined_schema["optional_keys"]["templates"] = {"type": "any"}

    # includes are recorded at their keypaths in combined_dict, and copied to
    # source_map without the "this" they are nested under
    base_path = None
    combined_map = None
    if source_map is not None and source_map.file is not None:
        base_path = source_map.file.parent
        combined_map = SourceMap(file=source_map.file)

    try:
        resolved: Dict[str, Any] = resolve(
            cast(smartconfig.types.ConfigurationDict, combined_dict),
            combined_schema,
            base_path=base_path,
            source_map=combined_map,
            global_variables={
                "vars": vars,
                "course": course if course is not None else {},
            },
        )["this"]
    except smartconfig.exceptions.ResolutionError as exc:
        # report keypaths as written
        keypath = tuple(exc.keypath)
        if keypath[:1] == ("this",):
            keypath = keypath[1:]
        # smartconfig 0.6 names the undefined name, rather than giving a
        # reason ("'previous' is undefined") to be compared
        if (
            isinstance(exc, smartconfig.exceptions.UndefinedNameError)
            and exc.name == "previous"
            and previous is None
        ):
            reason = _NO_PREVIOUS
        else:
            reason = explain(
                exc,
                keypath,
                located=(
                    value_at(raw_contents, keypath)
                    if source_map is None
                    else source_map.value_at(keypath)
                ),
                line_of=line_of,
            )
        raise DiscoveryError(reason, keypath) from None
    finally:
        if source_map is not None and combined_map is not None:
            for included_at, included_map in combined_map.includes.items():
                if included_at[:1] == ("this",):
                    source_map.add_include(included_at[1:], included_map)

    artifacts: MutableMapping[str, UnbuiltArtifact] = {}
    for key, definition in resolved["artifacts"].items():
        _check_artifact_key(key)
        if definition["path"] is None:
            definition["path"] = key

        assert isinstance(key, str)

        artifacts[key] = UnbuiltArtifact(workdir=workdir.absolute(), **definition)

    return Publication[UnbuiltArtifact](
        metadata=resolved["metadata"],
        artifacts=artifacts,
    )
