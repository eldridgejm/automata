"""Utilities for configuration resolution."""

import contextlib
import contextvars
import datetime
import difflib
import json
import os
import types
import typing
from importlib.resources.abc import Traversable
from pathlib import Path

import smartconfig
import smartconfig.converters
import smartconfig.exceptions
import smartconfig.stdlib.datetime

from ..exceptions import Error
from .weeks import WEEK_ORDERS
from .yaml import Located, SourceMap, parse_yaml_with_source_map


class TemplateError(smartconfig.exceptions.ResolutionError):
    """An error evaluating a template.

    Its keypath is already the template's own full keypath (where it was
    written, followed by the path inside it), so callers must not prefix it: a
    distinct type lets callers that prefix the keypaths of other
    ResolutionErrors leave these alone.

    """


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


class ConfigError(Error):
    """A configured value is wrong.

    It is raised where the value is read, with its keypath relative to what
    that code reads (e.g. an extension's configuration), and located by the
    :func:`located` around it, which knows where that is written: it adds the
    keypath's prefix, and the file and line. Its string is then
    ``FILE:LINE: KEYPATH: REASON`` (see :func:`describe_config_error`).

    Parameters
    ----------
    reason : str
        What is wrong, without where.
    keypath : Sequence[Any]
        The value's keypath, relative to what the raising code reads.
    from_root : bool
        Whether *keypath* is already from the top of the file, so that
        :func:`located` adds no prefix (a template's error is: the template
        knows where it was written).
    file, line : optional
        Where the value is, for an error raised already located (an outer
        :func:`located` then leaves it alone).

    Attributes
    ----------
    reason, keypath, file, line
        As above; once located, *keypath* is from the top of *file*.

    """

    def __init__(
        self,
        reason: str,
        keypath: typing.Sequence[typing.Any] = (),
        *,
        from_root: bool = False,
        file: str | Path | Traversable | None = None,
        line: int | None = None,
    ):
        super().__init__(reason)
        self.reason = reason
        self.keypath = tuple(keypath)
        self.from_root = from_root
        self.file = file
        self.line = line
        self.located = file is not None

    def __str__(self) -> str:
        return describe_config_error(
            self.reason, self.keypath, file=self.file, line=self.line
        )


class Location:
    """Where configuration read by some code is written: what :func:`located`
    returns.

    Used as a context manager, it locates each :class:`ConfigError` raised in
    its block that isn't located yet, and re-raises it (the same exception, so
    of the same type). Its methods are for code whose reason itself depends on
    where the value is (as :func:`explain`'s does).
    """

    def __init__(
        self,
        file: str | Path | Traversable | None,
        prefix: typing.Sequence[typing.Any],
        source_map: SourceMap | None,
    ):
        self.file = file
        self.prefix = tuple(prefix)
        self.source_map = source_map

    def keypath(
        self, keypath: typing.Sequence[typing.Any], from_root: bool = False
    ) -> tuple:
        """The full keypath of *keypath* (relative, unless *from_root*)."""
        return tuple(keypath) if from_root else (*self.prefix, *keypath)

    def line_of(self, keypath: typing.Sequence[typing.Any]) -> int | None:
        """The line of the full *keypath*, if there is a source map."""
        if self.source_map is None:
            return None
        return self.source_map.locate(keypath)[1]

    def __enter__(self) -> "Location":
        return self

    def __exit__(self, type_: typing.Any, error: typing.Any, traceback: typing.Any):
        if isinstance(error, ConfigError) and not error.located:
            error.keypath = self.keypath(error.keypath, error.from_root)
            file, line = self.file, None
            if self.source_map is not None:
                located_file, line = self.source_map.locate(error.keypath)
                file = located_file or file
            error.file, error.line, error.located = file, line, True
        # the error, if any, is re-raised
        return False


