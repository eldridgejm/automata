import dataclasses
import datetime
import fnmatch
import re
import zoneinfo
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import smartconfig
import smartconfig.exceptions
import smartconfig.types

from .exceptions import Error
from .extensions import (
    EXTENSIONS_GROUP,
    THEMES_GROUP,
    Extension,
    extension_from_directory,
    extension_from_entry_point,
)
from .extensions._apply import all_extensions, check_theme
from .extensions._common import ExtensionConfigError
from .util.resolution import (
    describe_config_error,
    expand_includes,
    explain,
    only_in_a_template,
    relative_includes,
    resolve,
)
from .util.yaml import SourceMap, parse_yaml_with_source_map
from .website._elements import TEMPLATE_ONLY_NAMES

CONFIGURATION_FILENAME = "automata.yaml"


# smartconfig 0.6 has no Prototypes, so each configuration section is a
# dataclass (for attribute access) together with the schema it is resolved
# against; from_dict builds the dataclass from the resolved dict.


@dataclasses.dataclass
class WebsiteConfig:
    """Configuration for the website."""

    # theme extension spec: a string name or dict with "use"/"config" keys
    theme: Any

    # path to the directory containing the pages and materials
    content_directory: str

    # path to the output directory where the website will be built
    build_directory: str

    # name of the subdirectory within the build directory where materials will be copied
    materials_directory_name: str = "materials"

    # whether to empty the build directory before each build, so that it holds
    # only what the current build produces (top-level dot-entries such as .git
    # are kept)
    clean_build_directory: bool = True

    # suffix indicating that a file should not be rendered. If None, all files
    # will be rendered.
    no_render_suffix: str | None = ".no_render"

    # base path for the website (e.g., "/" or "/course/")
    base_path: str = "/"

    # element configurations, keyed by element name. An element called in a page
    # without a configuration (e.g., ``${ elements.schedule() }``) uses the
    # configuration given here.
    elements: dict[str, Any] = dataclasses.field(default_factory=dict)


WEBSITE_SCHEMA: smartconfig.types.Schema = {
    "type": "dict",
    "required_keys": {
        "theme": {"type": "any"},
        "content_directory": {"type": "string"},
        "build_directory": {"type": "string"},
    },
    "optional_keys": {
        "materials_directory_name": {"type": "string", "default": "materials"},
        "clean_build_directory": {"type": "boolean", "default": True},
        "no_render_suffix": {
            "type": "string",
            "nullable": True,
            "default": ".no_render",
        },
        "base_path": {"type": "string", "default": "/"},
        "elements": {
            "type": "dict",
            "extra_keys_schema": {"type": "any"},
            "default": {},
        },
    },
}


@dataclasses.dataclass
class CourseConfig:
    """The course: its name, term, and when its first week starts."""

    # e.g. "DSC 40B"
    name: str
    # e.g. "Theoretical Foundations of Data Science II"
    title: str
    # e.g. "Fall 2026"
    term: str
    # the first day of the course's first week; weeks are numbered from it
    first_week_start: datetime.date
    # the IANA time zone of the course's times (e.g. "America/Los_Angeles"):
    # times without an offset are in it, and "now" is read in it
    timezone: str
    # the number of the first week (e.g. 0, for a course with a week 0)
    first_week_number: int = 1
    instructors: list[str] = dataclasses.field(default_factory=list)
    # the course's website, e.g. "https://dsc40b.com"
    url: str | None = None


COURSE_SCHEMA: smartconfig.types.Schema = {
    "type": "dict",
    "required_keys": {
        "name": {"type": "string"},
        "title": {"type": "string"},
        "term": {"type": "string"},
        "first_week_start": {"type": "date"},
        "timezone": {"type": "string"},
    },
    "optional_keys": {
        "first_week_number": {"type": "integer", "default": 1},
        "instructors": {
            "type": "list",
            "element_schema": {"type": "string"},
            "default": [],
        },
        "url": {"type": "string", "nullable": True, "default": None},
    },
}


