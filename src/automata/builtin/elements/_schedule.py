"""Element for displaying a week-by-week course schedule."""

import datetime
import logging
from dataclasses import dataclass
from typing import Any, cast

import smartconfig

import automata.materials
import automata.util.weeks
from automata.util.resolution import TemplateError, evaluate_template
from automata.website import Element, RenderContext, evaluate, template_field

from ._common import get_collection

logger = logging.getLogger(__name__)

# schemas ==============================================================================

# An activity collection's for_each_publication is one template, evaluated once per
# publication; the result is the whole activity. Inside it, every field is plain in
# the schema (a title is a string, a date a date), and only for_each_link's text and
# url are templates of their own, evaluated once per link. Each list of extra
# activities is one template too, evaluated once. The structure inside a template is
# checked when the configuration is resolved; its ${ ... } and its conversions (a
# string to a date) are not, until it is evaluated, by make_activities().

STRING: smartconfig.types.Schema = {"type": "string"}

# the resource types an extra activity can use, which need no publication
EXTRA_ACTIVITY_RESOURCE_TYPES = ("html", "markdown", "links")

# for_each_link's text and url: a template inside for_each_publication's, with the
# one parameter link. It sees publication and the render context's names from the
# template around it, so they aren't parameters of its own (smartconfig rejects a
# parameter named like an outer one).
LINK_TEMPLATE: smartconfig.types.Schema = {
    "type": "template",
    "schema": STRING,
    "parameters": ["link"],
}


# resource config schemas --------------------------------------------------------------


def resource_schema(publication_resources: bool) -> smartconfig.types.DynamicSchema:
    """A dynamic schema for a resource, chosen by its ``type``.

    An activity can contain a list of several resources, and each can be a
    different type, so the schema is chosen on-the-fly.

    Parameters
    ----------
    publication_resources : bool
        Whether the resource may be ``metadata_links`` or ``artifact_links``,
        which need a publication.

    Returns
    -------
    smartconfig.types.DynamicSchema
        The resource schema.

    """
    nullable_string: smartconfig.types.Schema = {
        "type": "string",
        "nullable": True,
        "default": None,
    }

    def resource(
        required_keys: dict[str, Any], style: str | None = None
    ) -> smartconfig.types.Schema:
        """A resource's schema: its *required_keys* besides ``type``, and an
        optional title and icon, and a style defaulting to *style* if given.

        A style is e.g. "bulleted", "numbered" or "buttons".
        """
        optional_keys = {"title": nullable_string, "icon": nullable_string}
        if style is not None:
            optional_keys["style"] = {
                "type": "string",
                "nullable": True,
                "default": style,
            }
        return {
            "type": "dict",
            "required_keys": {"type": STRING, **required_keys},
            "optional_keys": optional_keys,
        }

    def list_of_dicts(required_keys: dict[str, Any]) -> smartconfig.types.Schema:
        """The schema of a list of dicts, each with these *required_keys*."""
        return {
            "type": "list",
            "element_schema": {"type": "dict", "required_keys": required_keys},
        }

    schemas = {
        "html": resource({"html": STRING}),
        "markdown": resource({"markdown": STRING}),
        "links": resource(
            {"links": list_of_dicts({"text": STRING, "url": STRING})}, style="numbered"
        ),
        # a link per entry of a publication's metadata; each is a template of
        # the link
        "metadata_links": resource(
            {
                "metadata_key_for_links": STRING,
                "for_each_link": {
                    "type": "dict",
                    "required_keys": {"text": LINK_TEMPLATE, "url": LINK_TEMPLATE},
                },
            },
            style="numbered",
        ),
        # links to the publication's artifacts
        "artifact_links": resource(
            {"links": list_of_dicts({"text": STRING, "artifact": STRING})},
            style="buttons",
        ),
    }

    # called with the value as written, both when the configuration is resolved
    # and when the template around it is evaluated, so it looks only at the
    # structure (and type, which is never written with ${ ... })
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


