"""The messages users see for template fields and undefined names, end to end.

Each test writes a project (automata.yaml, collection.yaml, publication.yaml or
a page) and checks the whole message, with its file and line.
"""

from pathlib import Path

import pytest

from automata import Automata
from automata.exceptions import Error

# 12 lines, so that website.elements (or anything else added) starts on line 13
_HEAD = """\
course:
  name: Test
  title: Test Course
  term: Fall 2025
  first_week_start: 2025-01-06
  timezone: America/Los_Angeles
website:
  theme:
    use: default
    config: {short_title: T, long_title: Test, rebuild_tailwind: false}
  content_directory: content
  build_directory: _build
"""

_COLLECTION = "publication_schema:\n  required_artifacts: []\n"
_PUBLICATION = "metadata:\n  number: 1\n  due: 2025-01-10\nartifacts: {}\n"

# the names a template in an element's configuration can use, besides its own
_RENDER_NAMES = (
    "materials, url_for, elements, current_time, vars, course, base_path, "
    "frontmatter, theme, extensions"
)


def _project(
    tmp_path: Path,
    config: str = "",
    collection: str = _COLLECTION,
    publication: str = _PUBLICATION,
    page: str = "# Home",
) -> Path:
    """A project with automata.yaml (*config* after the course and website),
    one collection, hw, with one publication, 01, and a home page."""
    project = tmp_path / "project"
    (project / "content").mkdir(parents=True)
    (project / "automata.yaml").write_text(_HEAD + config)
    (project / "content" / "index.md").write_text(page)
    (project / "hw" / "01").mkdir(parents=True)
    (project / "hw" / "collection.yaml").write_text(collection)
    (project / "hw" / "01" / "publication.yaml").write_text(publication)
    return project


def _message(action) -> str:
    with pytest.raises(Error) as excinfo:
        action()
    return str(excinfo.value)


# a template-only field written without !template ======================================


def test_a_template_only_scalar_without_template_says_how_to_write_it(tmp_path):
    project = _project(
        tmp_path,
        "  elements:\n"
        "    listing:\n"
        "      collection: hw\n"
        "      columns:\n"
        "        - heading: N\n"
        '          cell_content: "Homework ${ vars | length }"\n',
    )

    message = _message(lambda: Automata(project))

    assert message == (
        f"{project / 'automata.yaml'}:18: website.elements.listing.columns.0."
        "cell_content: This value is a template: it is filled in later, and can "
        f"use publication, {_RENDER_NAMES}. Write it as\n"
        '    cell_content: !template "Homework ${ vars | length }"'
    )


def test_a_calendar_label_without_template_says_how_to_write_it(tmp_path):
    project = _project(
        tmp_path,
        "calendar:\n  collections:\n    hw:\n      dates:\n        due: HW due\n",
    )

    message = _message(lambda: Automata(project))

    assert message == (
        f"{project / 'automata.yaml'}:17: calendar.collections.hw.dates.due: "
        "This value is a template: it is filled in later, and can use "
        "publication, vars, course. Write it as\n"
        '    due: !template "HW due"'
    )


def test_a_collection_template_without_template_says_how_to_write_it(tmp_path):
    project = _project(
        tmp_path, collection=_COLLECTION + "templates:\n  recipe: make\n"
    )

    message = _message(lambda: Automata(project).discover())

    assert message == (
        f"{project / 'hw' / 'collection.yaml'}:4: templates.recipe: This value is "
        "a template: it is copied wherever a publication says !use. Write it as\n"
        '    recipe: !template "make"'
    )


def test_a_mapping_template_without_template_says_where_to_add_it(tmp_path):
    project = _project(
        tmp_path, collection=_COLLECTION + "templates:\n  meta:\n    number: 1\n"
    )

    message = _message(lambda: Automata(project).discover())

    assert message == (
        f"{project / 'hw' / 'collection.yaml'}:4: templates.meta: This value is "
        "a template: it is copied wherever a publication says !use. Add !template "
        "after the key:\n"
        "    meta: !template"
    )


