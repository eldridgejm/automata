"""Element for displaying a week-by-week course schedule."""

import datetime
from dataclasses import dataclass
from typing import Any, TypeVar, cast

import smartconfig

import automata.materials
import automata.util.weeks
from automata.extensions import Extension
from automata.util.resolution import TemplateError
from automata.website import (
    RenderContext,
    TemplateElement,
    evaluate,
    template_field,
    value_or_template,
)

from ._common import get_collection

# helpers ==============================================================================

T = TypeVar("T")


def flatten(list_of_lists: list[list[T]]) -> list[T]:
    """Flatten a list of lists into a single list."""
    return [item for sublist in list_of_lists for item in sublist]


# schemas ==============================================================================

# The schedule is one schema, checked in full when the configuration is resolved.
# Fields that depend on a publication (or the render context) are templates at the
# leaves: a template-only field must be written with !template, and a
# plain-or-template field is read when the file is read unless written with
# !template. They are evaluated when the schedule is rendered, by make_activity().

STRING: smartconfig.types.Schema = {"type": "string"}

# the parameters of templates in an activity collection's for_each_publication; the
# render context's names are always given too
PUBLICATION_PARAMETERS = ("publication",)

# the resource types an extra activity can use, which need no publication
EXTRA_ACTIVITY_RESOURCE_TYPES = ("html", "markdown", "links")


# resource config schemas --------------------------------------------------------------


def resource_schema(
    parameters: tuple[str, ...], publication_resources: bool
) -> smartconfig.types.DynamicSchema:
    """A dynamic schema for a resource, chosen by its ``type``.

    An activity can contain a list of several resources, and each can be a
    different type, so the schema is chosen on-the-fly.

    Parameters
    ----------
    parameters : tuple[str, ...]
        The parameters of the resource's templates, besides the render context's
        names (e.g., ``("publication",)``).
    publication_resources : bool
        Whether the resource may be ``metadata_links`` or ``artifact_links``,
        which need a publication.

    Returns
    -------
    smartconfig.types.DynamicSchema
        The resource schema.

    """

    def text(**extras: Any) -> smartconfig.types.DynamicSchema:
        return value_or_template(STRING, parameters, **extras)

    title = text(nullable=True, default=None)
    icon: smartconfig.types.Schema = {
        "type": "string",
        "nullable": True,
        "default": None,
    }

    html: smartconfig.types.Schema = {
        "type": "dict",
        "required_keys": {"type": STRING, "html": text()},
        "optional_keys": {"title": title, "icon": icon},
    }

    markdown: smartconfig.types.Schema = {
        "type": "dict",
        "required_keys": {"type": STRING, "markdown": text()},
        "optional_keys": {"title": title, "icon": icon},
    }

    # a list of links; style is e.g. "bulleted", "numbered" or "buttons"
    links: smartconfig.types.Schema = {
        "type": "dict",
        "required_keys": {
            "links": {
                "type": "list",
                "element_schema": {
                    "type": "dict",
                    "required_keys": {"text": text(), "url": text()},
                },
            }
        },
        "optional_keys": {
            "type": {"type": "string", "default": "links"},
            "title": title,
            "icon": icon,
            "style": {"type": "string", "nullable": True, "default": "numbered"},
        },
    }

    # a link per entry of a publication's metadata; each is a template of the link
    link = template_field(STRING, ("link", *parameters))
    metadata_links: smartconfig.types.Schema = {
        "type": "dict",
        "required_keys": {
            "type": STRING,
            "metadata_key_for_links": STRING,
            "for_each_link": {
                "type": "dict",
                "required_keys": {"text": link, "url": link},
            },
        },
        "optional_keys": {
            "title": title,
            "icon": icon,
            "style": {"type": "string", "nullable": True, "default": "numbered"},
        },
    }

    # links to the publication's artifacts; style is e.g. "bulleted", "numbered" or
    # "buttons"
    artifact_links: smartconfig.types.Schema = {
        "type": "dict",
        "required_keys": {
            "links": {
                "type": "list",
                "element_schema": {
                    "type": "dict",
                    "required_keys": {"text": STRING, "artifact": STRING},
                },
            }
        },
        "optional_keys": {
            "type": {"type": "string", "default": "artifact_links"},
            "title": title,
            "icon": icon,
            "style": {"type": "string", "nullable": True, "default": "buttons"},
        },
    }

    schemas = {
        "html": html,
        "markdown": markdown,
        "links": links,
        "metadata_links": metadata_links,
        "artifact_links": artifact_links,
    }

    def schema(config: Any, keypath: Any) -> smartconfig.types.Schema:
        if not isinstance(config, dict) or "type" not in config:
            raise smartconfig.exceptions.ResolutionError(
                "Resource config missing required 'type' field.", keypath
            )

        resource_type = config["type"]
        if resource_type not in schemas:
            raise smartconfig.exceptions.ResolutionError(
                f"Unsupported resource type: {resource_type}.", keypath
            )

        # metadata_links and artifact_links need a publication, which an extra
        # activity does not have; this is found when the file is read
        if (
            not publication_resources
            and resource_type not in EXTRA_ACTIVITY_RESOURCE_TYPES
        ):
            raise smartconfig.exceptions.ResolutionError(
                f"Extra activities can only use 'html', 'markdown', or 'links' "
                f"resource types, but got '{resource_type}'.",
                (*keypath, "type"),
            )

        return schemas[resource_type]

    return schema


