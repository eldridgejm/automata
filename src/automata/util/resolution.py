"""Utilities for configuration resolution."""

import contextlib
import contextvars
import datetime
import difflib
import json
import types
import typing
from importlib.resources.abc import Traversable
from pathlib import Path

import smartconfig
import smartconfig.converters
import smartconfig.exceptions
import smartconfig.stdlib.datetime

from ..exceptions import Error
from .yaml import Located, SourceMap, parse_yaml_with_source_map

T = typing.TypeVar("T")


# template fields hold a smartconfig Template once resolved, and the wrapper
# {"__template__": ...} as written; dynamic schemas and evaluation need to tell
# either apart from a plain value
def is_template(config: typing.Any) -> bool:
    """Whether *config* is a template: a :class:`smartconfig.types.Template`, or
    a value as written with ``__template__`` (``!template``).

    Parameters
    ----------
    config : Any
        A configuration value, resolved or as written.

    Returns
    -------
    bool
        True if *config* is a template.

    """
    return isinstance(config, smartconfig.types.Template) or (
        isinstance(config, dict) and "__template__" in config
    )


class TemplateError(smartconfig.exceptions.ResolutionError):
    """An error evaluating a template.

    Its keypath is already the template's own full keypath (where it was
    written, followed by the path inside it), so callers must not prefix it.

    """


# a template's errors are smartconfig ResolutionErrors, whose keypath is already
# where the template was written; a distinct type lets callers that prefix the
# keypaths of other ResolutionErrors leave these alone
def evaluate_template(
    template: smartconfig.types.Template, parameters: typing.Mapping[str, typing.Any]
) -> typing.Any:
    """Evaluate *template* with *parameters*.

    Parameters
    ----------
    template : smartconfig.types.Template
        The template, as resolved from a template field.
    parameters : Mapping[str, Any]
        The values of the template's parameters: exactly its parameters, no
        more and no fewer.

    Returns
    -------
    Any
        The evaluated value, converted to the template's inner type.

    Raises
    ------
    TemplateError
        If the template cannot be evaluated, with smartconfig's reason (for an
        undefined name, including any "Did you mean") and keypath.

    """
    try:
        return template.evaluate(parameters)
    except smartconfig.exceptions.ResolutionError as e:
        raise TemplateError(e.reason, e.keypath) from e


def string_or_template_string(**extras: typing.Any) -> smartconfig.types.DynamicSchema:
    """Return a dynamic schema that accepts a plain string or a template.

    A template is written with ``__template__`` (``!template``), and resolves to
    a :class:`smartconfig.types.Template` holding the value as written; a
    configuration that has already been resolved holds the ``Template`` itself.

    Additional schema entries (e.g., nullable, default) can be passed as keyword
    arguments and will be included in the returned schema when the value is not
    a template.

    """

    def schema(
        config: smartconfig.types.Configuration, keypath: typing.Any
    ) -> smartconfig.types.Schema:
        # smartconfig 0.6 makes __template__ a Template, which only an "any"
        # (or template) field accepts; it gave the dict {"__template__": ...}
        is_template = isinstance(config, smartconfig.types.Template) or (
            isinstance(config, dict) and "__template__" in config
        )
        if is_template:
            return {"type": "any"}
        return {"type": "string", **extras}

    return schema


def unwrap_templates(
    config: smartconfig.types.Configuration,
    preserve: typing.Callable[[smartconfig.types.Configuration], bool] | None = None,
) -> smartconfig.types.Configuration:
    """Recursively replace each template with its value as written.

    After smartconfig resolution, fields that used the ``__template__`` function
    are :class:`smartconfig.types.Template` objects, holding the value as
    written. This function walks a configuration tree and replaces each with
    that value (e.g. the string ``"Homework ${ publication.metadata.number }"``),
    to be resolved later.

    Parameters
    ----------
    config : smartconfig.types.Configuration
        The configuration to process.
    preserve : Callable[[smartconfig.types.Configuration], bool] | None
        A function that takes a configuration node and returns True if it should be
        left unchanged. This can be used to selectively preserve certain
        templates. If None, all templates will be unwrapped.

    Returns
    -------
    smartconfig.types.Configuration
        The processed configuration with templates replaced by their values.

    """
    if preserve is not None:
        if preserve(config):
            return config

    if isinstance(config, smartconfig.types.Template):
        return config.source
    elif isinstance(config, dict):
        return {k: unwrap_templates(v, preserve) for k, v in config.items()}
    elif isinstance(config, list):
        return [unwrap_templates(item, preserve) for item in config]
    else:
        return config