def test_a_list_template_without_template_says_where_to_add_it(tmp_path):
    project = _project(
        tmp_path, collection=_COLLECTION + "templates:\n  steps:\n    - make\n"
    )

    message = _message(lambda: Automata(project).discover())

    assert message == (
        f"{project / 'hw' / 'collection.yaml'}:4: templates.steps: This value is "
        "a template: it is copied wherever a publication says !use. Add !template "
        "after the key:\n"
        "    steps: !template"
    )


def test_a_template_only_field_passed_from_a_page_says_how_to_write_it(tmp_path):
    project = _project(
        tmp_path,
        page='${ elements.listing({"collection": "hw", "columns": '
        '[{"heading": "N", "cell_content": "x"}]}) }',
    )

    message = _message(lambda: Automata(project).build())

    assert message == (
        f"{project / 'content' / 'index.md'}:1: the configuration passed to "
        "elements.listing: columns.0.cell_content: This value is a template: it "
        f"is filled in later, and can use publication, {_RENDER_NAMES}. Write it "
        'as {"__template__": "x"}.'
    )


def test_a_for_each_publication_without_template_says_where_to_add_it(tmp_path):
    project = _project(
        tmp_path,
        "  elements:\n"
        "    schedule:\n"
        "      week_topics: [One]\n"
        "      primary_activity_collections:\n"
        "        - collection: hw\n"
        "          for_each_publication:\n"
        "            start_displaying_on: 2025-01-06\n"
        '            title: "HW ${ publication.metadata.number }"\n'
        "            resources: []\n"
        "      secondary_activity_collections: []\n",
    )

    message = _message(lambda: Automata(project))

    assert message == (
        f"{project / 'automata.yaml'}:18: website.elements.schedule."
        "primary_activity_collections.0.for_each_publication: This value is a "
        f"template: it is filled in later, and can use publication, {_RENDER_NAMES}. "
        "Add !template after the key:\n"
        "    for_each_publication: !template"
    )


def test_extra_activities_without_template_say_where_to_add_it(tmp_path):
    project = _project(
        tmp_path,
        "  elements:\n"
        "    schedule:\n"
        "      week_topics: [One]\n"
        "      primary_activity_collections: []\n"
        "      secondary_activity_collections: []\n"
        "      extra_primary_activities:\n"
        "        - title: Review\n"
        "          start_displaying_on: 2025-01-08\n"
        "          resources: []\n",
    )

    message = _message(lambda: Automata(project))

    assert message == (
        f"{project / 'automata.yaml'}:18: website.elements.schedule."
        "extra_primary_activities: This value is a template: it is filled in "
        f"later, and can use {_RENDER_NAMES}. Add !template after the key:\n"
        "    extra_primary_activities: !template"
    )


# !template on a field that takes none =================================================


def test_template_on_a_plain_field_says_to_remove_it(tmp_path):
    project = _project(
        tmp_path,
        '  elements:\n    button:\n      label: Go\n      url: !template "go.html"\n',
    )

    message = _message(lambda: Automata(project))

    assert message == (
        f"{project / 'automata.yaml'}:16: website.elements.button.url: This value "
        "is not a template: it is read when this file is read. Remove !template."
    )


def test_template_in_publication_yaml_says_to_remove_it(tmp_path):
    project = _project(
        tmp_path,
        collection=_COLLECTION
        + "  metadata_schema:\n    required_keys:\n      number: {type: integer}\n",
        publication="metadata:\n  number: !template 1\nartifacts: {}\n",
    )

    message = _message(lambda: Automata(project).discover())

    assert message == (
        f"{project / 'hw' / '01' / 'publication.yaml'}:2: metadata.number: This "
        "value is not a template: it is read when this file is read. Remove "
        "!template."
    )


