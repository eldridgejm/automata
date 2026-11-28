"""Provides discover(), which searches the filesystem for materials."""

import dataclasses
import pathlib
from collections import deque
from typing import Any, Callable, Iterable, Mapping, Optional

from automata import constants
from automata.hooks import DiscoverHookArgs, DiscoverHooks

from ..exceptions import Error
from ..util.resolution import located
from ..util.yaml import SourceMap, parse_yaml_with_source_map
from ._discover_collection import parse_collection
from ._discover_publication import parse_publication
from ._types import (
    Collection,
    Publication,
    PublicationSchema,
    UnbuiltArtifact,
    Universe,
)
from .exceptions import DiscoveryError

# scanning =============================================================================


def _is_collection(dirpath: pathlib.Path) -> bool:
    """Whether the directory *dirpath* is a collection (has a collection.yaml)."""
    return (dirpath / constants.COLLECTION_FILE).is_file()


def _is_publication(dirpath: pathlib.Path) -> bool:
    """Whether the directory *dirpath* is a publication (has a publication.yaml)."""
    return (dirpath / constants.PUBLICATION_FILE).is_file()


def find_parent_collection(dir_path: pathlib.Path) -> Optional[pathlib.Path]:
    """Search upward from a directory for a parent collection.

    Starting from ``dir_path``, walks up the directory tree, up to and including
    the filesystem root, looking for a directory that contains a
    ``collection.yaml`` file.

    Parameters
    ----------
    dir_path : pathlib.Path
        The directory to start searching from (absolute, or relative to the
        working directory). If ``dir_path`` itself contains a
        ``collection.yaml`` file, it is returned immediately.

    Returns
    -------
    Optional[pathlib.Path]
        The absolute, resolved path to the collection directory, or ``None`` if
        no parent collection was found.

    """
    current = dir_path.resolve()
    while True:
        if _is_collection(current):
            return current
        if current == current.parent:
            return None
        current = current.parent


@dataclasses.dataclass
class _ScanResult:
    """What :func:`_scan_filesystem` found."""

    # each key is an absolute path to a collection directory (or None for
    # isolated publications), and each value a sorted list of absolute paths to
    # publication directories
    collections: dict[Optional[pathlib.Path], list[pathlib.Path]]
    # the problems found, in the order they were found
    errors: list[DiscoveryError]
    # the collections (None for the default one) that a problem was found in,
    # and that are left out
    failed: set[Optional[pathlib.Path]]


def _nesting_error(
    current_path: pathlib.Path,
    parent_collection_path: Optional[pathlib.Path],
    parent_publication_path: Optional[pathlib.Path],
) -> Optional[DiscoveryError]:
    """The error for a collection or publication at *current_path* inside the
    given collection and publication, or None if it may be there."""
    if _is_collection(current_path):
        if parent_collection_path is not None:
            return DiscoveryError(
                f"This collection is inside the collection "
                f"{parent_collection_path}, and collections can't be nested. "
                f"Move {current_path} out of {parent_collection_path}, or "
                f"delete one of the two {constants.COLLECTION_FILE} files.",
                file=current_path / constants.COLLECTION_FILE,
            )
        if parent_publication_path is not None:
            return DiscoveryError(
                f"This collection is inside the publication "
                f"{parent_publication_path}, and a collection can't be inside "
                f"a publication. Move {current_path} out of "
                f"{parent_publication_path}, or delete "
                f"{current_path / constants.COLLECTION_FILE} or "
                f"{parent_publication_path / constants.PUBLICATION_FILE}.",
                file=current_path / constants.COLLECTION_FILE,
            )
    if _is_publication(current_path) and parent_publication_path is not None:
        return DiscoveryError(
            f"This publication is inside the publication "
            f"{parent_publication_path}, and publications can't be nested. "
            f"Move {current_path} out of {parent_publication_path}, or "
            f"delete one of the two {constants.PUBLICATION_FILE} files.",
            file=current_path / constants.PUBLICATION_FILE,
        )
    return None


