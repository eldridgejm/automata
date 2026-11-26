import dataclasses
import datetime
import fnmatch
import re
import zoneinfo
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
    explain_undefined,
    resolve,
)
from .util.yaml import SourceMap, parse_yaml_with_source_map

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


def read_config(path: Path) -> Config:
    """Read the configuration from the given yaml file.

    Parameters
    ----------
    path : Path
        Path to the YAML configuration file.

    Returns
    -------
    Config
        The resolved configuration.

    Raises
    ------
    automata.exceptions.Error
        If the configuration is invalid or does not match the schema.

    """
    config, _ = read_config_with_source_map(path)
    return config


def read_config_with_source_map(path: Path) -> tuple[Config, SourceMap]:
    """Read the configuration, also returning the line of each of its keypaths.

    The source map includes the files included with ``__include__``, so that
    errors found later (e.g., in extension or element configuration) can give
    the file and line.

    Parameters
    ----------
    path : Path
        Path to the YAML configuration file.

    Returns
    -------
    tuple[Config, SourceMap]
        The resolved configuration, and its source map.

    Raises
    ------
    automata.exceptions.Error
        If the configuration is invalid or does not match the schema.

    """
    yaml_content = path.read_text()
    config_dict, source_map = parse_yaml_with_source_map(yaml_content, source=path)
    if config_dict is None:
        raise Error(f"{path} is empty.")

    # the materials are resolved when they are discovered, publication by
    # publication (so that each can refer to itself, as "this", and to the one
    # before it, as "previous"), not with the rest of the configuration
    materials = config_dict.pop("materials", {})

    try:
        resolved = resolve(
            config_dict, CONFIG_SCHEMA, base_path=path.parent, source_map=source_map
        )
    except (
        smartconfig.exceptions.ResolutionError,
        smartconfig.exceptions.InvalidSchemaError,
    ) as e:
        # "materials" is the (empty) default, while the rest is resolved
        if re.match(r"""'materials' is undefined|"materials" has no key""", e.reason):
            reason = _REFERENCE_TO_MATERIALS
        else:
            reason = explain_undefined(
                e, e.keypath, located=source_map.value_at(e.keypath)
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