def course_variables(course: CourseConfig) -> dict[str, Any]:
    """The course as templates see it (e.g. ``${ course.name }``)."""
    return {
        "name": course.name,
        "title": course.title,
        "term": course.term,
        "first_week_start": course.first_week_start,
        "first_week_number": course.first_week_number,
        "timezone": course.timezone,
        "instructors": list(course.instructors),
        "url": course.url,
    }


def course_timezone(course: CourseConfig) -> zoneinfo.ZoneInfo:
    """The course's time zone.

    Raises
    ------
    ValueError
        If ``course.timezone`` isn't the name of a time zone.

    """
    try:
        return zoneinfo.ZoneInfo(course.timezone)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        raise ValueError(f'"{course.timezone}" isn\'t a time zone.') from None


def course_week_number(
    first_week_start: datetime.date, first_week_number: int, day: datetime.date
) -> int | None:
    """The number of the course week containing *day*, or None if *day* is
    before the first week."""
    weeks = (day - first_week_start).days // 7
    if weeks < 0:
        return None
    return first_week_number + weeks


@dataclasses.dataclass
class BuildConfig:
    """How the materials are built."""

    # how many recipes to run at once; by default (None), one per CPU. Those
    # of one publication still run one at a time. 1 builds the materials one
    # at a time, in order. (automata's --jobs option overrides it.)
    jobs: int | None = None


BUILD_SCHEMA: smartconfig.types.Schema = {
    "type": "dict",
    "optional_keys": {
        "jobs": {"type": "integer", "nullable": True, "default": None},
    },
    "default": {},
}


@dataclasses.dataclass
class Config:
    """Top-level configuration for automata."""

    # configuration for the website
    website: WebsiteConfig

    # the course: its name, title, term, and first week
    course: CourseConfig

    # a dictionary of variables to be made available globally, including in website
    # pages and configuration files
    vars: dict[str, Any] = dataclasses.field(default_factory=dict)

    # list of extensions to load. Each entry can be:
    # - a string: entry point name (no slashes) or directory path (with slashes)
    # - a dict with "use" (name/path) and optional "config" keys
    extensions: list[Any] = dataclasses.field(default_factory=list)

    # inline materials definitions. Each key is a collection name, mapping to
    # a dict with "schema" and "publications" keys.
    materials: dict[str, Any] = dataclasses.field(default_factory=dict)

    # publish/deployment configurations, keyed by name
    publish: dict[str, Any] = dataclasses.field(default_factory=dict)
    # the calendar (automata calendar): under "collections", for each
    # collection, the metadata dates to show and, optionally, a color; under
    # "events", groups of dates of their own. None if automata.yaml has no
    # calendar section (CALENDAR_SCHEMA's default), so that automata calendar
    # can say so
    calendar: dict[str, Any] | None = None
    # how the materials are built
    build: BuildConfig = dataclasses.field(default_factory=BuildConfig)
    # directories not searched for materials (nor watched by automata serve):
    # paths relative to the project, which may be globs (e.g. "past-*")
    ignore: list[str] = dataclasses.field(default_factory=list)

    @classmethod
    def from_dict(cls, resolved: dict[str, Any]) -> "Config":
        """The configuration, from automata.yaml resolved against CONFIG_SCHEMA."""
        return cls(
            **{
                **resolved,
                "website": WebsiteConfig(**resolved["website"]),
                "course": CourseConfig(**resolved["course"]),
                "build": BuildConfig(**resolved["build"]),
            }
        )


def _any_dict() -> smartconfig.types.Schema:
    """The schema of a dict of anything, empty by default."""
    return {"type": "dict", "extra_keys_schema": {"type": "any"}, "default": {}}


# the calendar's schema lives here rather than in _calendar.py, which imports
# this module (for course_week_number), so that importing it here isn't circular

# a collection's label: a template, as the calendar fills it in for each
# publication (there is no render context); None labels it "<publication> <key>"
_CALENDAR_LABEL_SCHEMA: smartconfig.types.Schema = {
    "type": "template",
    "schema": {"type": "string"},
    "parameters": ["publication", "vars", "course"],
    "nullable": True,
}