def test_template_on_a_plain_field_passed_from_a_page_says_to_remove_it(tmp_path):
    project = _project(
        tmp_path,
        page='${ elements.button({"label": {"__template__": "Go"}, "url": "u"}) }',
    )

    message = _message(lambda: Automata(project).build())

    assert message == (
        f"{project / 'content' / 'index.md'}:1: the configuration passed to "
        "elements.button: label: This value is not a template: it is read when "
        'the element is called. Remove the {"__template__": ...} around it.'
    )


# !template inside a collection template ===============================================


def test_template_inside_a_template_names_the_enclosing_one(tmp_path):
    # (also: a keypath inside a mapping written with !template has its line)
    project = _project(
        tmp_path,
        collection=_COLLECTION
        + "templates:\n  meta: !template\n    number: 1\n"
        + '    title: !template "HW"\n',
    )

    message = _message(lambda: Automata(project).discover())

    assert message == (
        f"{project / 'hw' / 'collection.yaml'}:6: templates.meta.title: This "
        '!template is inside the template at "templates.meta" (line 4), which is '
        "already filled in later as a whole. Remove this !template."
    )


def test_template_on_a_field_inside_for_each_publication_says_to_remove_it(
    tmp_path,
):
    project = _project(
        tmp_path,
        "  elements:\n"
        "    schedule:\n"
        "      week_topics: [One]\n"
        "      primary_activity_collections:\n"
        "        - collection: hw\n"
        "          for_each_publication: !template\n"
        "            start_displaying_on: 2025-01-06\n"
        '            title: !template "HW ${ publication.metadata.number }"\n'
        "            resources: []\n"
        "      secondary_activity_collections: []\n",
    )

    message = _message(lambda: Automata(project))

    assert message == (
        f"{project / 'automata.yaml'}:20: website.elements.schedule."
        "primary_activity_collections.0.for_each_publication.title: This "
        '!template is inside the template at "website.elements.schedule.'
        'primary_activity_collections.0.for_each_publication" (line 18), which is '
        "already filled in later as a whole. Remove this !template."
    )


# an undefined name when the file is read ==============================================


def test_a_template_name_in_a_plain_element_value_says_it_is_read_now(tmp_path):
    # given: an announcement, which isn't a template, using url_for
    project = _project(
        tmp_path,
        "  elements:\n"
        "    schedule:\n"
        "      week_topics: [One]\n"
        "      primary_activity_collections: []\n"
        "      secondary_activity_collections: []\n"
        "      announcements:\n"
        "        - week: 1\n"
        "          content: \"See ${ url_for('syllabus.html') }\"\n",
    )

    message = _message(lambda: Automata(project))

    # then: no !template is suggested, since the field can't be one
    assert message == (
        f"{project / 'automata.yaml'}:20: website.elements.schedule.announcements."
        "0.content: 'url_for' is only available in a template, which is filled in "
        "later. This value is read when this file is read."
    )


def test_the_materials_in_a_plain_element_value_says_it_is_read_now(tmp_path):
    project = _project(
        tmp_path,
        "  elements:\n"
        "    listing:\n"
        "      collection: hw\n"
        "      columns:\n"
        '        - heading: "${ materials.collections | length }"\n'
        '          cell_content: !template "${ publication.metadata.number }"\n',
    )

    message = _message(lambda: Automata(project))

    assert message == (
        f"{project / 'automata.yaml'}:17: website.elements.listing.columns.0."
        "heading: 'materials' is only available in a template, which is filled in "
        "later. This value is read when this file is read."
    )


def test_an_undefined_name_in_a_plain_element_value_is_undefined(tmp_path):
    project = _project(
        tmp_path,
        '  elements:\n    button:\n      label: Go\n      url: "${ qqq }"\n',
    )

    message = _message(lambda: Automata(project))

    assert message.startswith(
        f"{project / 'automata.yaml'}:16: website.elements.button.url: 'qqq' is "
        "undefined. Names available here: "
    )
    assert "!template" not in message