# activity config and activity collection config schemas -------------------------------


def activity_schema(
    parameters: tuple[str, ...], publication_resources: bool
) -> smartconfig.types.Schema:
    """The schema of an activity.

    Parameters
    ----------
    parameters : tuple[str, ...]
        The parameters of the activity's templates, besides the render context's
        names (e.g., ``("publication",)``).
    publication_resources : bool
        Whether its resources may be ``metadata_links`` or ``artifact_links``.

    Returns
    -------
    smartconfig.types.Schema
        The activity schema.

    """
    date: smartconfig.types.Schema = {"type": "date"}
    return {
        "type": "dict",
        "required_keys": {
            "title": value_or_template(STRING, parameters),
            "start_displaying_on": value_or_template(date, parameters),
            "resources": {
                "type": "list",
                "element_schema": resource_schema(parameters, publication_resources),
            },
        },
        "optional_keys": {
            "week_range_start": value_or_template(
                date, parameters, nullable=True, default=None
            ),
            "week_range_end": value_or_template(
                date, parameters, nullable=True, default=None
            ),
            "due_datetime": value_or_template(
                {"type": "datetime"}, parameters, nullable=True, default=None
            ),
        },
    }


# an activity per publication of a collection
PUBLICATION_ACTIVITY_SCHEMA = activity_schema(PUBLICATION_PARAMETERS, True)

# an activity not tied to a publication
EXTRA_ACTIVITY_SCHEMA = activity_schema((), False)


ACTIVITY_COLLECTION_CONFIG_SCHEMA = {
    "type": "dict",
    "required_keys": {
        "collection": {"type": "string"},
        "for_each_publication": PUBLICATION_ACTIVITY_SCHEMA,
    },
}


# misc. configs  -----------------------------------------------------------------------


# an announcement. If the week is None, the announcement is shown at the top of
# the most recent week, every week. If start_displaying_on is set, the
# announcement is hidden until that date.
ANNOUNCEMENT_SCHEMA: smartconfig.types.Schema = {
    "type": "dict",
    "required_keys": {
        "week": {"type": "integer", "nullable": True},
        "content": value_or_template(STRING),
    },
    "optional_keys": {
        "urgent": {"type": "boolean", "default": False},
        "start_displaying_on": {"type": "date", "nullable": True, "default": None},
    },
}

# an event
EVENT_SCHEMA: smartconfig.types.Schema = {
    "type": "dict",
    "required_keys": {"name": {"type": "string"}, "date": {"type": "date"}},
}


# full schema --------------------------------------------------------------------------

SCHEDULE_SCHEMA = {
    "type": "dict",
    "required_keys": {
        "week_topics": {"type": "list", "element_schema": {"type": "string"}},
        "primary_activity_collections": {
            "type": "list",
            "element_schema": ACTIVITY_COLLECTION_CONFIG_SCHEMA,
        },
        "secondary_activity_collections": {
            "type": "list",
            "element_schema": ACTIVITY_COLLECTION_CONFIG_SCHEMA,
        },
    },
    "optional_keys": {
        "week_order": {"type": "string", "default": "this_week_first"},
        "events": {
            "type": "list",
            "element_schema": EVENT_SCHEMA,
            "default": [],
        },
        "announcements": {
            "type": "list",
            "element_schema": ANNOUNCEMENT_SCHEMA,
            "default": [],
        },
        "extra_primary_activities": {
            "type": "list",
            "element_schema": EXTRA_ACTIVITY_SCHEMA,
            "default": [],
        },
        "extra_secondary_activities": {
            "type": "list",
            "element_schema": EXTRA_ACTIVITY_SCHEMA,
            "default": [],
        },
    },
}

