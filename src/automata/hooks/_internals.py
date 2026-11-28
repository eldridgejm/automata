"""Internal implementation of the hooks system."""

import dataclasses
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_origin, get_type_hints

from ..exceptions import Error


def _default_serializer(value: object) -> str:
    """Default serializer for shell script hooks.

    Converts dataclasses to JSON strings; raises TypeError for other values.
    """
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return json.dumps(dataclasses.asdict(value), default=str)
    raise TypeError(f"Cannot serialize {type(value).__name__}; expected a dataclass")


def run_shell_hook(
    command: str,
    payload: str,
    *,
    description: str,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> None:
    """Run a hook's shell command, piping *payload* to it on stdin.

    The command's output goes to the terminal as it runs.

    Raises
    ------
    automata.exceptions.Error
        If the command exits with a nonzero status. The message starts with
        *description*.

    """
    result = subprocess.run(
        command, input=payload, shell=True, text=True, cwd=cwd, env=env
    )
    if result.returncode != 0:
        raise Error(
            f"{description} failed with exit status {result.returncode}: {command}"
        )


class _Hook[F: Callable[..., Any]]:
    """A hook point: its implementations, of type *F*, sorted by priority."""

    def __init__(self) -> None:
        self.implementations: list[tuple[int, F]] = []
        # the hook's name (e.g. "on_render_extra_pages"), for error messages;
        # HooksBase sets it
        self.name: str | None = None

    def register(self, *, priority: int = 0) -> Callable[[F], F]:
        """Register a hook implementation with the given priority."""

        def decorator(fn: F) -> F:
            self.implementations.append((priority, fn))
            self.implementations.sort(key=lambda entry: entry[0])
            return fn

        return decorator


class ObserverHook[T](_Hook[Callable[[T], None]]):
    """A hook that notifies multiple observers when an event occurs.

    Observer hooks take a single argument (typically a dataclass) and do not
    return values. All registered implementations are called in order when
    the hook is invoked.
    """

    def __init__(
        self,
        *,
        allow_shell: bool = True,
        serializer: Callable[[T], str] | None = None,
    ) -> None:
        super().__init__()
        self.allow_shell = allow_shell
        self.serializer = _default_serializer if serializer is None else serializer

    def register_shell_script(self, command: str, *, priority: int = 0) -> None:
        """Register a shell script as a hook implementation."""
        if not self.allow_shell:
            raise TypeError("Shell scripts are not enabled for this hook")

        def _shell_impl(value: T) -> None:
            run_shell_hook(
                command, self.serializer(value), description="Shell script hook"
            )

        self.register(priority=priority)(_shell_impl)

    def __call__(self, args: T) -> None:
        for _, fn in self.implementations:
            fn(args)


class PipelineHook[T](_Hook[Callable[[T], T]]):
    """A hook that transforms a value through a chain of implementations.

    Each registered implementation receives the output of the previous one,
    and must return a value of the same type as the one it was given. The
    final transformed value is returned.
    """

    def __call__(self, args: T) -> T:
        for _, fn in self.implementations:
            result = fn(args)
            if not isinstance(result, type(args)):
                hook = f"{self.name} hook" if self.name else "pipeline hook"
                function = getattr(fn, "__qualname__", repr(fn))
                raise Error(
                    f"The {hook} {function} returned "
                    f"{type(result).__name__}, but must return a "
                    f"{type(args).__name__}, such as the args it was given. (Does "
                    f"it end with return args?)"
                )
            args = result
        return args


class HooksBase:
    """Base class for hook containers.

    Subclasses declare hooks as annotated class attributes. Each instance gets
    its own fresh hook instances with separate implementation lists, made with
    the default options: a value assigned to the attribute is ignored.
    """

    def __init__(self) -> None:
        hints = get_type_hints(type(self))
        for name, hint in hints.items():
            origin = get_origin(hint)
            if origin in (ObserverHook, PipelineHook):
                hook = origin()
                hook.name = name
                setattr(self, name, hook)