def test_an_undefined_name_outside_the_elements_is_undefined(tmp_path):
    # given: a name nothing defines, in vars
    project = _project(tmp_path, 'vars:\n  title: "${ publication.title }"\n')

    message = _message(lambda: Automata(project))

    # then: smartconfig's reason, without a suggestion of !template (nothing
    # evaluates a template in vars)
    assert message.startswith(
        f"{project / 'automata.yaml'}:14: vars.title: 'publication' is undefined. "
        "Names available here: "
    )
    assert "!template" not in message


def test_a_close_name_in_the_elements_is_a_typo(tmp_path):
    project = _project(
        tmp_path,
        "  elements:\n"
        "    button:\n"
        "      label: Go\n"
        '      url: "${ vrs.go }"\n'
        "vars:\n  go: go.html\n",
    )

    message = _message(lambda: Automata(project))

    assert message == (
        f"{project / 'automata.yaml'}:16: website.elements.button.url: 'vrs' is "
        'undefined. Did you mean "vars"?'
    )


def test_the_materials_outside_the_elements_are_undefined(tmp_path):
    project = _project(tmp_path, 'vars:\n  n: "${ materials.collections }"\n')

    message = _message(lambda: Automata(project))

    assert message.startswith(
        f"{project / 'automata.yaml'}:14: vars.n: 'materials' is undefined."
    )


# the forms of materials that are gone =================================================


def test_materials_in_automata_yaml_is_an_unknown_key(tmp_path):
    project = _project(
        tmp_path,
        "materials:\n"
        "  exams:\n"
        "    schema: {required_artifacts: []}\n"
        "    publications: {}\n",
    )

    message = _message(lambda: Automata(project))

    assert message == (
        f"{project / 'automata.yaml'}:13: materials: Dictionary contains "
        'unexpected extra key "materials".'
    )


def test_publications_in_collection_yaml_is_an_unknown_key(tmp_path):
    project = _project(
        tmp_path,
        collection=_COLLECTION + "publications:\n  02:\n    metadata: {}\n",
    )

    message = _message(lambda: Automata(project).discover())

    assert message == (
        f"{project / 'hw' / 'collection.yaml'}:3: publications: Dictionary "
        'contains unexpected extra key "publications".'
    )


def test_publications_in_a_collection_with_no_publication_files(tmp_path):
    project = _project(
        tmp_path,
        collection=_COLLECTION + "publications:\n  02:\n    metadata: {}\n",
    )
    (project / "hw" / "01" / "publication.yaml").unlink()

    message = _message(lambda: Automata(project).discover())

    assert message == (
        f"{project / 'hw' / 'collection.yaml'}:3: publications: Dictionary "
        'contains unexpected extra key "publications".'
    )


def test_previous_in_an_unordered_collection_is_explained(tmp_path):
    project = _project(
        tmp_path,
        publication='metadata:\n  n: "${ previous.metadata.number }"\nartifacts: {}\n',
    )

    message = _message(lambda: Automata(project).discover())

    assert message == (
        f"{project / 'hw' / '01' / 'publication.yaml'}:2: metadata.n: 'previous' "
        "is undefined: only publications in an ordered collection (with "
        "is_ordered: true in its schema) have a previous one, and the first of "
        "them has none."
    )


def test_an_undefined_name_in_a_used_template_names_the_template(tmp_path):
    project = _project(
        tmp_path,
        collection=_COLLECTION
        + 'templates:\n  meta: !template\n    title: "${ numbr }"\n',
        publication="metadata: !use templates.meta\nartifacts: {}\n",
    )

    message = _message(lambda: Automata(project).discover())

    assert message == (
        f"{project / 'hw' / '01' / 'publication.yaml'}:1: metadata.title: 'numbr' "
        "is undefined. (It is in templates.meta, which is copied here with !use.)"
    )


# an undefined name when a template is filled in =======================================