# make_activities() ====================================================================


@dataclass
class Activity:
    title: str
    resources: list[dict]
    start_displaying_on: datetime.date
    week_range_start: datetime.date | None
    week_range_end: datetime.date | None
    due_datetime: datetime.datetime | None


# make_activity ------------------------------------------------------------------------


def fixup_metadata_links_resource_config(
    config: dict,
    context: RenderContext,
    publication: automata.materials.Publication,
) -> dict:
    """Evaluates a metadata links resource for a publication, resulting in a simple
    links resource configuration.

    The title is evaluated with the publication, and each link's text and url once
    per entry of the publication's metadata, with that entry as ``link``. The
    render context's names are available to every template.

    Any markdown-to-html conversion is handled in the schedule.html template.

    Parameters
    ----------
    config : dict
        The resolved metadata links resource configuration.
    context : RenderContext
        The rendering context.
    publication : automata.materials.Publication
        The publication from which to source the links.

    Returns
    -------
    dict
        The links resource configuration.

    Raises
    ------
    automata.util.resolution.TemplateError
        If a template cannot be evaluated.

    """
    key = config["metadata_key_for_links"]
    if key in publication.metadata:
        links = publication.metadata[key]
    else:
        links = []

    for_each_link = config["for_each_link"]
    return {
        "type": "links",
        "title": evaluate(config["title"], context, publication=publication),
        "icon": config["icon"],
        "style": config["style"],
        "links": [
            {
                "text": evaluate(
                    for_each_link["text"], context, link=link, publication=publication
                ),
                "url": evaluate(
                    for_each_link["url"], context, link=link, publication=publication
                ),
            }
            for link in links
        ],
    }


def fixup_artifact_links_resource_config(
    config: dict, publication: automata.materials.Publication
) -> dict:
    """Converts artifact links resource configuration into links resource configuration.

    This function converts artifact references to actual URLs by looking up the artifact
    paths in the publication. If the artifact doesn't exist (i.e., it hasn't yet been
    released), that link is omitted.

    Parameters
    ----------
    config : dict
        The artifact links resource configuration.
    publication : automata.materials.Publication
        The publication from which to resolve artifact paths.

    Returns
    -------
    dict
        The resolved links resource configuration.

    """
    new_config: smartconfig.types.ConfigurationDict = {
        "type": "links",
        "title": config.get("title"),
        "icon": config.get("icon"),
        "style": config.get("style"),
    }

    # Convert each artifact link to a regular link
    new_config["links"] = []
    for link in config["links"]:
        if link["artifact"] in publication.artifacts:
            cast(list, new_config["links"]).append(
                {
                    "text": link["text"],
                    "url": publication.artifacts[link["artifact"]].path,
                }
            )

    return new_config


def make_resource(config: dict, context: RenderContext, **parameters: Any) -> dict:
    """Evaluates a resolved resource's templates, resulting in a resource of type
    ``html``, ``markdown`` or ``links``.

    Parameters
    ----------
    config : dict
        The resolved resource configuration.
    context : RenderContext
        The rendering context.
    **parameters : Any
        The templates' parameters (e.g., ``publication=...``). A
        ``metadata_links`` or ``artifact_links`` resource needs ``publication``;
        the schema allows them only where one is given.

    Returns
    -------
    dict
        The resource, with its templates evaluated.

    Raises
    ------
    automata.util.resolution.TemplateError
        If a template cannot be evaluated.

    """
    resource_type = config["type"]

    if resource_type == "metadata_links":
        return fixup_metadata_links_resource_config(
            config, context, parameters["publication"]
        )

    # every other type's title may be a template too
    resource = {**config, "title": evaluate(config["title"], context, **parameters)}

    if resource_type == "artifact_links":
        return fixup_artifact_links_resource_config(resource, parameters["publication"])

    if resource_type == "links":
        resource["links"] = [
            {
                "text": evaluate(link["text"], context, **parameters),
                "url": evaluate(link["url"], context, **parameters),
            }
            for link in config["links"]
        ]
    else:
        # html or markdown
        resource[resource_type] = evaluate(config[resource_type], context, **parameters)

    return resource