def resolve_for_each(
    items: typing.Sequence[T],
    config: smartconfig.types.Configuration,
    schema: smartconfig.types.Schema,
    loop_variable: str = "item",
    vars: dict | None = None,
    functions: smartconfig.types.FunctionMapping | None = None,
    fixup: typing.Callable[
        [smartconfig.types.Configuration, T], smartconfig.types.Configuration
    ]
    | None = None,
) -> list[smartconfig.types.Configuration]:
    """Resolves a configuration once for each item in a sequence.

    Parameters
    ----------
    items : typing.Sequence
        The sequence of items to iterate over.
    config : smartconfig.types.Configuration
        The configuration to resolve for each item. This configuration can include
        references to the current item using the special variable `{{ item }}`.
    loop_variable : str, optional
        The variable name that will be used to represent the current item on each
        iteration.
    vars : dict | None, optional
        Additional variables to include in the resolution context. If None, no
        additional variables are included.
    functions : smartconfig.types.FunctionMapping | None, optional
        A mapping of custom functions to use during resolution. If None, the
        default functions from smartconfig will be used.
    fixup : Callable[
                [smartconfig.types.Configuration, T], smartconfig.types.Configuration
            ] | None, optional
        An optional function that takes in the resolved configuration for each item
        and the item itself, then performs any additional modifications before the
        configuration is added to the final list.

    Returns
    -------
    list
        A list of resolved configurations, one for each item in the input sequence.

    """
    if vars is None:
        vars = {}

    if functions is None:
        functions = smartconfig.DEFAULT_FUNCTIONS

    resolved_configs = []

    for item in items:
        global_vars = {**vars, loop_variable: item}
        resolved_config = resolve(
            config,
            schema,
            global_variables=global_vars,
            functions=functions,
        )

        if fixup is not None:
            resolved_config = fixup(resolved_config, item)

        resolved_configs.append(resolved_config)

    return resolved_configs


def format_keypath(keypath: typing.Sequence[typing.Any]) -> str:
    """A keypath as dotted text, quoting keys that contain dots.

    ``("artifacts", "homework.pdf", "ready")`` becomes
    ``artifacts."homework.pdf".ready``.
    """
    parts = []
    for key in keypath:
        text = str(key)
        parts.append(f'"{text}"' if "." in text else text)
    return ".".join(parts)


def describe_config_error(
    reason: str,
    keypath: typing.Sequence[typing.Any] = (),
    file: str | Path | Traversable | None = None,
    line: int | None = None,
    source_map: SourceMap | None = None,
) -> str:
    """A configuration error as ``FILE:LINE: KEYPATH: REASON``.

    The file, line, and keypath are left out when not known (or empty). The
    line is given only with a file. If *source_map* is given, the file and line
    are looked up in it (following includes), falling back to *file*.
    """
    if source_map is not None:
        located_file, line = source_map.locate(keypath)
        file = located_file or file
    parts = []
    if file is not None:
        parts.append(str(file) if line is None else f"{file}:{line}")
    if keypath:
        parts.append(format_keypath(keypath))
    parts.append(reason)
    return ": ".join(parts)


def explain_undefined(
    error: smartconfig.exceptions.ResolutionError
    | smartconfig.exceptions.InvalidSchemaError,
    keypath: typing.Sequence[typing.Any],
    located: Located | None = None,
) -> str:
    """The reason for *error*, explained if it is an undefined name.

    smartconfig suggests a close name, which is probably a typo. Otherwise,
    the value may be meant to be evaluated later, by whatever uses it, with
    !template; *located* (the value as written, at *keypath*) makes the
    example concrete.

    """
    # smartconfig 0.6 says which name is undefined, and which were available,
    # rather than a reason to be matched; it also gives "Did you mean", with
    # the same rule as automata used (difflib's closest match)
    if not isinstance(error, smartconfig.exceptions.UndefinedNameError):
        return error.reason
    if difflib.get_close_matches(error.name, error.available, n=1):
        return error.reason
    # smartconfig's list of the names available is replaced by the hint
    reason = f"'{error.name}' is undefined"

    if located is not None and located.found and isinstance(located.value, str):
        # a JSON string is a valid YAML double-quoted string
        quoted = json.dumps(located.value, ensure_ascii=False)
        prefix = "- " if located.in_list or not keypath else f"{keypath[-1]}: "
        example = f"{prefix}!template {quoted}"
    else:
        example = '!template "${ ... }"'
    return (
        f"{reason}. Either:\n"
        f"  - it's a typo; or\n"
        f"  - this value is meant to be evaluated by whatever uses it, not when "
        f"this file\n"
        f"    is read: write it as\n"
        f"      {example}"
    )


# the time zone that naive times are in: the course's, while an Automata
# project is working (see times_in), and otherwise None, the machine's
_TIMEZONE: contextvars.ContextVar[datetime.tzinfo | None] = contextvars.ContextVar(
    "timezone", default=None
)