def located(
    file: str | Path | Traversable | None = None,
    prefix: typing.Sequence[typing.Any] = (),
    source_map: SourceMap | None = None,
) -> Location:
    """Locate the configuration errors raised in a ``with`` block.

    The code in the block reads configuration written at *prefix* in *file*,
    and raises :class:`ConfigError` with keypaths relative to it. Each is
    re-raised with its full keypath, and the file and line of that keypath
    from *source_map* (following includes), or *file* if it has none::

        with located(path, ("website", "theme", "config"), source_map):
            ...  # raise ConfigError("Expected a color.", ("color",))

    An error already located (by a ``located`` inside, or raised with its
    file) is left alone.

    Parameters
    ----------
    file : str | Path | Traversable | None
        The file the configuration is in (also the one named when
        *source_map* doesn't know the keypath's file), if any.
    prefix : Sequence[Any]
        The keypath, in *file*, of what the block reads.
    source_map : SourceMap | None
        The source map of *file*, for the line.

    Returns
    -------
    Location
        The context manager.

    """
    return Location(file, prefix, source_map)


# smartconfig's reasons for template errors speak of the {"__template__": ...}
# form, and its undefined names don't know what automata defers; files are
# written in YAML, with !template, so automata says it in those terms
def explain(
    error: smartconfig.exceptions.ResolutionError
    | smartconfig.exceptions.InvalidSchemaError,
    keypath: typing.Sequence[typing.Any],
    located: Located | None = None,
    *,
    deferred_names: typing.Collection[str] = (),
    line_of: typing.Callable[[typing.Sequence[typing.Any]], int | None] | None = None,
    in_page: bool = False,
) -> str:
    """The reason for *error*, explained for whoever wrote the configuration.

    - A template field written without ``!template``: what the field is, and
      how to write it.
    - A ``!template`` where none belongs: that it should be removed, naming
      the template it is in, if any.
    - An undefined name: a close name is probably a typo, and smartconfig
      suggests it. A name in *deferred_names* is available only in a
      template, and this value is read now. A name in a value copied with
      ``!use`` is in the template it copies. Otherwise, smartconfig's reason,
      with the names available.

    No undefined name is told to add ``!template``: a value read when the file
    is read is in a field that is not a template (a template field's value
    isn't evaluated then), and a ``!template`` there is an error, or (on a
    field of any type) a template that nothing evaluates.

    Any other error's reason is unchanged.

    Parameters
    ----------
    error : ResolutionError | InvalidSchemaError
        The error.
    keypath : Sequence[Any]
        Its keypath, as shown to the user (which may differ from
        ``error.keypath`` by a prefix).
    located : Located | None
        The value at *keypath* as written, to make examples concrete.
    deferred_names : Collection[str]
        The names only a template can use here (e.g., ``publication``, in an
        element's configuration), which a value read now can't.
    line_of : Callable[[Sequence[Any]], int | None] | None
        The line of a keypath (as shown), to say where an enclosing template
        is.
    in_page : bool
        Whether the configuration was passed from a page, where a template is
        written ``{"__template__": ...}`` rather than with ``!template``.

    Returns
    -------
    str
        The reason to show.

    """
    if isinstance(error, smartconfig.exceptions.TemplateRequiredError):
        return _template_required(error, keypath, located, in_page)
    if isinstance(error, smartconfig.exceptions.UnexpectedTemplateError):
        return _unexpected_template(error, keypath, line_of, in_page)
    if not isinstance(error, smartconfig.exceptions.UndefinedNameError):
        return error.reason
    if error.name in deferred_names:
        return only_in_a_template(error.name, in_page)
    # a value copied with !use is written in the template it copies, so that is
    # where to look; unless the name has a close match, when smartconfig's
    # reason says "Did you mean" (by the same rule: difflib's closest match)
    if (
        located is not None
        and located.use is not None
        and not difflib.get_close_matches(error.name, error.available, n=1)
    ):
        return (
            f"'{error.name}' is undefined. (It is in {located.use}, which is "
            "copied here with !use.)"
        )
    # smartconfig's reason, with "Did you mean" or the names available
    return error.reason