def make_activity(config: dict, context: RenderContext, **parameters: Any) -> Activity:
    """Makes an Activity from a resolved activity configuration, evaluating its
    templates.

    Parameters
    ----------
    config : dict
        The resolved activity configuration: an extra activity, or an activity
        collection's ``for_each_publication``.
    context : RenderContext
        The rendering context, whose names are available to every template.
    **parameters : Any
        The templates' own parameters: ``publication=...`` for an activity
        collection, none for an extra activity.

    Returns
    -------
    Activity
        The resulting Activity instance.

    Raises
    ------
    automata.util.resolution.TemplateError
        If a template cannot be evaluated. Its keypath is the template's own.

    """
    return Activity(
        title=evaluate(config["title"], context, **parameters),
        resources=[
            make_resource(resource, context, **parameters)
            for resource in config["resources"]
        ],
        start_displaying_on=evaluate(
            config["start_displaying_on"], context, **parameters
        ),
        week_range_start=evaluate(config["week_range_start"], context, **parameters),
        week_range_end=evaluate(config["week_range_end"], context, **parameters),
        due_datetime=evaluate(config["due_datetime"], context, **parameters),
    )


def make_activities_from_collection_config(
    config: dict, context: RenderContext
) -> list[Activity]:
    """Makes an Activity for each publication of a collection.

    This is a main helper function for `make_activities` below. It is applied in a
    loop to all elements of `primary_activity_collections` and
    `secondary_activity_collections`.

    Notes
    -----

    This function is given a resolved collection config of the form:

        ```yaml
        collection: "some_collection_name"
        for_each_publication:
          title: !template "Activity for ${ publication.metadata.title }"
          start_displaying_on: !template "${ publication.metadata.release_date }"
          resources:
              ...
        ```

    The templates in `for_each_publication` are evaluated for each publication of
    the collection; plain values are the same for every publication.

    Parameters
    ----------
    config : dict
        The resolved collection configuration.
    context : RenderContext
        The rendering context.

    Returns
    -------
    list[Activity]
        The list of Activity instances.

    Raises
    ------
    automata.util.resolution.TemplateError
        If a template cannot be evaluated for a publication; the reason names it.

    """
    collection = get_collection(context, config["collection"], "schedule")

    # one publication at a time, so that errors can name it
    activities = []
    for key, publication in collection.publications.items():
        try:
            activities.append(
                make_activity(
                    config["for_each_publication"], context, publication=publication
                )
            )
        except TemplateError as e:
            raise TemplateError(
                f'{e.reason} (for publication "{key}")', e.keypath
            ) from None

    return activities


# make_activities ----------------------------------------------------------------------


def make_activities(
    config: dict, context: RenderContext, weeks: list[automata.util.weeks.Week]
) -> tuple[dict[int | None, list[Activity]], dict[int | None, list[Activity]]]:
    """Maps week numbers to Activities that should be displayed in that week.

    This function is provided a schedule configuration that has been resolved,
    but which requires further processing to produce activities. In particular,
    this function does the following:

        1. Make activities from each activity collection in the primary and
           secondary activity collections: the templates in the
           `for_each_publication` config are evaluated for each publication in
           the specified collection. Metadata links and artifact links resources
           are converted into simple links resources at this step.

        2. Make activities from each extra activity config in the primary and secondary
           extra activities. Their templates are evaluated with the render context
           alone, as they are not tied to a publication.

        3. Place each activity into the appropriate "display week" based on the
           activity's display date attributes. This step handles default values
           for display dates that are `None`.

    Parameters
    ----------
    config : dict
        The schedule configuration.
    context : RenderContext
        The rendering context.
    weeks : list[automata.util.weeks.Week]
        The list of weeks in the schedule.

    Returns
    -------
    tuple[dict[int | None, list[Activity]], dict[int | None, list[Activity]]]
        A pair of dictionaries (primary and secondary) mapping week numbers to lists
        of activities.

    """

    # the errors here are TemplateErrors, whose keypaths are already the
    # templates' own, so they are not prefixed
    primary_activities = flatten(
        [
            make_activities_from_collection_config(entry, context)
            for entry in config["primary_activity_collections"]
        ]
    )
    secondary_activities = flatten(
        [
            make_activities_from_collection_config(entry, context)
            for entry in config["secondary_activity_collections"]
        ]
    )
    primary_activities += [
        make_activity(entry, context) for entry in config["extra_primary_activities"]
    ]
    secondary_activities += [
        make_activity(entry, context) for entry in config["extra_secondary_activities"]
    ]

    week_to_primary_activities = automata.util.weeks.place_into_display_weeks(
        primary_activities,
        weeks,
        current_date=context.current_time.date(),
        start_displaying_on=lambda a: a.start_displaying_on,
        week_range_start=lambda a: a.week_range_start,
        week_range_end=lambda a: a.week_range_end,
    )

    week_to_secondary_activities = automata.util.weeks.place_into_display_weeks(
        secondary_activities,
        weeks,
        current_date=context.current_time.date(),
        start_displaying_on=lambda a: a.start_displaying_on,
        week_range_start=lambda a: a.week_range_start,
        week_range_end=lambda a: a.week_range_end,
    )

    return week_to_primary_activities, week_to_secondary_activities


