"""Provides export(), which publishes materials by copying them to a new directory."""

import os
import pathlib
import shutil
from typing import Optional, cast, overload

from automata.hooks import ExportCopyHookArgs, ExportHooks, ExportNodeHookArgs

from ._types import (
    Artifact,
    BuiltArtifact,
    Collection,
    ExportedArtifact,
    Publication,
    Universe,
    node_type_name,
)
from .exceptions import ExportError


def _check_symlinks(directory: pathlib.Path, name: str) -> None:
    """Raise an ExportError if the directory artifact *name*, at *directory*,
    has a symbolic link in it that is broken, or that leads to a directory
    containing it (which copying would follow forever)."""
    for dirpath, dirnames, filenames in os.walk(directory):
        for entry in [*dirnames, *filenames]:
            link = pathlib.Path(dirpath) / entry
            if not link.is_symlink():
                continue
            try:
                target = link.resolve(strict=True)
            except (OSError, RuntimeError):
                raise ExportError(
                    f"The symbolic link {link} in the artifact {name} is broken "
                    f"(it points to {os.readlink(link)}), so the artifact can't "
                    f"be exported. Remove the link, or make it point to a file."
                ) from None
            if target.is_dir() and link.parent.resolve().is_relative_to(target):
                raise ExportError(
                    f"The symbolic link {link} in the artifact {name} points to "
                    f"{target}, a directory that contains the link, so copying "
                    f"the artifact would never end. Remove the link."
                )


def _check_destination(
    full_src: pathlib.Path, full_dst: pathlib.Path, outdir: pathlib.Path, name: str
) -> None:
    """Raise an ExportError if exporting *full_src* to *full_dst* would delete
    or write outside *outdir*, or delete the source."""
    # the destination itself isn't followed if it's a symbolic link: it is
    # replaced, not written through
    if full_dst.name == "..":
        dst = full_dst.resolve()
    else:
        dst = full_dst.parent.resolve() / full_dst.name
    if dst == outdir.resolve() or not dst.is_relative_to(outdir.resolve()):
        raise ExportError(
            f"The artifact {name} would be exported to {dst}, which is not "
            f"inside the output directory {outdir}."
        )
    src = full_src.resolve()
    if dst == src or dst.is_relative_to(src) or src.is_relative_to(dst):
        raise ExportError(
            f"The artifact {name} would be exported to {dst}, which overlaps "
            f"its source {src}, so exporting it would delete the source. Export "
            f"to a directory outside the materials."
        )


def _export_artifact(
    built_artifact: BuiltArtifact,
    outdir: pathlib.Path,
    filename: str,
    hooks: ExportHooks,
) -> ExportedArtifact:
    """Copies an artifact to another directory.

    Parameters
    ----------
    built_artifact : BuiltArtifact
        The artifact to copy.
    outdir : pathlib.Path
        The directory to copy the artifact to.
    filename : str
        The filename (or directory name) that will be given to the new file,
        including extension, if applicable.
    hooks : ExportHooks
        Hooks to be invoked during the export.

    """
    # actually copy the artifact, after checking that nothing is deleted or
    # written that shouldn't be
    full_dst = outdir / filename
    full_src = built_artifact.workdir / built_artifact.path
    _check_destination(full_src, full_dst, outdir, filename)
    if full_src.is_dir():
        _check_symlinks(full_src, filename)
    full_dst.parent.mkdir(parents=True, exist_ok=True)
    hooks.on_export_copy(ExportCopyHookArgs(src=full_src, dst=full_dst))

    # replace an earlier export (e.g. from a build that didn't clean the build
    # directory), so that a directory doesn't keep files the build no longer makes
    if full_dst.is_dir() and not full_dst.is_symlink():
        shutil.rmtree(full_dst)
    elif full_dst.exists() or full_dst.is_symlink():
        full_dst.unlink()

    if full_src.is_dir():
        shutil.copytree(full_src, full_dst)
    else:
        shutil.copy(full_src, full_dst)

    return ExportedArtifact(path=str(full_dst.relative_to(outdir)))


# overloads for export() ---------------------------------------------------------------