def _scan_filesystem(
    root_directory: pathlib.Path,
    skip: Optional[Callable[[pathlib.Path], bool]] = None,
    *,
    hooks: DiscoverHooks,
    list_directory: Callable[[pathlib.Path], Iterable[pathlib.Path]],
) -> _ScanResult:
    """Perform a BFS to find all collections and publications in the filesystem.

    Returns the results grouped by collection: ``None`` comes first, then the
    collections in order of path, and the publications of each are sorted, so
    that the result doesn't depend on the order in which *list_directory* lists
    a directory's entries (which differs between filesystems).

    A directory is walked once, however many symbolic links lead to it (so a
    link to an ancestor doesn't make the walk go around again).

    Problems don't stop the scan; they are returned in the result:

    - a collection or publication inside another, or a collection inside a
      publication: the collection it is inside is marked failed, and the
      directory isn't walked further;
    - a directory that can't be read (e.g. no permission): it isn't walked.

    Parameters
    ----------
    root_directory : pathlib.Path
        Path to the root directory that will be recursively searched.
    skip : Optional[Callable[[Path], bool]]
        A predicate that receives the path to a directory and returns True if it
        should be skipped. If None, no directories are skipped.
    hooks : DiscoverHooks
        Callbacks invoked when interesting things happen.

    Returns
    -------
    _ScanResult
        The collections and their publications, and the problems found.

    """
    # each entry is a directory, and the collection and publication it is inside
    queue: deque[
        tuple[pathlib.Path, Optional[pathlib.Path], Optional[pathlib.Path]]
    ] = deque([(root_directory, None, None)])

    # The None key collects isolated publications (those not under any collection).
    # Pre-seeding it guarantees the default collection is always present.
    result: dict[Optional[pathlib.Path], list[pathlib.Path]] = {None: []}
    errors: list[DiscoveryError] = []
    failed: set[Optional[pathlib.Path]] = set()
    visited: set[pathlib.Path] = set()

    while queue:
        current_path, parent_collection_path, parent_publication_path = queue.pop()

        try:
            resolved = current_path.resolve()
            if resolved in visited:
                continue
            visited.add(resolved)

            nesting_error = _nesting_error(
                current_path, parent_collection_path, parent_publication_path
            )
            if nesting_error is not None:
                errors.append(nesting_error)
                failed.add(parent_collection_path)
                continue

            if _is_collection(current_path):
                result[current_path] = []
                parent_collection_path = current_path

            if _is_publication(current_path):
                result[parent_collection_path].append(current_path)
                parent_publication_path = current_path

            subpaths = sorted(list_directory(current_path))
        except OSError as exc:
            errors.append(
                DiscoveryError(
                    f"This directory can't be read ({exc.strerror or exc}).",
                    file=current_path,
                )
            )
            continue

        for subpath in subpaths:
            if subpath.is_dir():
                if skip is not None and skip(subpath):
                    hooks.on_discover_skip(DiscoverHookArgs(path=subpath))
                    continue
                queue.append((subpath, parent_collection_path, parent_publication_path))

    # sort publication paths within each group
    for pub_paths in result.values():
        pub_paths.sort()

    collections: dict[Optional[pathlib.Path], list[pathlib.Path]] = {
        None: result[None],
        **{path: result[path] for path in sorted(p for p in result if p is not None)},
    }
    return _ScanResult(collections=collections, errors=errors, failed=failed)


# building collections =================================================================


@dataclasses.dataclass
class _RawPublication:
    """A publication that has been read from YAML but not yet resolved."""

    contents: dict
    workdir: pathlib.Path
    source: pathlib.Path
    # the source map of the file, for the lines of errors
    source_map: SourceMap


def _read_yaml(path: pathlib.Path) -> tuple[Any, SourceMap]:
    """Read and parse a YAML file, wrapping errors in DiscoveryError."""
    try:
        return parse_yaml_with_source_map(path.read_text(), source=path)
    except Exception as exc:
        raise DiscoveryError(str(exc), file=path)