@contextlib.contextmanager
def times_in(timezone: datetime.tzinfo | None) -> typing.Iterator[None]:
    """Read and compare times in *timezone* (None: the machine's) within the
    ``with`` block.

    Automata does this with the course's time zone around each operation, so
    that "now" is the course's time, and times with an offset are converted to
    it, whatever the machine's time zone.
    """
    token = _TIMEZONE.set(timezone)
    try:
        yield
    finally:
        _TIMEZONE.reset(token)


def local_time(value: datetime.datetime) -> datetime.datetime:
    """*value* as a naive local time.

    automata compares times as naive local times, in the time zone set by
    :func:`times_in` (or the machine's); a time with an offset (or a time zone)
    names an instant, which is converted to local time.
    """
    if value.tzinfo is None:
        return value
    return value.astimezone(_TIMEZONE.get()).replace(tzinfo=None)


def current_timezone() -> datetime.tzinfo | None:
    """The time zone set by :func:`times_in`, or None (the machine's)."""
    return _TIMEZONE.get()


def now() -> datetime.datetime:
    """The current time, as a naive local time (see :func:`local_time`)."""
    return local_time(datetime.datetime.now(datetime.UTC))


def _parse_date(value: str) -> datetime.date | datetime.datetime:
    """*value*, an ISO string or a date phrase like "7 days after 2026-01-01 at
    23:59", as a date, or a datetime if it gives a time.

    Uses the same syntax as smartconfig's ``__datetime.parse__`` function.
    """
    args = types.SimpleNamespace(input=value, keypath=())
    try:
        return smartconfig.stdlib.datetime.parse(args)  # type: ignore[arg-type]
    except smartconfig.exceptions.ResolutionError:
        raise smartconfig.exceptions.ConversionError(
            f'Cannot read "{value}" as a date or a date phrase (like '
            f'"3 days after 2026-01-01", "first monday, wednesday after '
            f'2026-01-01", or "2026-01-01 at 23:59").'
        ) from None


def _smarten(
    convert: typing.Callable[[typing.Any], T],
) -> typing.Callable[[typing.Any], T]:
    """*convert*, but reading strings with :func:`_parse_date` first.

    smartconfig's recipe for natural language dates: ``parse`` keeps a phrase
    with no time a date, so *convert* still rejects it in a datetime field.
    """

    def smart_convert(value: typing.Any) -> T:
        if isinstance(value, str):
            value = _parse_date(value)
        return convert(value)

    return smart_convert


def date_or_datetime(value: typing.Any) -> datetime.date | datetime.datetime:
    """A date, or a date and time if *value* gives a time.

    *value* is a date or datetime, an ISO string of one, or a date phrase (like
    "first monday after 2026-01-01" or "2026-01-01 at 08:00").

    Raises
    ------
    smartconfig.exceptions.ConversionError
        If *value* can't be read as a date.

    """
    if isinstance(value, str):
        value = _parse_date(value)
    if isinstance(value, datetime.datetime):
        return local_time(value)
    if isinstance(value, datetime.date):
        return value
    raise smartconfig.exceptions.ConversionError(
        f"Expected a date or a date and time, but got {value!r}."
    )


# The converters automata uses for every resolution: smartconfig's defaults,
# except that date and datetime fields also accept date phrases, so
# __datetime.parse__ is not needed for them. A datetime with an offset becomes
# local time.
CONVERTERS: dict[str, typing.Callable] = {
    **smartconfig.DEFAULT_CONVERTERS,
    "date": _smarten(smartconfig.converters.date),
    "datetime": _smarten(
        lambda value: local_time(smartconfig.converters.datetime(value))
    ),
}


def _relative_includes(data: typing.Any, directory: Path) -> typing.Any:
    """*data* with each ``__include__`` path made relative to *directory*."""
    if isinstance(data, dict):
        return {
            key: (
                str(directory / value)
                if key == "__include__" and isinstance(value, str)
                else _relative_includes(value, directory)
            )
            for key, value in data.items()
        }
    if isinstance(data, list):
        return [_relative_includes(item, directory) for item in data]
    return data