# These are necessary to provide type hints for the export() function. Standard
# generics won't work here.


@overload
def export(
    root: Universe[BuiltArtifact],
    outdir: pathlib.Path,
    prefix: str = ...,
    hooks: Optional[ExportHooks] = ...,
) -> Universe[ExportedArtifact]: ...


@overload
def export(
    root: Collection[BuiltArtifact],
    outdir: pathlib.Path,
    prefix: str = "",
    hooks: Optional[ExportHooks] = None,
) -> Collection[ExportedArtifact]: ...


@overload
def export(
    root: Publication[BuiltArtifact],
    outdir: pathlib.Path,
    prefix: str = "",
    hooks: Optional[ExportHooks] = None,
) -> Publication[ExportedArtifact]: ...


@overload
def export(
    root: BuiltArtifact,
    outdir: pathlib.Path,
    prefix: str = "",
    hooks: Optional[ExportHooks] = None,
) -> ExportedArtifact: ...


# export() =============================================================================


def export(
    root: Universe[BuiltArtifact]
    | Collection[BuiltArtifact]
    | Publication[BuiltArtifact]
    | BuiltArtifact,
    outdir: pathlib.Path,
    prefix: str = "",
    hooks: Optional[ExportHooks] = None,
) -> (
    Universe[ExportedArtifact]
    | Collection[ExportedArtifact]
    | Publication[ExportedArtifact]
    | ExportedArtifact
):
    """Export a universe/collection/publication/artifact by copying it.

    An artifact is typically a file, but it can also be a directory. This is
    determined by whether the ``path'' attribute of the artifact is a file or a
    directory. If the artifact is a directory, it is copied recursively.

    The artifacts within must all be :class:`BuiltArtifact` instances. If an
    unbuilt artifact is encountered, a ``ValueError`` is raised.

    Parameters
    ----------
    root : Union[Universe, Collection, Publication, BuiltArtifact]
        The thing to export. The leaf nodes must all be :class:`BuiltArtifact`
        instances.
    outdir : pathlib.Path
        Path to the output directory where artifacts will be copied.
    prefix : str
        String to prepend between output directory path and the keys of the
        children. If the thing being exported is a :class:`BuiltArtifact`,
        this is simply the filename (by default, the artifact's own file name).
    hooks : Optional[ExportHooks]
        Hooks to be invoked during export. If not provided, a default instance
        with no registered implementations will be used.

    Returns
    -------
    type(root)
        A copy of the root, but with all leaf artifact nodes replace by
        :class:`ExportedArtifact` instances. Artifacts which have not yet
        been released are still converted to ExportedArtifact, but their ``path``
        is set to ``None``.

    Raises
    ------
    ExportError
        Before the artifact's destination is deleted or copied to, if an
        artifact would be exported
        outside *outdir* (or onto *outdir* itself), onto or into its own source
        (or its source is inside the destination), or if a directory artifact
        has a broken symbolic link in it, or one leading to a directory that
        contains it.

    Notes
    -----
    The prefix is build up recursively, so that calling this function on a
    universe will export each artifact to
    ``<prefix><collection_key>/<publication_key>/<artifact_key>``

    """
    if hooks is None:
        hooks = ExportHooks()

    if isinstance(root, BuiltArtifact):
        filename = prefix or pathlib.Path(root.path).name
        return _export_artifact(root, outdir, filename, hooks)

    if isinstance(root, Artifact):
        raise ValueError("Cannot export an unbuilt artifact.")

    new_children = {}
    for child_key, child in root._children.items():
        hook_args = ExportNodeHookArgs(key=child_key, node_type=node_type_name(child))
        hooks.on_export_node(hook_args)
        new_prefix = str(pathlib.Path(prefix) / child_key)

        assert isinstance(child, (Universe, Collection, Publication, Artifact))
        new_children[child_key] = export(child, outdir, new_prefix, hooks)

    result = root._replace_children(new_children)
    return cast(
        Universe[ExportedArtifact]
        | Collection[ExportedArtifact]
        | Publication[ExportedArtifact]
        | ExportedArtifact,
        result,
    )
