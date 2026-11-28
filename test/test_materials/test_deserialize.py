import datetime
import json
import pathlib

import automata.materials


def test_serialize_deserialize_universe_roundtrip():
    # given
    collection = automata.materials.Collection(
        publication_schema=automata.materials.PublicationSchema(
            required_artifacts=["foo", "bar"]
        ),
        publications={},
    )

    collection.publications["01-intro"] = automata.materials.Publication(
        metadata={
            "name": "testing",
            "due": datetime.datetime(2020, 2, 28, 23, 59, 0),
            "released": datetime.date(2020, 2, 28),
        },
        artifacts={"homework": automata.materials.ExportedArtifact("foo/bar")},
    )

    original = automata.materials.Universe({"homeworks": collection})

    # when
    s = automata.materials.serialize(original)
    result = automata.materials.deserialize(s)

    # then
    assert original == result


def test_serialize_deserialize_built_publication_roundtrip():
    # given
    publication = automata.materials.Publication(
        metadata={
            "name": "testing",
            "due": datetime.datetime(2020, 2, 28, 23, 59, 0),
            "released": datetime.date(2020, 2, 28),
        },
        artifacts={
            "homework": automata.materials.BuiltArtifact(
                workdir=pathlib.Path.cwd(), path="foo/bar"
            )
        },
    )

    # when
    s = automata.materials.serialize(publication)
    result = automata.materials.deserialize(s)

    # then
    assert publication == result


# misc.
# --------------------------------------------------------------------------------------


def test_collection_as_dict():
    # given
    collection = automata.materials.Collection(
        publication_schema=automata.materials.PublicationSchema(
            required_artifacts=["foo", "bar"]
        ),
        publications={},
    )

    collection.publications["01-intro"] = automata.materials.Publication(
        metadata={"name": "testing"},
        artifacts={
            "homework": automata.materials.UnbuiltArtifact(
                workdir=pathlib.Path.cwd(),
                path="homework.pdf",
                recipe="make",
                release_time=None,
            ),
        },
    )

    # when
    d = collection._deep_asdict()

    # then
    assert d["publication_schema"]["required_artifacts"] == ["foo", "bar"]
    assert (
        d["publications"]["01-intro"]["artifacts"]["homework"]["path"] == "homework.pdf"
    )


def test_serialize_deserialize_unbuilt_publication_roundtrip():
    """Test publications with UnbuiltArtifacts can be serialized and deserialized."""
    # given
    publication = automata.materials.Publication(
        metadata={
            "name": "testing",
            "due": datetime.datetime(2020, 2, 28, 23, 59, 0),
        },
        artifacts={
            "homework": automata.materials.UnbuiltArtifact(
                workdir=pathlib.Path.cwd(),
                path="homework.pdf",
                recipe="make homework",
                release_time=datetime.datetime(2020, 2, 28, 12, 0, 0),
            )
        },
    )

    # when
    s = automata.materials.serialize(publication)
    result = automata.materials.deserialize(s)

    # then
    assert publication == result
    assert isinstance(result.artifacts["homework"], automata.materials.UnbuiltArtifact)


def test_serialize_deserialize_artifact_directly():
    """Test that artifacts can be serialized and deserialized directly (not wrapped)."""
    # given
    artifact = automata.materials.BuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="homework.pdf",
        returncode=0,
        stdout="build output",
        stderr="",
    )

    # when
    s = automata.materials.serialize(artifact)
    result = automata.materials.deserialize(s)

    # then
    assert artifact == result
    assert isinstance(result, automata.materials.BuiltArtifact)


def test_serialize_deserialize_collection_directly():
    """Test that collections can be serialized and deserialized directly."""
    # given
    collection = automata.materials.Collection(
        publication_schema=automata.materials.PublicationSchema(
            required_artifacts=["homework.pdf"],
        ),
        publications={
            "01-intro": automata.materials.Publication(
                metadata={"name": "Intro"},
                artifacts={
                    "homework.pdf": automata.materials.ExportedArtifact(
                        path="homework.pdf"
                    )
                },
            )
        },
    )

    # when
    s = automata.materials.serialize(collection)
    result = automata.materials.deserialize(s)

    # then
    assert collection == result
    assert isinstance(result, automata.materials.Collection)


def test_only_the_date_formats_serialize_writes_become_dates():
    import datetime

    import automata.materials

    metadata = {
        "due": datetime.datetime(2025, 1, 1, 23, 59),
        "day": datetime.date(2025, 1, 1),
        "precise": datetime.datetime(2025, 1, 1, 23, 59, 0, 500),
        # strings Python's fromisoformat would also read as dates
        "code": "20250101",
        "week": "2025-W40",
        "iso": "2025-10-01T12:00:00",
        "compact": "2025-01-01T235900",
    }
    publication = automata.materials.Publication(metadata=metadata, artifacts={})

    result = automata.materials.deserialize(automata.materials.serialize(publication))

    assert result.metadata == metadata


def test_deserializing_a_collection_gives_no_templates():
    # templates are not written to materials.json, and a file written before
    # they were left out may still contain them
    collection = automata.materials.Collection(
        publication_schema=automata.materials.PublicationSchema(
            required_artifacts=[],
        ),
        publications={},
    )
    dct = json.loads(automata.materials.serialize(collection))
    dct["templates"] = {"title": "Homework"}

    result = automata.materials.deserialize(json.dumps(dct))

    assert isinstance(result, automata.materials.Collection)
    assert result.templates is None


# dates are tagged =====================================================================


def _roundtrip(metadata):
    publication = automata.materials.Publication(
        metadata=metadata,
        artifacts={"hw.pdf": automata.materials.ExportedArtifact("x/hw.pdf")},
    )
    universe = automata.materials.Universe(
        {
            "c": automata.materials.Collection(
                automata.materials.PublicationSchema(required_artifacts=[]),
                {"p": publication},
            )
        }
    )
    result = automata.materials.deserialize(automata.materials.serialize(universe))
    return result.collections["c"].publications["p"].metadata


def test_serialize_round_trip_keeps_dates_in_a_list():
    metadata = {"dates": [datetime.date(2026, 1, 5), datetime.date(2026, 1, 7)]}
    assert _roundtrip(metadata) == metadata


def test_serialize_round_trip_keeps_dates_nested_anywhere():
    pacific = datetime.timezone(datetime.timedelta(hours=-8))
    metadata = {
        "exams": [
            {"on": datetime.date(2026, 2, 3), "at": [datetime.datetime(2026, 2, 3, 9)]}
        ],
        "aware": datetime.datetime(2026, 1, 5, 23, 59, tzinfo=pacific),
    }
    assert _roundtrip(metadata) == metadata


def test_serialize_round_trip_keeps_a_date_like_string():
    metadata = {"room": "2026-01-05", "when": "2026-01-05 10:00:00"}
    assert _roundtrip(metadata) == metadata


def test_serialize_tags_dates_and_datetimes():
    publication = automata.materials.Publication(
        metadata={
            "day": datetime.date(2026, 1, 5),
            "due": datetime.datetime(2026, 1, 5, 23, 59),
        },
        artifacts={},
    )

    written = json.loads(automata.materials.serialize(publication))

    assert written["metadata"] == {
        "day": {"__date__": "2026-01-05"},
        "due": {"__datetime__": "2026-01-05T23:59:00"},
    }