# a collection's or event group's color, checked by the calendar
_CALENDAR_COLOR_SCHEMA: smartconfig.types.Schema = {
    "type": "string",
    "nullable": True,
    "default": None,
}

CALENDAR_SCHEMA: smartconfig.types.Schema = {
    "type": "dict",
    "optional_keys": {
        # for each collection, the metadata keys whose dates to show, each with
        # a label
        "collections": {
            "type": "dict",
            "extra_keys_schema": {
                "type": "dict",
                "required_keys": {
                    "dates": {
                        "type": "dict",
                        "extra_keys_schema": _CALENDAR_LABEL_SCHEMA,
                    },
                },
                "optional_keys": {"color": _CALENDAR_COLOR_SCHEMA},
            },
            "default": {},
        },
        # groups of events of their own, each with a (plain) label and a date
        "events": {
            "type": "dict",
            "extra_keys_schema": {
                "type": "dict",
                "required_keys": {
                    "dates": {
                        "type": "list",
                        "element_schema": {
                            "type": "dict",
                            "required_keys": {
                                "label": {"type": "string"},
                                # read by the calendar, as a date or a datetime
                                "date": {"type": "any"},
                            },
                            "optional_keys": {
                                "end": {
                                    "type": "any",
                                    "nullable": True,
                                    "default": None,
                                }
                            },
                        },
                    },
                },
                "optional_keys": {"color": _CALENDAR_COLOR_SCHEMA},
            },
            "default": {},
        },
    },
    "nullable": True,
    "default": None,
}


CONFIG_SCHEMA: smartconfig.types.Schema = {
    "type": "dict",
    "required_keys": {
        "website": WEBSITE_SCHEMA,
        "course": COURSE_SCHEMA,
    },
    "optional_keys": {
        "vars": _any_dict(),
        "extensions": {
            "type": "list",
            "element_schema": {"type": "any"},
            "default": [],
        },
        "materials": _any_dict(),
        "publish": _any_dict(),
        # the calendar's shape is checked when automata.yaml is read, so its
        # errors are located like any other; a missing section stays None,
        # telling it apart from an empty one
        "calendar": CALENDAR_SCHEMA,
        "build": BUILD_SCHEMA,
        "ignore": {
            "type": "list",
            "element_schema": {"type": "string"},
            "default": [],
        },
    },
}


def is_ignored(directory: Path, root: Path, patterns: list[str]) -> bool:
    """Whether *directory* matches one of *patterns*: paths relative to
    *root*, which may be globs."""
    try:
        relative = directory.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return False
    return any(
        fnmatch.fnmatchcase(relative, pattern.strip("/")) for pattern in patterns
    )


def find_config(start_path: Path) -> Path | None:
    """Find the automata.yaml config file by searching upwards from start_path.

    This function walks up the directory tree from the given path until it finds
    an automata.yaml file or reaches the filesystem root.

    Parameters
    ----------
    start_path : Path
        The path to start searching from. If this is a file, searching starts
        from its parent directory.

    Returns
    -------
    Path | None
        The path to the automata.yaml config file if found, None otherwise.

    """
    if start_path.is_file():
        search_dir = start_path.parent.resolve()
    else:
        search_dir = start_path.resolve()

    while search_dir != search_dir.parent:
        candidate = search_dir / CONFIGURATION_FILENAME
        if candidate.is_file():
            return candidate
        search_dir = search_dir.parent

    return None


# the elements' schemas, keyed by element name, as given by
# automata.website.element_schemas
ElementSchemas = Mapping[str, smartconfig.types.Schema]