def activity_schema(publication_resources: bool) -> smartconfig.types.Schema:
    """The schema of an activity, as a template evaluates to it.

    Parameters
    ----------
    publication_resources : bool
        Whether its resources may be ``metadata_links`` or ``artifact_links``.

    Returns
    -------
    smartconfig.types.Schema
        The activity schema.

    """
    date: smartconfig.types.Schema = {"type": "date"}
    optional_date: smartconfig.types.Schema = {
        "type": "date",
        "nullable": True,
        "default": None,
    }
    return {
        "type": "dict",
        "required_keys": {
            "title": STRING,
            "start_displaying_on": date,
            "resources": {
                "type": "list",
                "element_schema": resource_schema(publication_resources),
            },
        },
        "optional_keys": {
            "week_range_start": optional_date,
            "week_range_end": optional_date,
            "due_datetime": {"type": "datetime", "nullable": True, "default": None},
        },
    }


# an activity per publication of a collection: one template, evaluated with the
# publication (and the render context's names)
PUBLICATION_ACTIVITY_SCHEMA = template_field(activity_schema(True), ("publication",))

# activities not tied to a publication: one template around the whole list,
# evaluated with the render context's names. A missing key is an empty list.
EXTRA_ACTIVITIES_SCHEMA = template_field(
    {"type": "list", "element_schema": activity_schema(False)}, default=[]
)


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
# announcement is hidden until that date. Its content is read when the file is read.
ANNOUNCEMENT_SCHEMA: smartconfig.types.Schema = {
    "type": "dict",
    "required_keys": {
        "week": {"type": "integer", "nullable": True},
        "content": STRING,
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


# one week's message when it has no primary activities
NO_PRIMARY_ACTIVITIES_MESSAGE_SCHEMA: smartconfig.types.Schema = {
    "type": "dict",
    "required_keys": {"week": {"type": "integer"}, "message": {"type": "string"}},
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
        "no_primary_activities_message": {
            "type": "string",
            "nullable": True,
            "default": "No lectures this week :(",
        },
        "primary_activities_not_yet_displayed_message": {
            "type": "string",
            "nullable": True,
            "default": "Lectures not yet posted...",
        },
        "no_primary_activities_messages": {
            "type": "list",
            "element_schema": NO_PRIMARY_ACTIVITIES_MESSAGE_SCHEMA,
            "default": [],
        },
        "extra_primary_activities": EXTRA_ACTIVITIES_SCHEMA,
        "extra_secondary_activities": EXTRA_ACTIVITIES_SCHEMA,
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


def make_resource(
    config: dict, publication: automata.materials.Publication | None = None
) -> dict:
    """Converts an evaluated resource into one of type ``html``, ``markdown`` or
    ``links``.

    A ``metadata_links`` resource becomes a link per entry of the publication's
    metadata under ``metadata_key_for_links``: each link's text and url are
    templates of their own, evaluated once per entry, with that entry as
    ``link``. They see the publication and the render context's names from the
    template they are in. An ``artifact_links`` resource becomes a link to each
    of its artifacts in the publication; an artifact that doesn't exist (it
    hasn't been released yet) is left out. Any markdown-to-html conversion is
    handled in the schedule.html template.

    Parameters
    ----------
    config : dict
        The resource, from the evaluated activity.
    publication : automata.materials.Publication | None
        The activity's publication. A ``metadata_links`` or ``artifact_links``
        resource needs one; the schema allows them only where there is one.

    Returns
    -------
    dict
        The resource.

    Raises
    ------
    automata.util.resolution.TemplateError
        If a link's template cannot be evaluated.

    """
    resource_type = config["type"]
    if resource_type not in ("metadata_links", "artifact_links"):
        return config

    # the schema allows these two types only where there is a publication
    publication = cast(automata.materials.Publication, publication)
    if resource_type == "metadata_links":
        for_each_link = config["for_each_link"]
        links = [
            {
                "text": evaluate_template(for_each_link["text"], {"link": link}),
                "url": evaluate_template(for_each_link["url"], {"link": link}),
            }
            for link in publication.metadata.get(config["metadata_key_for_links"], [])
        ]
    else:
        links = [
            {
                "text": link["text"],
                "url": publication.artifacts[link["artifact"]].path,
            }
            for link in config["links"]
            if link["artifact"] in publication.artifacts
        ]
    return {
        "type": "links",
        "title": config["title"],
        "icon": config["icon"],
        "style": config["style"],
        "links": links,
    }


def make_activity(
    config: dict, publication: automata.materials.Publication | None = None
) -> Activity:
    """Makes an Activity from an evaluated activity configuration.

    Parameters
    ----------
    config : dict
        The activity, as its template evaluated to: an extra activity, or an
        activity collection's ``for_each_publication`` for one publication.
    publication : automata.materials.Publication | None
        The activity's publication, if it has one.

    Returns
    -------
    Activity
        The resulting Activity instance.

    Raises
    ------
    automata.util.resolution.TemplateError
        If a link's template cannot be evaluated.

    """
    return Activity(
        title=config["title"],
        resources=[
            make_resource(resource, publication) for resource in config["resources"]
        ],
        start_displaying_on=config["start_displaying_on"],
        week_range_start=config["week_range_start"],
        week_range_end=config["week_range_end"],
        due_datetime=config["due_datetime"],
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
        for_each_publication: !template
          title: "Activity for ${ publication.metadata.title }"
          start_displaying_on: "${ publication.metadata.release_date }"
          resources:
              ...
        ```

    `for_each_publication` is a template, evaluated once for each publication of
    the collection, with the publication and the render context's names.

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
            activity = evaluate(
                config["for_each_publication"], context, publication=publication
            )
            activities.append(make_activity(activity, publication))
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
    primary_activities = [
        activity
        for entry in config["primary_activity_collections"]
        for activity in make_activities_from_collection_config(entry, context)
    ]
    secondary_activities = [
        activity
        for entry in config["secondary_activity_collections"]
        for activity in make_activities_from_collection_config(entry, context)
    ]
    # each list of extra activities is one template, evaluated once
    primary_activities += [
        make_activity(entry)
        for entry in evaluate(config["extra_primary_activities"], context)
    ]
    secondary_activities += [
        make_activity(entry)
        for entry in evaluate(config["extra_secondary_activities"], context)
    ]

    def place(activities: list[Activity]) -> dict[int | None, list[Activity]]:
        return automata.util.weeks.place_into_display_weeks(
            activities,
            weeks,
            current_date=context.current_time.date(),
            start_displaying_on=lambda a: a.start_displaying_on,
            week_range_start=lambda a: a.week_range_start,
            week_range_end=lambda a: a.week_range_end,
        )

    return place(primary_activities), place(secondary_activities)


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
    week attribute is None, the display week is set to the most recent week (or,
    before the first week starts, the first week).
    Announcements whose start_displaying_on is after the current date are left out.

    Parameters
    ----------
    element_config : dict
        The configuration for the schedule element.
    weeks : list[automata.util.weeks.Week]
        The list of weeks in the schedule.
    context : RenderContext
        The rendering context: its current time determines the most recent week.

    Returns
    -------
    dict[int | None, list[Announcement]]
        A dictionary mapping week numbers to lists of announcements.

    Raises
    ------
    smartconfig.exceptions.ResolutionError
        If an announcement's week is not in the schedule.

    """
    current_date = context.current_time.date()

    week_to_announcements: dict[int | None, list[Announcement]] = {
        week.number: [] for week in weeks
    }
    week_to_announcements[None] = []

    # Find the most recent week for announcements with week=None: before the
    # first week starts, the first
    past_weeks, future_weeks = automata.util.weeks.order_weeks_by_recency(
        weeks, current_date
    )
    candidates = past_weeks or future_weeks
    most_recent_week = candidates[0] if candidates else None

    for keypath, message in _weeks_not_in_schedule(
        element_config, [week.number for week in weeks], "announcements"
    ):
        raise smartconfig.exceptions.ResolutionError(message, keypath)
    for announcement_config in element_config.get("announcements", []):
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
            content=announcement_config["content"],
            urgent=announcement_config.get("urgent", False),
            display_week=display_week,
        )

        week_to_announcements[display_week].append(announcement)

    return week_to_announcements


# what lands in no week ================================================================


def _span(weeks: list[automata.util.weeks.Week]) -> str:
    """The days *weeks* cover, e.g. "2024-01-08 to 2024-01-28"."""
    if not weeks:
        return "it has none"
    first = min(week.start_date for week in weeks)
    last = max(week.start_date for week in weeks) + datetime.timedelta(days=6)
    return f"{first} to {last}"


def events_outside_weeks(
    config: dict[str, Any],
    first_week_start: datetime.date,
    first_week_number: int = 1,
) -> list[tuple[int, str]]:
    """The events in the schedule *config* that are in none of its weeks (which
    are not shown), as (position in ``events``, message) pairs.

    ``automata check`` reports these, and the build warns about them.
    """
    weeks = automata.util.weeks.make_n_weeks(
        start_date=first_week_start,
        n=len(config["week_topics"]),
        first_week_number=first_week_number,
    )
    return [
        (
            i,
            f'The schedule\'s event "{event["name"]}" ({event["date"]}) is in none '
            f"of its weeks ({_span(weeks)}), so it is not shown. Add a week to "
            f"week_topics, or move the event.",
        )
        for i, event in enumerate(config.get("events", []))
        if automata.util.weeks.find_week(weeks, event["date"]) is None
    ]


# the orders the weeks can be shown in (see order_weeks)
WEEK_ORDERS = ("this_week_first", "chronological")


def _week_order_problem(week_order: str) -> str:
    return f'Expected "{WEEK_ORDERS[0]}" or "{WEEK_ORDERS[1]}", but got "{week_order}".'


def _weeks_not_in_schedule(
    config: dict[str, Any], numbers: list[int], key: str
) -> list[tuple[tuple[str, ...], str]]:
    """The entries of *key* (``announcements`` or
    ``no_primary_activities_messages``) in the schedule *config* whose ``week``
    is none of the schedule's week *numbers*, as (keypath, message) pairs. An
    announcement's week may be null (the latest week so far)."""
    numbers = sorted(numbers)
    if numbers:
        null = (
            " (or null, for the latest week so far)" if key == "announcements" else ""
        )
        advice = (
            f"which has weeks {numbers[0]} to {numbers[-1]}. Use one of them{null}, "
            f"or add a week to week_topics."
        )
    else:
        advice = "which has no weeks. Add them to week_topics."
    problems: list[tuple[tuple[str, ...], str]] = []
    for i, entry in enumerate(config.get(key, [])):
        week = entry["week"]
        if week not in numbers and not (key == "announcements" and week is None):
            message = f"Week {week} is not in the schedule, {advice}"
            problems.append(((key, str(i), "week"), message))
    return problems


def config_problems(
    config: dict[str, Any],
    first_week_start: datetime.date,
    first_week_number: int = 1,
) -> list[tuple[tuple[str, ...], str]]:
    """The mistakes in the schedule *config* that its schema can't catch, as
    (keypath in the config, message) pairs: a ``week_order`` that isn't one
    of :data:`WEEK_ORDERS`, events in none of its weeks, and announcements
    and ``no_primary_activities_messages`` for weeks it doesn't have.

    ``automata check`` reports these. Building fails on all but the events,
    which it warns about.
    """
    problems: list[tuple[tuple[str, ...], str]] = []
    week_order = config.get("week_order", WEEK_ORDERS[0])
    if week_order not in WEEK_ORDERS:
        problems.append((("week_order",), _week_order_problem(week_order)))
    problems += [
        (("events", str(i)), message)
        for i, message in events_outside_weeks(
            config, first_week_start, first_week_number
        )
    ]
    numbers = [first_week_number + i for i in range(len(config["week_topics"]))]
    for key in ("announcements", "no_primary_activities_messages"):
        problems += _weeks_not_in_schedule(config, numbers, key)
    return problems


def _warn_about_what_is_in_no_week(
    config: dict[str, Any],
    weeks: list[automata.util.weeks.Week],
    activities: list[dict[int | None, list[Activity]]],
    current_date: datetime.date,
    first_week_start: datetime.date,
    first_week_number: int,
) -> None:
    """Warn about the events, and the activities being shown, that are in none
    of the schedule's weeks, and so are not shown."""
    for _, message in events_outside_weeks(config, first_week_start, first_week_number):
        logger.warning(message)
    for by_week in activities:
        for activity in by_week[None]:
            # (an activity is in no week, too, until it is shown)
            if activity.start_displaying_on <= current_date:
                logger.warning(
                    f'The schedule\'s activity "{activity.title}" is in none of '
                    f"its weeks ({_span(weeks)}), so it is not shown. Add a week "
                    f"to week_topics, or change its dates."
                )


# make_no_primary_activities_messages() ================================================


def make_no_primary_activities_messages(
    element_config,
    weeks: list[automata.util.weeks.Week],
    undisplayed_primary_activities: list[Activity],
    current_date: datetime.date,
) -> dict[int, str | None]:
    """Maps each week number to the message shown if the week has no primary activities.

    A week listed in `no_primary_activities_messages` gets its own message. A week
    with primary activities that are not displayed yet (their start_displaying_on is
    in the future) gets `primary_activities_not_yet_displayed_message`, and any other
    week gets `no_primary_activities_message`. Either can be None, for no message.

    Parameters
    ----------
    element_config : dict
        The configuration for the schedule element.
    weeks : list[automata.util.weeks.Week]
        The list of weeks in the schedule.
    undisplayed_primary_activities : list[Activity]
        The primary activities not displayed in any week.
    current_date : datetime.date
        The current date, used to tell which activities are not displayed yet.

    Returns
    -------
    dict[int, str | None]
        A dictionary mapping week numbers to messages.

    """
    # the weeks that activities not displayed yet will be displayed in, once they are
    weeks_with_activities_to_come = set()
    for activity in undisplayed_primary_activities:
        if activity.start_displaying_on <= current_date:
            continue
        week = automata.util.weeks.find_display_week(
            weeks,
            activity.start_displaying_on,
            activity.week_range_start,
            activity.week_range_end,
            current_date=activity.start_displaying_on,
        )
        if week is not None:
            weeks_with_activities_to_come.add(week.number)

    messages: dict[int, str | None] = {
        week.number: element_config.get(
            "primary_activities_not_yet_displayed_message"
            if week.number in weeks_with_activities_to_come
            else "no_primary_activities_message"
        )
        for week in weeks
    }

    for keypath, message in _weeks_not_in_schedule(
        element_config, list(messages), "no_primary_activities_messages"
    ):
        raise smartconfig.exceptions.ResolutionError(message, keypath)
    for message_config in element_config.get("no_primary_activities_messages", []):
        messages[message_config["week"]] = message_config["message"]

    return messages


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
            _week_order_problem(week_order), ("week_order",)
        )


# schedule element =====================================================================


class Schedule(Element):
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

            week_order : str
                "this_week_first" or "chronological": the order of *weeks*
            weeks : list[Week]
                A list of Week objects, one for each topic in the config's `week_topics`
                field, in *week_order*
            this_week : Week | None
                The Week object corresponding to the current date, if any.
            topics : dict[int, str]
                A mapping from week numbers to topics.
            primary_activities : dict[int | None, list[Activity]]
                A mapping from week numbers to the primary activities for that week.
            secondary_activities : dict[int | None, list[Activity]]
                A mapping from week numbers to the secondary activities for that week.
            no_primary_activities_messages : dict[int, str | None]
                A mapping from week numbers to the message shown when the week has no
                primary activities (None for no message).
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

        _warn_about_what_is_in_no_week(
            config_dict,
            weeks,
            [primary_activities, secondary_activities],
            self.context.current_time.date(),
            self._first_week_start(),
            self._first_week_number(),
        )

        no_primary_activities_messages = make_no_primary_activities_messages(
            config_dict,
            weeks,
            primary_activities[None],
            self.context.current_time.date(),
        )

        tvars.update(
            {
                "week_order": config_dict.get("week_order", "this_week_first"),
                "weeks": weeks,
                "this_week": this_week,
                "topics": topics,
                "primary_activities": primary_activities,
                "secondary_activities": secondary_activities,
                "no_primary_activities_messages": no_primary_activities_messages,
                "announcements": announcements,
                "events": events,
            }
        )

        return tvars