def only_in_a_template(name: str, in_page: bool = False) -> str:
    """The reason for using *name*, which only a template can use, in a value
    that is not a template.

    Parameters
    ----------
    name : str
        The name.
    in_page : bool
        Whether the value was passed from a page (read when the element is
        called) rather than written in a file (read when the file is read).

    Returns
    -------
    str
        The reason to show.

    """
    # the value is in a field that isn't a template (one that is isn't
    # evaluated when it is read), so !template is not suggested: the field
    # can't take one
    when = "the element is called" if in_page else "this file is read"
    return (
        f"'{name}' is only available in a template, which is filled in later. "
        f"This value is read when {when}."
    )


def _template_required(
    error: smartconfig.exceptions.TemplateRequiredError,
    keypath: typing.Sequence[typing.Any],
    located: Located | None,
    in_page: bool,
) -> str:
    """The reason for a template field written without ``!template``."""
    if error.parameters:
        what = (
            "This value is a template: it is filled in later, and can use "
            f"{', '.join(error.parameters)}."
        )
    else:
        # (only a collection's templates have no parameters)
        what = (
            "This value is a template: it is copied wherever a publication says !use."
        )
    if (
        not in_page
        and located is not None
        and located.found
        and isinstance(located.value, (dict, list))
    ):
        # a block mapping or list can't be quoted on one line; the tag goes
        # where the value starts
        if located.in_list or not keypath:
            return f"{what} Add !template after the dash:\n    - !template"
        return f"{what} Add !template after the key:\n    {keypath[-1]}: !template"
    # the example is on the same line in a page (where it is Python), and on a
    # line of its own in a file (where it is YAML)
    example = _example(keypath, located, in_page)
    if in_page:
        return f"{what} Write it as {example}."
    return f"{what} Write it as\n    {example}"


def _unexpected_template(
    error: smartconfig.exceptions.UnexpectedTemplateError,
    keypath: typing.Sequence[typing.Any],
    line_of: typing.Callable[[typing.Sequence[typing.Any]], int | None] | None,
    in_page: bool,
) -> str:
    """The reason for a ``!template`` where none belongs."""
    tag = '{"__template__": ...}' if in_page else "!template"
    if error.enclosing is None:
        if in_page:
            return (
                "This value is not a template: it is read when the element is "
                f"called. Remove the {tag} around it."
            )
        return (
            "This value is not a template: it is read when this file is read. "
            "Remove !template."
        )
    # the enclosing template's keypath as shown: *keypath* and the error's
    # keypath end alike (one may have a prefix the other hasn't)
    inside = len(error.keypath) - len(error.enclosing)
    enclosing = tuple(keypath[: len(keypath) - inside])
    line = line_of(enclosing) if line_of is not None else None
    where = f'"{format_keypath(enclosing)}"'
    if line is not None:
        where += f" (line {line})"
    return (
        f"This {tag} is inside the template at {where}, which is already filled "
        f"in later as a whole. Remove this {tag}."
    )


def _example(
    keypath: typing.Sequence[typing.Any], located: Located | None, in_page: bool
) -> str:
    """The value at *keypath* (written as *located*) written as a template."""
    if located is None or not located.found or isinstance(located.value, (dict, list)):
        # nothing to quote: a placeholder
        return '{"__template__": ...}' if in_page else '!template "${ ... }"'
    # a JSON string is a valid YAML double-quoted string (and a Python one)
    quoted = json.dumps(located.value, ensure_ascii=False, default=str)
    if in_page:
        return '{"__template__": ' + quoted + "}"
    prefix = "- " if located.in_list or not keypath else f"{keypath[-1]}: "
    return f"{prefix}!template {quoted}"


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


def instant(value: datetime.datetime) -> datetime.datetime:
    """*value* as an aware time in UTC, to compare with another.

    A naive *value* is a local time, in the time zone set by :func:`times_in`
    (or the machine's). Its ``fold`` says which of a repeated hour's times it
    is (when daylight saving time ends), as :func:`local_time` sets it; naive
    times compare without it, so compare their instants instead.
    """
    if value.tzinfo is None:
        zone = _TIMEZONE.get()
        value = value.astimezone() if zone is None else value.replace(tzinfo=zone)
    return value.astimezone(datetime.UTC)


