"""The default theme's own elements."""

from automata.website import TemplateElement


class Button(TemplateElement):
    template = "elements/button.html"
    schema = {
        "type": "dict",
        "required_keys": {"label": {"type": "string"}, "url": {"type": "string"}},
    }


class DatePill(TemplateElement):
    template = "elements/date_pill.html"
    schema = {
        "type": "dict",
        "required_keys": {
            "date": {"type": "date"},
            "text_before": {"type": "string"},
            "text_after": {"type": "string"},
        },
        "optional_keys": {"text_class": {"type": "string", "default": "text-sm"}},
    }


# a single person
PERSON_SCHEMA = {
    "type": "dict",
    "required_keys": {"name": {"type": "string"}},
    "optional_keys": {
        "website": {"type": "string", "nullable": True, "default": None},
        "role": {"type": "string", "nullable": True, "default": None},
        "photo": {"type": "string", "nullable": True, "default": None},
        "about": {"type": "string", "nullable": True, "default": None},
    },
}

# a group of people
GROUP_SCHEMA = {
    "type": "dict",
    "required_keys": {
        "group": {"type": "string"},
        "members": {"type": "list", "element_schema": PERSON_SCHEMA},
    },
}


class People(TemplateElement):
    """Element that displays groups of people with photos and info."""

    template = "elements/people.html"
    schema = {"type": "list", "element_schema": GROUP_SCHEMA}


elements = {
    "date_pill": DatePill,
    "people": People,
    "button": Button,
}
