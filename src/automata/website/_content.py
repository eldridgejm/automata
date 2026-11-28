"""Loading pages and static content from a content directory."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ..exceptions import Error

# hidden entries (names starting with ".") that are published anyway: GitHub
# Pages's .nojekyll, and the .well-known directory of standard URLs
ALWAYS_PUBLISHED_HIDDEN = (".nojekyll", ".well-known")


@dataclass
class Page:
    """A page to render, and the file it was read from.

    Parameters
    ----------
    content : str
        The page's text, including any frontmatter.
    source : Path | None
        The file the page was read from, named in error messages and used to
        resolve ``__include__`` in the frontmatter. None for pages that are not
        read from a file (e.g., pages added by extensions).
    markdown : bool | None
        Whether the page is rendered as Markdown. If None, it is unless it was
        read from an ``.html`` file.

    """

    content: str
    source: Path | None = None
    markdown: bool | None = None

    @property
    def is_markdown(self) -> bool:
        """Whether the page is rendered as Markdown."""
        if self.markdown is not None:
            return self.markdown
        return self.source is None or self.source.suffix.lower() != ".html"


def _is_editor_file(name: str) -> bool:
    """Whether *name* is an editor's lock or backup file (Emacs's ``.#name``
    lock, ``name~`` backups), which is never published."""
    return name.startswith(".#") or name.endswith("~")


def _is_published(relative: PurePosixPath, include_hidden: Iterable[str] = ()) -> bool:
    """Whether the entry at *relative* (to the content directory) is published,
    as far as its own name goes.

    Hidden entries (names starting with ``.``) aren't, except
    :data:`ALWAYS_PUBLISHED_HIDDEN` and those matching a pattern in
    *include_hidden*. Editor lock and backup files never are.

    """
    name = relative.name
    if _is_editor_file(name):
        return False
    if not name.startswith(".") or name in ALWAYS_PUBLISHED_HIDDEN:
        return True
    return any(relative.full_match(pattern.strip("/")) for pattern in include_hidden)


def load_content_directory(
    content_directory: Path,
    materials_directory: Path,
    no_render_suffix: str | None = ".no_render",
    include_hidden: Iterable[str] = (),
    reserved: Mapping[str, str] | None = None,
) -> tuple[dict[str, Page], dict[str, str | bytes]]:
    """Load pages and static content from a content directory.

    Walks the content directory (skipping the materials subdirectory) and
    separates files into pages (``.md`` and ``.html``) and static content
    (everything else).

    Symlinks are followed (a symlink to a directory that contains it is not
    followed again), and symlinks to nothing are skipped. Hidden files and
    directories (names starting with ``.``) are skipped, except ``.nojekyll``,
    ``.well-known`` and those matching *include_hidden*, as are editor lock
    and backup files (``.#name``, ``name~``).

    Parameters
    ----------
    content_directory : Path
        The directory containing pages and static files.
    materials_directory : Path
        The materials subdirectory to skip.
    no_render_suffix : str | None
        Files with this suffix are treated as static content with the suffix
        stripped from the output path.
    include_hidden : Iterable[str]
        Paths or glob patterns (relative to the content directory, e.g.
        ``.htaccess`` or ``**/.htaccess``) of hidden files and directories to
        publish. Everything in a matched directory is published, except its
        own hidden entries, unless they match too.
    reserved : Mapping[str, str] | None
        Paths in the built site that something else writes (exported
        materials), each with a description of what writes it, for error
        messages. A content file that would become one of them, or a path
        inside one, is an error.

    Returns
    -------
    tuple[dict[str, Page], dict[str, str | bytes]]
        A tuple of (pages, static_content).

    Raises
    ------
    Error
        If two files would become the same path in the built site (names that
        differ only in case count as the same), a file would become a path
        where another needs a directory, or a file would become a reserved
        path.

    """
    include_hidden = list(include_hidden)
    pages: dict[str, Page] = {}
    static_content: dict[str, str | bytes] = {}
    # the file each output path comes from, and a file in each directory of the
    # output, to find two files that would have the same path in the built site
    sources = _Sources()
    for key, owner in (reserved or {}).items():
        sources.claim(key, owner)

    # the real directories each directory of the walk is in (and is), so that
    # a symlink to one of them isn't followed again
    ancestors = {content_directory: {content_directory.resolve()}}

    for dirpath, dirnames, filenames in content_directory.walk(
        top_down=True, follow_symlinks=True
    ):
        # skip the materials directory
        if dirpath == materials_directory:
            dirnames.clear()
            continue

        relative_dir = PurePosixPath(dirpath.relative_to(content_directory))
        kept = []
        for dirname in sorted(dirnames):
            child = dirpath / dirname
            real = child.resolve()
            if real in ancestors[dirpath]:
                continue
            if not _is_published(relative_dir / dirname, include_hidden):
                continue
            ancestors[child] = ancestors[dirpath] | {real}
            kept.append(dirname)
        dirnames[:] = kept

        for filename in sorted(filenames):
            file_path = dirpath / filename
            relative = file_path.relative_to(content_directory)

            if not _is_published(PurePosixPath(relative), include_hidden):
                continue
            # a symlink to nothing (as Emacs's lock file is)
            if not file_path.exists():
                continue

            # handle no_render_suffix: treat as static, strip suffix (unless that
            # would leave no name, as for a file named ".no_render")
            if (
                no_render_suffix
                and filename.lower().endswith(no_render_suffix.lower())
                and len(filename) > len(no_render_suffix)
            ):
                output_key = str(relative)[: -len(no_render_suffix)]
                sources.claim(output_key, str(file_path))
                static_content[output_key] = file_path.read_bytes()
            elif file_path.suffix.lower() in (".md", ".html"):
                # pages keys are output paths; .md files become .html
                output_key = str(relative.with_suffix(".html"))
                sources.claim(output_key, str(file_path))
                pages[output_key] = Page(
                    file_path.read_text(encoding="utf-8-sig"), file_path
                )
            else:
                sources.claim(str(relative), str(file_path))
                static_content[str(relative)] = file_path.read_bytes()

    return pages, static_content


class _Sources:
    """What becomes each path of the built site.

    Paths are compared case-insensitively: on a case-insensitive filesystem
    (macOS's default) ``Notes.html`` and ``notes.html`` are the same file.

    """

    def __init__(self) -> None:
        # the output path and what becomes it (a file, or a description of
        # something else, such as an exported artifact), by folded output path
        self.files: dict[str, tuple[str, str]] = {}
        # for each directory of the output, something that becomes a path
        # inside it
        self.directories: dict[str, str] = {}

    def claim(self, output_key: str, owner: str) -> None:
        """Record that *owner* (a file, or a description) becomes
        *output_key*, unless that conflicts.

        Two files can't become the same path, and a file can't become a path
        where another file's output needs a directory.
        """

        def conflict(file: str, inside: str, key: str) -> Error:
            return Error(
                f"{file} would become {key} in the built site, but {inside} would "
                f"be inside a directory with that name. Rename or remove one of "
                f"them."
            )

        folded = output_key.casefold()
        if folded in self.files:
            other_key, other = self.files[folded]
            case = ""
            if other_key != output_key:
                case = (
                    f" ({other_key} and {output_key} differ only in case, so they "
                    f"are the same file on a case-insensitive filesystem.)"
                )
            raise Error(
                f"{other} and {owner} would both become {output_key} in the built "
                f"site.{case} Rename or remove one of them."
            )
        if folded in self.directories:
            raise conflict(owner, self.directories[folded], output_key)

        parents = [str(parent) for parent in PurePosixPath(output_key).parents][:-1]
        for parent in parents:
            if parent.casefold() in self.files:
                raise conflict(self.files[parent.casefold()][1], owner, parent)

        self.files[folded] = (output_key, owner)
        for parent in parents:
            self.directories.setdefault(parent.casefold(), owner)