def last_publication(collection: Collection) -> Optional[Publication]:
    """The last publication in an ordered collection, or None if the collection
    is unordered or empty."""
    if not collection.publication_schema.is_ordered or not collection.publications:
        return None
    return list(collection.publications.values())[-1]


def _read_publication_files(
    publication_paths: list[pathlib.Path],
    base_dir: pathlib.Path,
) -> dict[str, _RawPublication]:
    """Read publication.yaml files into raw publications.

    Returns a dict mapping publication keys to :class:`_RawPublication`
    objects, each carrying the raw YAML contents along with the workdir and
    source path needed for resolution.

    """
    result: dict[str, _RawPublication] = {}
    for pub_path in publication_paths:
        pub_file_path = pub_path / constants.PUBLICATION_FILE
        raw_contents, source_map = _read_yaml(pub_file_path)
        key = str(pub_path.relative_to(base_dir))
        result[key] = _RawPublication(
            contents=raw_contents,
            workdir=pub_path,
            source=pub_file_path,
            source_map=source_map,
        )
    return result


def _init_collection_from_file(
    collection_path: pathlib.Path,
    publication_paths: list[pathlib.Path],
    root_directory: pathlib.Path,
    *,
    hooks: DiscoverHooks,
    vars: dict[str, Any],
    course: Optional[Mapping[str, Any]] = None,
) -> tuple[str, Collection, dict[str, _RawPublication]]:
    """Set up a collection from a ``collection.yaml`` file.

    Reads the collection file and the ``publication.yaml`` files at
    *publication_paths*, and returns the collection key, the empty collection,
    and the raw publications.

    The collection will not have any publications attached to it. Those will be added
    later, in _make_collection(), after the publication schema is read and we are ready
    to resolve the publications.

    """
    file_path = collection_path / constants.COLLECTION_FILE
    raw_contents, source_map = _read_yaml(file_path)
    with located(file_path, source_map=source_map) as location:
        collection = parse_collection(
            raw_contents,
            vars=vars,
            course=course,
            line_of=location.line_of,
            source_map=source_map,
        )
    key = str(collection_path.relative_to(root_directory))
    # in any case: on a case-insensitive filesystem (macOS), "Default" would be
    # exported onto the default collection
    if key.casefold() == constants.DEFAULT_COLLECTION:
        raise DiscoveryError(
            f"{constants.DEFAULT_COLLECTION_RESERVED} Rename the directory.",
            file=file_path,
        )
    hooks.on_discover_collection(DiscoverHookArgs(path=file_path, key=key))

    raw_publications = _read_publication_files(publication_paths, collection_path)
    return key, collection, raw_publications


def _make_collection(
    collection_path: Optional[pathlib.Path],
    publication_paths: list[pathlib.Path],
    root_directory: pathlib.Path,
    *,
    hooks: DiscoverHooks,
    vars: Optional[dict[str, Any]] = None,
    course: Optional[Mapping[str, Any]] = None,
) -> tuple[str, Collection]:
    """Create a Collection with its Publications, read from their
    ``publication.yaml`` files.

    If ``collection_path`` is None, creates the default collection for isolated
    publications.

    """
    if vars is None:
        vars = {}

    # We build a collection in two steps because the publication schema lives in
    # collection.yaml. Step 1 reads the collection file to obtain the schema
    # (without resolving any publications) and gathers the raw publication
    # contents. Step 2 resolves each publication against the schema.
    if collection_path is None:
        # the default collection, for isolated publications, takes any artifacts
        key = constants.DEFAULT_COLLECTION
        schema = PublicationSchema(
            required_artifacts=[], allow_unspecified_artifacts=True
        )
        collection = Collection(publication_schema=schema, publications={})
        raw_publications = _read_publication_files(publication_paths, root_directory)
    else:
        key, collection, raw_publications = _init_collection_from_file(
            collection_path,
            publication_paths,
            root_directory,
            hooks=hooks,
            vars=vars,
            course=course,
        )

    # Step 2: resolve each publication against the schema and populate the collection
    # with the publications
    for pub_key, entry in raw_publications.items():
        previous = last_publication(collection)
        with located(entry.source, source_map=entry.source_map) as location:
            publication = parse_publication(
                entry.contents,
                workdir=entry.workdir,
                publication_schema=collection.publication_schema,
                vars=vars,
                course=course,
                previous=previous,
                templates=collection.templates,
                line_of=location.line_of,
                source_map=entry.source_map,
            )
        collection.publications[pub_key] = publication
        hooks.on_discover_publication(DiscoverHookArgs(path=entry.source, key=pub_key))

    return key, collection