def read_config(path: Path, element_schemas: ElementSchemas | None = None) -> Config:
    """Read the configuration from the given yaml file.

    Parameters
    ----------
    path : Path
        Path to the YAML configuration file.
    element_schemas : Mapping[str, Schema] | None
        As in :func:`read_config_with_source_map`.

    Returns
    -------
    Config
        The resolved configuration.

    Raises
    ------
    automata.exceptions.Error
        If the configuration is invalid or does not match the schema.

    """
    config, _ = read_config_with_source_map(path, element_schemas=element_schemas)
    return config


def read_config_with_source_map(
    path: Path, element_schemas: ElementSchemas | None = None
) -> tuple[Config, SourceMap]:
    """Read the configuration, also returning the line of each of its keypaths.

    The source map includes the files included with ``__include__``, so that
    errors found later (e.g., in extension or element configuration) can give
    the file and line.

    The configuration is read in two passes, since the elements, and so the
    schemas ``website.elements`` is resolved against, are known only once the
    theme and extensions are loaded, which takes the rest of the configuration.
    Without *element_schemas* (the first pass), ``website.elements`` is left as
    written. With them (the second), each element's configuration is resolved
    against its schema: its types are converted, its defaults filled in, and its
    template fields become :class:`smartconfig.types.Template` objects located
    at ``website.elements.<name>...``. Read times in the course's time zone
    (see :func:`automata.util.resolution.times_in`) for the second pass.

    Parameters
    ----------
    path : Path
        Path to the YAML configuration file.
    element_schemas : Mapping[str, Schema] | None
        The schema of each element's configuration, keyed by element name (see
        :func:`automata.website.element_schemas`), or None to leave
        ``website.elements`` as written.

    Returns
    -------
    tuple[Config, SourceMap]
        The resolved configuration, and its source map.

    Raises
    ------
    automata.exceptions.Error
        If the configuration is invalid or does not match the schema, or (with
        *element_schemas*) configures an element not among them.

    """
    yaml_content = path.read_text()
    config_dict, source_map = parse_yaml_with_source_map(yaml_content, source=path)
    if config_dict is None:
        raise Error(f"{path} is empty.")

    # website.elements may be in an included file (or website, or the whole
    # configuration, may be); its includes are read here, so that it can be left
    # as written, or its element names checked, before it is resolved
    config_dict = _inline_includes(config_dict, _ELEMENTS, path.parent, source_map)
    if element_schemas is None:
        config_dict = _elements_as_written(config_dict)
        schema = CONFIG_SCHEMA
    else:
        _check_element_names(config_dict, element_schemas, path, source_map)
        schema = _config_schema(element_schemas)

    # the materials are resolved when they are discovered, publication by
    # publication (so that each can refer to itself, as "this", and to the one
    # before it, as "previous"), not with the rest of the configuration
    materials = config_dict.pop("materials", {})

    try:
        resolved = resolve(
            config_dict, schema, base_path=path.parent, source_map=source_map
        )
    except (
        smartconfig.exceptions.ResolutionError,
        smartconfig.exceptions.InvalidSchemaError,
    ) as e:
        # "materials" is the (empty) default, while the rest is resolved. An
        # element's configuration is different: a template in it can use the
        # materials, and the render context's other names
        in_elements = tuple(e.keypath[: len(_ELEMENTS)]) == _ELEMENTS
        located = source_map.value_at(e.keypath)
        if re.match(r"""'materials' is undefined|"materials" has no key""", e.reason):
            if in_elements:
                reason = only_in_a_template("materials")
            else:
                reason = _REFERENCE_TO_MATERIALS
        else:
            reason = explain(
                e,
                e.keypath,
                located,
                deferred_names=TEMPLATE_ONLY_NAMES if in_elements else (),
                line_of=lambda keypath: source_map.locate(keypath)[1],
            )
        raise Error(
            describe_config_error(reason, e.keypath, file=path, source_map=source_map)
        ) from None

    config = Config.from_dict(resolved)

    try:
        course_timezone(config.course)
    except ValueError:
        raise Error(
            describe_config_error(
                f'"{config.course.timezone}" isn\'t a time zone. Use a name from '
                f'the IANA time zone database, like "America/Los_Angeles".',
                ("course", "timezone"),
                file=path,
                source_map=source_map,
            )
        ) from None

    if config.build.jobs is not None and config.build.jobs < 1:
        raise Error(
            describe_config_error(
                f"build.jobs must be at least 1 (or null, for one per CPU), not "
                f"{config.build.jobs}.",
                ("build", "jobs"),
                file=path,
                source_map=source_map,
            )
        )

    materials = expand_includes(
        materials, path.parent, path, source_map, keypath=("materials",)
    )
    if not isinstance(materials, dict):
        raise Error(
            describe_config_error(
                "materials must be a mapping of collection names to collections.",
                ("materials",),
                file=path,
                source_map=source_map,
            )
        )
    config.materials = materials
    return config, source_map


