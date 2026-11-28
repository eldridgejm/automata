# extensions/objectives/extension.py
from automata.exceptions import Error
from automata.extensions import Extension

from .elements import Objectives  # sibling imports must be relative

schema = {
    "type": "dict",
    "optional_keys": {
        "collection": {"type": "string", "default": "homeworks"},
    },
}


def make_extension(config):
    def list_objectives(project, collection: str = config["collection"]):
        """List the learning objectives of a collection's publications."""
        materials = project.discover()
        for key, publication in materials.collections[collection].publications.items():
            for objective in publication.metadata.get("objectives", []):
                print(f"{key}: {objective}")

    def check(project, collection: str = config["collection"]):
        """Check that each publication has learning objectives."""
        materials = project.discover()
        publications = materials.collections[collection].publications
        missing = [
            key for key, p in publications.items() if not p.metadata.get("objectives")
        ]
        if missing:
            raise Error(f"No objectives in {', '.join(missing)}.")
        print("Every publication has objectives.")

    return Extension(
        name="objectives",
        elements={"objectives": Objectives},
        commands={"list": list_objectives, "check": check},
        help="Manage the learning objectives in publication.yaml files.",
        config=config,
        schema=schema,
    )
