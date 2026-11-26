"""Listing element for displaying collections in a table."""

from dataclasses import dataclass
from typing import Any, cast

import smartconfig

from automata.extensions import Extension
from automata.materials import Publication
from automata.util.resolution import TemplateError
from automata.website import (
    TemplateElement,
    evaluate,
    template_field,
    value_or_template,
)

from ._common import get_collection

REQUIREMENTS_CONFIG_SCHEMA = {
    "type": "dict",
    "optional_keys": {
        "artifacts": {
            "type": "list",
            "element_schema": {"type": "string"},
            "default": [],
        },
        "metadata": {
            "type": "list",
            "element_schema": {"type": "string"},
            "default": [],
        },
        "non_null_metadata": {
            "type": "list",
            "element_schema": {"type": "string"},
            "default": [],
        },
        # plain (read with the config) or a template evaluated per publication
        "cell_content_if_missing": value_or_template(
            {"type": "string"}, ("publication",), nullable=True, default=None
        ),
    },
}

COLUMN_CONFIG_SCHEMA = {
    "type": "dict",
    "required_keys": {
        "heading": {"type": "string"},
        # always differs per publication, so it must be a template
        "cell_content": template_field({"type": "string"}, ("publication",)),
    },
    "optional_keys": {
        "requires": {
            **REQUIREMENTS_CONFIG_SCHEMA,
            "nullable": True,
            "default": None,
        },
    },
}


class Listing(TemplateElement):
    """Element that displays publications from a collection in a table."""

    template = "elements/listing.html"
    schema = {
        "type": "dict",
        "required_keys": {
            "collection": {"type": "string"},
            "columns": {"type": "list", "element_schema": COLUMN_CONFIG_SCHEMA},
        },
        "optional_keys": {
            "numbered": {"type": "boolean", "default": False},
        },
    }

    def template_vars(
        self,
        config: smartconfig.types.Configuration,
    ) -> dict[str, Any]:
        """Build the table: its headings, and one row per publication.

        Each cell's content is chosen and evaluated here, so the template only
        lays out the table.

        Raises
        ------
        TemplateError
            If a cell's template cannot be evaluated; its reason names the
            collection, column and publication, and its keypath is where the
            template was written.
        """
        tvars = super().template_vars(config)

        config_dict = cast(dict[str, Any], config)
        collection_name = cast(str, config_dict["collection"])
        collection = get_collection(self.context, collection_name, "listing")
        columns = config_dict["columns"]

        rows = []
        for number, (key, publication) in enumerate(
            sorted(collection.publications.items()), start=1
        ):
            cells = []
            for column in columns:
                content = _cell_content(publication, column)
                # cells are Templates (or plain strings) from the schema, evaluated
                # once here; a TemplateError keeps its keypath, so the error
                # stays located where the template was written
                try:
                    cells.append(
                        evaluate(content, self.context, publication=publication)
                    )
                except TemplateError as e:
                    raise TemplateError(
                        f'Listing of "{collection_name}", column '
                        f'"{column["heading"]}", publication "{key}": {e.reason}',
                        e.keypath,
                    ) from e
            rows.append(ListingRow(number=number, cells=cells))

        tvars.update(
            {
                "headings": [column["heading"] for column in columns],
                "rows": rows,
                "numbered": config_dict["numbered"],
            }
        )
        return tvars


@dataclass
class ListingRow:
    """One row of a listing: its 1-based number and its cells' content."""

    number: int
    cells: list[str]


def _cell_content(
    publication: Publication, column: dict[str, Any]
) -> smartconfig.types.Template | str:
    """The (unevaluated) content for a column's cell in a publication's row.

    If the column requires something the publication lacks and the column
    gives ``cell_content_if_missing``, that is used; otherwise ``cell_content``.

    Parameters
    ----------
    publication : Publication
        The publication of the row.
    column : dict[str, Any]
        The column's resolved configuration.

    Returns
    -------
    smartconfig.types.Template | str
        A template, or a plain string, to be passed to :func:`evaluate`.
    """
    # returned as is (not str()), since a Template is evaluated by the caller
    requires = column.get("requires")
    if requires is not None and requires["cell_content_if_missing"] is not None:
        if _is_something_missing(publication, requires):
            return cast(
                smartconfig.types.Template | str, requires["cell_content_if_missing"]
            )
    return cast(smartconfig.types.Template | str, column["cell_content"])


def _is_something_missing(publication: Publication, requirements) -> bool:
    """Check if a publication is missing required artifacts or metadata."""
    if requirements is None:
        return False

    for artifact in requirements.get("artifacts", []):
        if artifact not in publication.artifacts:
            return True

    for metadata_key in requirements.get("metadata", []):
        if metadata_key not in publication.metadata:
            return True

    for metadata_key in requirements.get("non_null_metadata", []):
        if (
            metadata_key not in publication.metadata
            or publication.metadata[metadata_key] is None
        ):
            return True

    return False


def _collect(inputs):
    inputs.elements["listing"] = Listing
    return inputs


extension = Extension(
    name="builtin-listing",
    hooks={"on_render_collect": _collect},
)