# where the elements' configurations are
_ELEMENTS = ("website", "elements")


def _inline_includes(
    data: Any,
    keys: tuple[str, ...],
    directory: Path,
    source_map: SourceMap,
    keypath: tuple[str, ...] = (),
) -> Any:
    """*data* with each ``__include__`` on the way to *keys* (and at *keys*)
    replaced by the contents of the file it names, as the ``include`` function
    of :func:`automata.util.resolution.resolve` would, recording each in
    *source_map*.

    An include that can't be read here (its path has ``${ ... }``, or the file
    is missing or invalid) is left as is, for resolution to report.

    """
    included = _inline_include(data, directory, source_map, keypath)
    while included is not data:
        data = included
        included = _inline_include(data, directory, source_map, keypath)
    if not keys or not isinstance(data, dict) or keys[0] not in data:
        return data
    key = keys[0]
    return {
        **data,
        key: _inline_includes(
            data[key], keys[1:], directory, source_map, (*keypath, key)
        ),
    }


def _inline_include(
    data: Any, directory: Path, source_map: SourceMap, keypath: tuple[str, ...]
) -> Any:
    """The contents of the file *data* includes, or *data* itself if it isn't an
    include that can be read here (see :func:`_inline_includes`)."""
    if not (isinstance(data, dict) and list(data) == ["__include__"]):
        return data
    target = data["__include__"]
    if not isinstance(target, str) or "${" in target:
        return data
    include_path = (directory / target).absolute()
    try:
        included, included_map = parse_yaml_with_source_map(
            include_path.read_text(), source=include_path
        )
    except (OSError, Error):
        return data
    source_map.add_include(keypath, included_map)
    # includes in the included file are relative to it
    return relative_includes(included, include_path.parent)


def _elements_as_written(config_dict: Any) -> Any:
    """*config_dict* with website.elements marked raw, so that resolving it
    leaves the elements' configurations as written."""
    website = config_dict.get("website") if isinstance(config_dict, dict) else None
    if not isinstance(website, dict) or "elements" not in website:
        return config_dict
    return {
        **config_dict,
        "website": {**website, "elements": {"__raw__": website["elements"]}},
    }


def _check_element_names(
    config_dict: Any,
    element_schemas: ElementSchemas,
    path: Path,
    source_map: SourceMap,
) -> None:
    """Raise an Error if website.elements, as written, configures an element
    not in *element_schemas*.

    (Resolving would also find it, as an unexpected key, but without saying
    which elements there are.)

    """
    website = config_dict.get("website") if isinstance(config_dict, dict) else None
    elements = website.get("elements") if isinstance(website, dict) else None
    # an include not read by _inline_includes is left to resolution
    if not isinstance(elements, dict) or "__include__" in elements:
        return
    unknown = sorted(set(elements) - set(element_schemas))
    if not unknown:
        return
    available = ", ".join(sorted(element_schemas)) or "none"
    file, line = source_map.locate((*_ELEMENTS, unknown[0]))
    raise Error(
        describe_config_error(
            f"website.elements configures unknown element(s): "
            f"{', '.join(unknown)}. Available elements: {available}.",
            file=file or path,
            line=line,
        )
    )


