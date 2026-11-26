from automata.website import TemplateElement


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