def expand_includes(
    data: typing.Any,
    directory: Path,
    file: Path,
    source_map: SourceMap | None = None,
    keypath: tuple[str, ...] = (),
) -> typing.Any:
    """*data* with each ``__include__`` replaced by the contents of the file it
    names, and nothing else resolved.

    For configuration that is resolved later, but whose includes are relative
    to where it was read: paths are relative to *directory*, and includes
    within an included file are relative to that file. *data* is at *keypath*
    in *file*; the source map of each included file is added to *source_map*,
    so that errors can be located in them. An include must be a path, since
    nothing in it can be resolved yet.

    """
    if isinstance(data, dict):
        if list(data) == ["__include__"]:
            target = data["__include__"]
            if not isinstance(target, str) or "${" in target:
                raise Error(
                    describe_config_error(
                        "__include__ must be a path, without ${ ... }.",
                        (*keypath, "__include__"),
                        file=file,
                        source_map=source_map,
                    )
                )
            include_path = (directory / target).absolute()
            try:
                yaml_content = include_path.read_text()
            except FileNotFoundError:
                raise Error(f'Included file "{include_path}" not found.') from None
            included, included_map = parse_yaml_with_source_map(
                yaml_content, source=include_path
            )
            if source_map is not None:
                source_map.add_include(keypath, included_map)
            return expand_includes(
                included, include_path.parent, file, source_map, keypath
            )
        return {
            key: expand_includes(
                value, directory, file, source_map, (*keypath, str(key))
            )
            for key, value in data.items()
        }
    if isinstance(data, list):
        return [
            expand_includes(item, directory, file, source_map, (*keypath, str(i)))
            for i, item in enumerate(data)
        ]
    return data


@typing.overload
def resolve(
    config: smartconfig.types.ConfigurationDict,
    schema: smartconfig.types.Schema,
    base_path: Path | None = None,
    source_map: SourceMap | None = None,
    **kwargs: typing.Any,
) -> dict: ...


@typing.overload
def resolve(
    config: smartconfig.types.ConfigurationList,
    schema: smartconfig.types.Schema,
    base_path: Path | None = None,
    source_map: SourceMap | None = None,
    **kwargs: typing.Any,
) -> list: ...


@typing.overload
def resolve(
    config: smartconfig.types.ConfigurationValue,
    schema: smartconfig.types.Schema,
    base_path: Path | None = None,
    source_map: SourceMap | None = None,
    **kwargs: typing.Any,
) -> typing.Any: ...


def resolve(
    config: smartconfig.types.Configuration,
    schema: smartconfig.types.Schema,
    base_path: Path | None = None,
    source_map: SourceMap | None = None,
    **kwargs: typing.Any,
) -> typing.Any:
    """Resolve a configuration using smartconfig with built-in functions.

    This function wraps smartconfig.resolve() and automatically provides built-in
    functions like 'include' for common operations.

    Fields of type ``date`` or ``datetime`` accept date phrases as well as ISO
    strings and date objects, e.g. ``"7 days before ${this.metadata.due} at
    00:00"`` or ``"first tuesday, thursday after 2026-09-24"``: every string is
    read with ``__datetime.parse__``, which also reads ISO strings. A string
    that gives only a date is not a datetime.

    Parameters
    ----------
    config : smartconfig.types.Configuration
        The configuration to resolve (typically a dict loaded from YAML).
    schema : smartconfig.types.Schema
        The schema to validate and resolve against.
    base_path : Path | None
        The base directory for resolving relative paths in __include__ directives.
        If None, the include function will not be available. Default: None.
        Includes within an included file are relative to that file.
    source_map : SourceMap | None
        The source map of the configuration. If given, the source map of each
        included file is added to it, so that errors can be located in them.
    **kwargs : Any
        Additional keyword arguments to pass to the underlying resolver
        (e.g., global_variables, etc.). Note that if 'functions' is provided,
        it will be merged with the built-in functions.

    Returns
    -------
    Any
        The resolved configuration.

    Raises
    ------
    smartconfig.exceptions.ResolutionError
        If the configuration cannot be resolved against the schema.

    """
    # Set up built-in functions
    functions = dict(smartconfig.DEFAULT_FUNCTIONS)

    if base_path is not None:

        def include(args: smartconfig.types.FunctionArgs) -> typing.Any:
            """Include another YAML file and return its contents."""
            schema = {"type": "string"}
            include_path = resolve(args.input, schema)
            include_path = typing.cast(str, include_path)

            # absolute, since includes within the included file are made
            # relative to its directory (and a relative base_path would be
            # prefixed again)
            include_path = (base_path / include_path).absolute()
            # raised as smartconfig's own error, at the include: smartconfig
            # wraps any other exception a function raises, prefixing its
            # reason with the exception's type ("Error: Included file ...")
            try:
                yaml_content = include_path.read_text()
            except FileNotFoundError:
                raise smartconfig.exceptions.ResolutionError(
                    f'Included file "{include_path}" not found.', args.keypath
                ) from None
            try:
                data, included_map = parse_yaml_with_source_map(
                    yaml_content, source=include_path
                )
            except Error as e:
                raise smartconfig.exceptions.ResolutionError(
                    str(e), args.keypath
                ) from None
            if source_map is not None:
                source_map.add_include(args.keypath, included_map)
            return _relative_includes(data, include_path.parent)

        functions["include"] = include

    # Merge with any user-provided functions
    if "functions" in kwargs:
        user_functions = kwargs.pop("functions")
        functions.update(user_functions)

    kwargs.setdefault("converters", CONVERTERS)
    return smartconfig.resolve(config, schema, functions=functions, **kwargs)