def _config_schema(element_schemas: ElementSchemas) -> smartconfig.types.Schema:
    """CONFIG_SCHEMA, with website.elements resolved against *element_schemas*."""
    elements: smartconfig.types.Schema = {
        "type": "dict",
        "optional_keys": dict(element_schemas),
        "default": {},
    }
    website: smartconfig.types.Schema = {
        **WEBSITE_SCHEMA,
        "optional_keys": {**WEBSITE_SCHEMA["optional_keys"], "elements": elements},
    }
    return {
        **CONFIG_SCHEMA,
        "required_keys": {**CONFIG_SCHEMA["required_keys"], "website": website},
    }


_REFERENCE_TO_MATERIALS = (
    "'materials' is undefined: the materials are read after the rest of "
    "automata.yaml, so nothing else in it can refer to them. Define the value "
    "in vars instead, and refer to it from the materials as ${ vars.name }."
)


def _load_extension_spec(
    spec: Any,
    cwd: Path,
    group: str,
    where: str,
    source_map: SourceMap | None = None,
) -> Extension:
    """Load a single extension from a spec (string or dict).

    Parameters
    ----------
    spec : str or dict
        A string (entry point name or directory path) or a dict with
        ``"use"`` and optional ``"config"`` keys.
    cwd : Path
        Working directory for resolving relative paths.
    group : str
        The entry point group in which to look up names without slashes.

    """
    if isinstance(spec, str):
        name = spec
        ext_config = None
    elif isinstance(spec, dict):
        for key in spec:
            if key not in ("use", "config"):
                raise Error(
                    f'{where} has unknown key "{key}" (expected "use" and "config").'
                )
        if "use" not in spec:
            raise Error(
                f'{where} must have a "use" key, naming the extension or giving '
                f"its path."
            )
        name = spec["use"]
        if not isinstance(name, str):
            raise Error(f'"use" in {where} must be a string, not {name!r}.')
        ext_config = spec.get("config")
    else:
        raise Error(
            f"Invalid extension spec in {where}: {spec!r}. Give a name, a path, or "
            f'a mapping with "use" (and optionally "config").'
        )

    try:
        if "/" in name or "\\" in name:
            # directory extensions are named after the directory itself
            return extension_from_directory(
                Path(name).name,
                cwd / name,
                config=ext_config,
                require_templates=False,
                project_directory=cwd,
                allow_python=True,
            )
        else:
            return extension_from_entry_point(name, config=ext_config, group=group)
    except ExtensionConfigError as e:
        keypath = (*where.split("."), "config", *e.cause.keypath)
        raise Error(
            describe_config_error(
                e.cause.reason,
                keypath,
                file=cwd / CONFIGURATION_FILENAME,
                source_map=source_map,
            )
        ) from None


def load_extensions(
    config: Config, cwd: Path, source_map: SourceMap | None = None
) -> tuple[Extension, list[Extension]]:
    """Load the theme and extensions from the configuration.

    The theme is looked up in the ``automata.themes`` entry point group, and
    extensions in ``automata.extensions``. Paths containing a slash are loaded
    from directories, and named after the directory.

    Parameters
    ----------
    config : Config
        The resolved configuration.
    cwd : Path
        Working directory for resolving relative paths.
    source_map : SourceMap | None
        The source map of ``automata.yaml``, used to give the line of
        configuration errors.

    Returns
    -------
    tuple[Extension, list[Extension]]
        The theme, and the other extensions in the order they are listed.

    Raises
    ------
    automata.exceptions.Error
        If an extension cannot be loaded, the theme does not provide a
        ``page.html`` template, or two different extensions share a name.

    """
    theme = _load_extension_spec(
        config.website.theme, cwd, THEMES_GROUP, "website.theme", source_map
    )
    check_theme(theme)

    extensions = [
        _load_extension_spec(spec, cwd, EXTENSIONS_GROUP, f"extensions.{i}", source_map)
        for i, spec in enumerate(config.extensions)
    ]

    # raises if two different extensions share a name
    all_extensions([theme, *extensions])

    return theme, extensions