# public API ===========================================================================


def discover(
    root_directory: pathlib.Path,
    skip: Optional[Callable[[pathlib.Path], bool]] = None,
    hooks: Optional[DiscoverHooks] = None,
    vars: Optional[dict[str, Any]] = None,
    course: Optional[Mapping[str, Any]] = None,
    errors: Optional[list[Error]] = None,
    list_directory: Callable[[pathlib.Path], Iterable[pathlib.Path]] = (
        pathlib.Path.iterdir
    ),
) -> Universe[UnbuiltArtifact]:
    """Discover the course materials in the filesystem.

    This function recursively searches down from the given root directory for
    collections and publications defined by ``collection.yaml'' and
    ``publication.yaml'' files, respectively. It then reads these files and
    creates a :class:`Universe` object containing all information about the
    discovered course materials.

    Parameters
    ----------
    root_directory : Path
        The path to the root directory that will be recursively searched.
    skip : Optional[Callable[[Path], bool]]
        A predicate that receives the path to a directory and returns True if it should
        be skipped. If None, no directories will be skipped.
    hooks : Optional[DiscoverHooks]
        Callbacks to be invoked during the discovery. If omitted, no hooks are executed.
        See below for the possible hooks and their arguments.
    vars : Optional[dict]
        A dictionary of user-defined variables to be available during interpolation
        within collection.yaml and publication.yaml files. If omitted, no user-defined
        variables will be available.
    errors : Optional[list[Error]]
        If given, an error in a collection is appended to this list, and the
        collection left out, rather than raised; the other collections are
        still discovered. A directory that can't be read is reported here too,
        and not searched. (Used to report every problem at once.)
    list_directory : Callable[[Path], Iterable[Path]]
        Lists a directory's entries (by default, :meth:`pathlib.Path.iterdir`).
        The order it lists them in, which differs between filesystems, doesn't
        matter: collections are discovered in order of path, and publications
        in order of name. Tests pass a fake.

    Returns
    -------
    Universe
        The discovered course materials, contained in a :class:`Universe`
        instance.

    Notes
    -----

    All of the discovered collections are represented as :class:`Collection` objects.
    All of the discovered publications are represented as :class:`Publication` objects.
    All of the discovered artifacts are represented as :class:`UnbuiltArtifact` objects.

    The returned Universe also contains a "default" collection for publications which
    are not part of any collection.

    Each discovered collection is represented as a :class:`Collection` object within the
    ``._children`` attribute of the Universe. The ``._children`` attribute is a mapping
    from collection keys to Collection objects. A collection's key is the string form of
    its path relative to the input directory.

    Likewise, each discovered publication is represented as a :class:`Publication`
    object within the ``._children`` attribute of the Collection to which it belongs.
    The ``._children`` attribute of a Collection is a mapping from publication keys to
    Publication objects. A publication's key is the string form of its path relative to
    the *collection* to which it belongs.

    """
    if hooks is None:
        hooks = DiscoverHooks()

    scan = _scan_filesystem(
        root_directory, skip=skip, hooks=hooks, list_directory=list_directory
    )
    if scan.errors:
        if errors is None:
            raise scan.errors[0]
        errors.extend(scan.errors)

    collections = {}
    for collection_path, publication_paths in scan.collections.items():
        if collection_path in scan.failed:
            continue
        try:
            key, collection = _make_collection(
                collection_path,
                publication_paths,
                root_directory,
                hooks=hooks,
                vars=vars,
                course=course,
            )
        except DiscoveryError as exc:
            if errors is None:
                raise
            errors.append(exc)
            continue
        collections[key] = collection

    return Universe(collections)
