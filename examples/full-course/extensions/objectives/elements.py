# extensions/objectives/elements.py
from automata.website import Element


class Objectives(Element):
    """A publication's learning objectives, as a list."""

    schema = {
        "type": "dict",
        "required_keys": {"publication": {"type": "string"}},
    }
    template = "elements/objectives.html"

    def template_vars(self, config):
        # the publication is in the collection of the extension's config
        collection = self.context.extensions["objectives"].config["collection"]
        publications = self.context.materials.collections[collection].publications
        publication = publications[config["publication"]]
        return {"objectives": publication.metadata.get("objectives", [])}