# make_events() ========================================================================


@dataclass
class Event:
    name: str
    date: datetime.date
    display_week: int | None


def make_events(element_config, weeks) -> dict[int | None, list[Event]]:
    """Produces a dict mapping week numbers to Event instances from the
    events in the config.

    This function determines the display week of the event. If the event date does not
    fall into any week, the display week is set to None.

    Parameters
    ----------
    element_config : dict
        The configuration for the schedule element.
    weeks : list[automata.util.weeks.Week]
        The list of weeks in the schedule.

    Returns
    -------
    dict[int | None, list[Event]]
        A dictionary mapping week numbers to lists of events.

    """
    week_to_events: dict[int | None, list[Event]] = {week.number: [] for week in weeks}
    week_to_events[None] = []

    for event_config in element_config["events"]:
        week = automata.util.weeks.find_week(weeks, event_config["date"])
        display_week_number = week.number if week else None

        event = Event(
            name=event_config["name"],
            date=event_config["date"],
            display_week=display_week_number,
        )

        week_to_events[display_week_number].append(event)

    return week_to_events


# make_announcements() =================================================================


@dataclass
class Announcement:
    week: int | None
    content: str
    urgent: bool
    display_week: int | None


def make_announcements(
    element_config,
    weeks: list[automata.util.weeks.Week],
    context: RenderContext,
) -> dict[int | None, list[Announcement]]:
    """Produces a dict mapping week numbers to Announcement instances from
    the announcements in the config.

    This function determines the display week of the announcement. If the announcement's
    week attribute is None, the display week is set to the most recent week.
    Announcements whose start_displaying_on is after the current date are left out.

    Parameters
    ----------
    element_config : dict
        The configuration for the schedule element.
    weeks : list[automata.util.weeks.Week]
        The list of weeks in the schedule.
    context : RenderContext
        The rendering context: its current time determines the most recent week,
        and its names are available to a content template.

    Returns
    -------
    dict[int | None, list[Announcement]]
        A dictionary mapping week numbers to lists of announcements.

    Raises
    ------
    automata.util.resolution.TemplateError
        If a content template cannot be evaluated.

    """
    current_date = context.current_time.date()

    week_to_announcements: dict[int | None, list[Announcement]] = {
        week.number: [] for week in weeks
    }
    week_to_announcements[None] = []

    # Find the most recent week for announcements with week=None
    past_weeks, _ = automata.util.weeks.order_weeks_by_recency(weeks, current_date)
    most_recent_week = past_weeks[0] if past_weeks else None

    numbers = sorted(week.number for week in weeks)
    for i, announcement_config in enumerate(element_config.get("announcements", [])):
        week = announcement_config["week"]
        if week is not None and week not in week_to_announcements:
            raise smartconfig.exceptions.ResolutionError(
                f"Week {week} is not in the schedule, which has weeks "
                f"{numbers[0]} to {numbers[-1]}."
                if numbers
                else f"Week {week} is not in the schedule, which has no weeks.",
                ("announcements", str(i), "week"),
            )

        start = announcement_config.get("start_displaying_on")
        if start is not None and start > current_date:
            continue

        if announcement_config["week"] is None:
            # Show at the top of the most recent week
            display_week = most_recent_week.number if most_recent_week else None
        else:
            # Show in the specified week
            display_week = announcement_config["week"]

        announcement = Announcement(
            week=announcement_config["week"],
            # a template is evaluated here, once; its result is not evaluated again
            content=evaluate(announcement_config["content"], context),
            urgent=announcement_config.get("urgent", False),
            display_week=display_week,
        )

        week_to_announcements[display_week].append(announcement)

    return week_to_announcements