def _existing(value: datetime.datetime) -> datetime.datetime:
    """*value*, checking that, if naive, it is a local time that exists.

    Raises
    ------
    smartconfig.exceptions.ConversionError
        If the clocks skip *value* when daylight saving time starts.

    """
    if value.tzinfo is None and local_time(instant(value)).replace(
        fold=0
    ) != value.replace(fold=0):
        zone = _TIMEZONE.get()
        where = "the machine's time zone" if zone is None else str(zone)
        raise smartconfig.exceptions.ConversionError(
            f"{value} doesn't exist in {where}: the clocks skip it when daylight "
            f"saving time starts."
        )
    return value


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


def _smarten[T](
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
        return local_time(_existing(value))
    if isinstance(value, datetime.date):
        return value
    raise smartconfig.exceptions.ConversionError(
        f"Expected a date or a date and time, but got {value!r}."
    )


# The converters automata uses for every resolution: smartconfig's defaults,
# except that date and datetime fields also accept date phrases, so
# __datetime.parse__ is not needed for them. A datetime with an offset becomes
# local time (and so, in a date field, the local date), and one without must
# exist in local time.
def _date(value: typing.Any) -> datetime.date:
    if isinstance(value, datetime.datetime) and value.tzinfo is not None:
        return local_time(value).date()
    return smartconfig.converters.date(value)


def one_of(*choices: str) -> typing.Callable[[typing.Any], str]:
    """A converter that accepts only the strings *choices* (two or more): the
    type of a schema field with a few possible values, registered in
    :data:`CONVERTERS` under a name of its own (e.g. ``"week_order"``)."""
    quoted = [f'"{choice}"' for choice in choices]
    expected = f"{', '.join(quoted[:-1])} or {quoted[-1]}"

    def convert(value: typing.Any) -> str:
        if isinstance(value, str) and value in choices:
            return value
        got = f'"{value}"' if isinstance(value, str) else repr(value)
        raise smartconfig.exceptions.ConversionError(
            f"Expected {expected}, but got {got}."
        )

    return convert


CONVERTERS: dict[str, typing.Callable] = {
    **smartconfig.DEFAULT_CONVERTERS,
    # the schedule element's week_order
    "week_order": one_of(*WEEK_ORDERS),
    "date": _smarten(_date),
    "datetime": _smarten(
        lambda value: local_time(_existing(smartconfig.converters.datetime(value)))
    ),
}


# An include in an included file, as relative_includes rewrites it: the path as
# written (interpolated when the include is resolved, and only then joined to
# the directory of the including file, so that an absolute path stays as it
# is), and the files that include it, outermost first, as written (raw), so
# that a cycle of includes can be found. The include function reads this form,
# as does automata.config, which reads some includes itself.
_PATH = "path"
_INCLUDED_FROM = "included_from"


def _relative_include(path: typing.Any, chain: typing.Sequence[Path]) -> dict:
    """An include of *path* written in the last file of *chain* (see above)."""
    return {
        _PATH: path,
        _INCLUDED_FROM: {"__raw__": [str(file) for file in chain]},
    }


def include_target(
    value: typing.Any, directory: Path, chain: typing.Sequence[Path]
) -> tuple[typing.Any, Path, tuple[Path, ...]]:
    """What an include's (resolved) *value* names: its path, the directory the
    path is relative to, and the files that include it, outermost first.

    *value* is as written (in the file at the end of *chain*, in *directory*),
    or as :func:`relative_includes` rewrites it.
    """
    if isinstance(value, dict) and set(value) == {_PATH, _INCLUDED_FROM}:
        files = value[_INCLUDED_FROM]
        if isinstance(files, dict):
            # not resolved yet (automata.config reads includes before resolving)
            files = files["__raw__"]
        chain = tuple(Path(file) for file in files)
        return value[_PATH], chain[-1].parent, chain
    return value, directory, tuple(chain)


def include_cycle(include_path: Path, chain: typing.Sequence[Path]) -> str | None:
    """The reason including *include_path* from the files of *chain* is an
    error, if it is: it is one of them, so that including it never ends."""
    # normalized, since "../here/a.yaml" names a.yaml as well
    normalized = [os.path.normpath(file) for file in chain]
    if os.path.normpath(include_path) not in normalized:
        return None
    start = normalized.index(os.path.normpath(include_path))
    cycle = [*chain[start:], include_path]
    return (
        "The includes never end: "
        + " includes ".join(f'"{file}"' for file in cycle)
        + "."
    )


def read_included_file(include_path: Path) -> str:
    """The text of the file *include_path*, as UTF-8.

    Raises
    ------
    ValueError
        If it can't be read, with the reason, naming the file.

    """
    try:
        return include_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ValueError(f'Included file "{include_path}" not found.') from None
    except IsADirectoryError:
        raise ValueError(
            f'Included file "{include_path}" is a directory, not a file.'
        ) from None
    except UnicodeDecodeError as e:
        raise ValueError(
            f'Included file "{include_path}" is not UTF-8 text (byte {e.start}).'
        ) from None
    except OSError as e:
        raise ValueError(
            f'Included file "{include_path}" can\'t be read: {e.strerror}.'
        ) from None


# public, since automata.config also reads includes itself (website.elements
# may be in an included file, and is looked at before it is resolved)
def relative_includes(data: typing.Any, chain: typing.Sequence[Path]) -> typing.Any:
    """*data*, read from the last file of *chain* (absolute paths of the files
    that include it, outermost first, and it), with each ``__include__``
    rewritten to be relative to that file's directory (see
    :func:`include_target`). Values written with ``__raw__`` are left as they
    are."""
    if isinstance(data, dict):
        if list(data) == ["__raw__"]:
            return data
        return {
            key: (
                _relative_include(value, chain)
                if key == "__include__"
                else relative_includes(value, chain)
            )
            for key, value in data.items()
        }
    if isinstance(data, list):
        return [relative_includes(item, chain) for item in data]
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
    functions = dict(smartconfig.DEFAULT_FUNCTIONS)

    if base_path is not None:
        # the file the configuration is read from, if known, starts each
        # chain of includes
        root_chain = (
            (source_map.file.absolute(),)
            if source_map is not None and source_map.file is not None
            else ()
        )

        def include(args: smartconfig.types.FunctionArgs) -> typing.Any:
            """Include another YAML file and return its contents."""
            # errors are raised as smartconfig's own, at the include: smartconfig
            # wraps any other exception a function raises, prefixing its reason
            # with the exception's type ("Error: Included file ...")
            value, directory, chain = include_target(args.input, base_path, root_chain)
            try:
                target = typing.cast(str, resolve(value, {"type": "string"}))
            except smartconfig.exceptions.ResolutionError as e:
                raise smartconfig.exceptions.ResolutionError(
                    e.reason, args.keypath
                ) from None
            # absolute, since includes within the included file are made
            # relative to its directory (and a relative base_path would be
            # prefixed again)
            include_path = (directory / target).absolute()
            reason = include_cycle(include_path, chain)
            if reason is not None:
                raise smartconfig.exceptions.ResolutionError(reason, args.keypath)
            try:
                yaml_content = read_included_file(include_path)
                data, included_map = parse_yaml_with_source_map(
                    yaml_content, source=include_path
                )
            except (ValueError, Error) as e:
                raise smartconfig.exceptions.ResolutionError(
                    str(e), args.keypath
                ) from None
            if source_map is not None:
                source_map.add_include(args.keypath, included_map)
            return relative_includes(data, (*chain, include_path))

        functions["include"] = include

    # merged with any functions given
    functions.update(kwargs.pop("functions", {}))

    kwargs.setdefault("converters", CONVERTERS)
    return smartconfig.resolve(config, schema, functions=functions, **kwargs)