def test_an_undefined_name_in_a_schedule_template(tmp_path):
    project = _project(
        tmp_path,
        "  elements:\n"
        "    schedule:\n"
        "      week_topics: [One]\n"
        "      primary_activity_collections:\n"
        "        - collection: hw\n"
        "          for_each_publication: !template\n"
        "            start_displaying_on: 2025-01-06\n"
        '            title: "HW ${ publicaton.metadata.number }"\n'
        "            resources: []\n"
        "      secondary_activity_collections: []\n",
        page="${ elements.schedule() }",
    )

    message = _message(lambda: Automata(project).build())

    assert message == (
        f"{project / 'content' / 'index.md'}:1: {project / 'automata.yaml'}:20: "
        "website.elements.schedule.primary_activity_collections.0."
        "for_each_publication.title: 'publicaton' is undefined. Did you mean "
        '"publication"? (for publication "01")'
    )


def test_an_undefined_name_in_a_for_each_link_template(tmp_path):
    project = _project(
        tmp_path,
        "  elements:\n"
        "    schedule:\n"
        "      week_topics: [One]\n"
        "      primary_activity_collections:\n"
        "        - collection: hw\n"
        "          for_each_publication: !template\n"
        "            start_displaying_on: 2025-01-06\n"
        "            title: HW\n"
        "            resources:\n"
        "              - type: metadata_links\n"
        "                metadata_key_for_links: links\n"
        "                for_each_link:\n"
        '                  text: !template "${ lnk.title }"\n'
        '                  url: !template "${ link.url }"\n'
        "      secondary_activity_collections: []\n",
        publication="metadata:\n  number: 1\n  links:\n    - {title: A, url: a}\n"
        "artifacts: {}\n",
        page="${ elements.schedule() }",
    )

    message = _message(lambda: Automata(project).build())

    assert message == (
        f"{project / 'content' / 'index.md'}:1: {project / 'automata.yaml'}:25: "
        "website.elements.schedule.primary_activity_collections.0."
        "for_each_publication.resources.0.for_each_link.text: 'lnk' is undefined. "
        'Did you mean "link"? (for publication "01")'
    )


def test_a_value_that_does_not_convert_in_a_schedule_template(tmp_path):
    project = _project(
        tmp_path,
        "  elements:\n"
        "    schedule:\n"
        "      week_topics: [One]\n"
        "      primary_activity_collections:\n"
        "        - collection: hw\n"
        "          for_each_publication: !template\n"
        '            start_displaying_on: "${ publication.metadata.number }"\n'
        "            title: HW\n"
        "            resources: []\n"
        "      secondary_activity_collections: []\n",
        page="${ elements.schedule() }",
    )

    message = _message(lambda: Automata(project).build())

    assert message.startswith(
        f"{project / 'content' / 'index.md'}:1: {project / 'automata.yaml'}:19: "
        "website.elements.schedule.primary_activity_collections.0."
        'for_each_publication.start_displaying_on: Cannot read "1" as a date'
    )
    assert message.endswith('(for publication "01")')


def test_an_undefined_name_in_a_listing_template(tmp_path):
    project = _project(
        tmp_path,
        "  elements:\n"
        "    listing:\n"
        "      collection: hw\n"
        "      columns:\n"
        "        - heading: N\n"
        '          cell_content: !template "${ publicaton.metadata.number }"\n',
        page="${ elements.listing() }",
    )

    message = _message(lambda: Automata(project).build())

    assert message == (
        f"{project / 'content' / 'index.md'}:1: {project / 'automata.yaml'}:18: "
        'website.elements.listing.columns.0.cell_content: Listing of "hw", '
        'column "N", publication "01": \'publicaton\' is undefined. Did you mean '
        '"publication"?'
    )


def test_an_undefined_name_in_a_calendar_label(tmp_path):
    project = _project(
        tmp_path,
        "calendar:\n  collections:\n    hw:\n      dates:\n"
        '        due: !template "HW ${ publicaton.metadata.number }"\n',
    )

    message = _message(lambda: Automata(project).calendar())

    assert message == (
        f"{project / 'automata.yaml'}:17: calendar.collections.hw.dates.due: "
        "'publicaton' is undefined. Did you mean \"publication\"? (for "
        'publication "01")'
    )
