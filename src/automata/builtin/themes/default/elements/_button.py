from automata.website import TemplateElement


class Button(TemplateElement):
    template = "elements/button.html"
    schema = {
        "type": "dict",
        "required_keys": {"label": {"type": "string"}, "url": {"type": "string"}},
    }