# misc. ================================================================================


def order_weeks(
    week_order: str,
    weeks: list[automata.util.weeks.Week],
    current_date: datetime.date,
) -> list[automata.util.weeks.Week]:
    """Order weeks based on the specified week order.

    Parameters
    ----------
    week_order : str
        The order in which to arrange the weeks. Options are:
        - "this_week_first": Start with the current week, then past weeks (most recent
          first), then future weeks (soonest first).
        - "chronological": Start with the earliest week and proceed to the latest.
    weeks : list[automata.util.weeks.Week]
        The list of weeks to order.
    current_date : datetime.date
        The current date used to determine the current week.

    Returns
    -------
    list[automata.util.weeks.Week]
        The ordered list of weeks.
    """
    if week_order == "this_week_first":
        past, future = automata.util.weeks.order_weeks_by_recency(weeks, current_date)
        return past + future
    elif week_order == "chronological":
        return sorted(weeks, key=lambda w: w.start_date)
    else:
        raise smartconfig.exceptions.ResolutionError(
            f'Must be "this_week_first" or "chronological", not "{week_order}".',
            ("week_order",),
        )


# schedule element =====================================================================


class Schedule(TemplateElement):
    """Element that displays a weekly course schedule."""

    template = "elements/schedule.html"
    schema = SCHEDULE_SCHEMA

    def _first_week_start(self) -> datetime.date:
        """The first week's start: the course's."""
        start = self.context.course.get("first_week_start")
        if start is None:
            raise smartconfig.exceptions.ResolutionError(
                "The schedule needs the start of the first week: set "
                "course.first_week_start in automata.yaml.",
                (),
            )
        return cast(datetime.date, start)

    def _first_week_number(self) -> int:
        """The first week's number: the course's, or 1."""
        return int(self.context.course.get("first_week_number", 1))

    def template_vars(
        self,
        config: smartconfig.types.Configuration,
    ) -> dict[str, Any]:
        """
        Provide the template variables:

            weeks : list[Week]
                A list of Week objects, one for each topic in the config's `week_topics`
                field
            this_week : Week | None
                The Week object corresponding to the current date, if any.
            topics : dict[int, str]
                A mapping from week numbers to topics.
            primary_activities : dict[int | None, list[Activity]]
                A mapping from week numbers to the primary activities for that week.
            secondary_activities : dict[int | None, list[Activity]]
                A mapping from week numbers to the secondary activities for that week.
            announcements : dict[int | None, list[Announcement]]
                A mapping from week numbers to the announcements for that week.
            events : dict[int | None, list[Event]]
                A mapping from week numbers to the events for that week.

        For the last four mappings, the "None" key corresponds to activities, events,
        or announcements that did not land in any week.

        Parameters
        ----------
        config : smartconfig.types.Configuration
            The configuration for this element.

        Returns
        -------
        dict[str, Any]
            A dictionary of template variables to add to the context.
        """

        tvars = super().template_vars(config)

        config_dict = cast(dict[str, Any], config)

        weeks = automata.util.weeks.make_n_weeks(
            start_date=self._first_week_start(),
            n=len(config_dict["week_topics"]),
            first_week_number=self._first_week_number(),
        )

        topics = {
            week.number: topic for week, topic in zip(weeks, config_dict["week_topics"])
        }

        weeks = order_weeks(
            config_dict.get("week_order", "this_week_first"),
            weeks,
            self.context.current_time.date(),
        )

        this_week = automata.util.weeks.find_week(
            weeks, self.context.current_time.date()
        )

        events = make_events(config_dict, weeks)

        announcements = make_announcements(config_dict, weeks, self.context)

        primary_activities, secondary_activities = make_activities(
            config_dict, self.context, weeks
        )

        tvars.update(
            {
                "weeks": weeks,
                "this_week": this_week,
                "topics": topics,
                "primary_activities": primary_activities,
                "secondary_activities": secondary_activities,
                "announcements": announcements,
                "events": events,
            }
        )

        return tvars


def _collect(inputs):
    inputs.elements["schedule"] = Schedule
    return inputs


extension = Extension(
    name="builtin-schedule",
    hooks={"on_render_collect": _collect},
)
