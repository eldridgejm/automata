import types
from pathlib import Path

import pytest

from automata.exceptions import Error
from automata.extensions import (
    EXTENSIONS_GROUP,
    THEMES_GROUP,
    Extension,
    WebsiteInputs,
    apply_extension,
    apply_extensions,
    extension_from_entry_point,
    website_inputs,
)
from automata.hooks import RenderHooks, RenderPostHookArgs


def _make_extension(**kwargs):
    defaults = dict(name="test", hooks={})
    defaults.update(kwargs)
    return Extension(**defaults)


class _FakeEntryPoint:
    """An installed entry point, as far as extension_from_entry_point cares."""

    def __init__(self, group, name, **module_attrs):
        self.group = group
        self.name = name
        self._module = types.SimpleNamespace(**module_attrs)

    def load(self):
        return self._module


def _factory(name, schema=None):
    """Return a make_extension factory that records the config it was given."""

    def make_extension(config):
        return Extension(name=name, hooks={}, config=config, schema=schema)

    return make_extension


_TITLE_SCHEMA = {
    "type": "dict",
    "required_keys": {"title": {"type": "string"}},
    "optional_keys": {"subtitle": {"type": "string", "default": "none"}},
}


# Extension dataclass ==================================================================


def test_extension_has_name_and_hooks():
    ext = Extension(name="my-ext", hooks={"on_render_post": lambda args: None})
    assert ext.name == "my-ext"
    assert "on_render_post" in ext.hooks


def test_extension_defaults():
    ext = Extension(name="test")
    assert ext.hooks == {}
    assert ext.templates == {}
    assert ext.static_files == {}
    assert ext.elements == {}
    assert ext.pages == {}
    assert ext.publishers == {}
    assert ext.config == {}
    assert ext.schema is None
    assert ext.commands == {}


def test_extension_has_no_dependencies():
    # a theme lists the elements it uses (e.g. automata.builtin.elements)
    assert not hasattr(Extension(name="test"), "dependencies")


# apply_extension() ====================================================================


def test_apply_extension_registers_hooks_on_hooks_instance():
    call_log = []

    def my_post(args: RenderPostHookArgs) -> None:
        call_log.append(args.build_directory)

    ext = _make_extension(hooks={"on_render_post": my_post})
    hooks = RenderHooks()
    apply_extension(ext, hooks)

    hooks.on_render_post(RenderPostHookArgs(build_directory=Path("_build")))
    assert call_log == [Path("_build")]


def test_apply_extension_priority_controls_execution_order():
    call_log = []

    ext_a = _make_extension(
        name="a", hooks={"on_render_post": lambda args: call_log.append("a")}
    )
    ext_b = _make_extension(
        name="b", hooks={"on_render_post": lambda args: call_log.append("b")}
    )

    hooks = RenderHooks()
    apply_extension(ext_a, hooks, priority=10)
    apply_extension(ext_b, hooks, priority=0)

    hooks.on_render_post(RenderPostHookArgs(build_directory=Path("_build")))
    assert call_log == ["b", "a"]


def test_apply_extension_raises_on_unknown_hook_name():
    ext = _make_extension(name="tools", hooks={"on_rendr_post": lambda x: x})
    hooks = RenderHooks()

    with pytest.raises(Error) as excinfo:
        apply_extension(ext, hooks)

    message = str(excinfo.value)
    assert 'Extension "tools" registers unknown hook "on_rendr_post"' in message
    assert "on_render_post" in message  # lists the known hooks


def test_there_is_no_on_render_collect_hook():
    # extensions contribute templates, static files, elements and pages as
    # fields instead
    ext = _make_extension(name="old", hooks={"on_render_collect": lambda x: x})

    with pytest.raises(Error, match='unknown hook "on_render_collect"'):
        apply_extension(ext, RenderHooks())


def test_apply_extensions_registers_each_extensions_hooks_in_order():
    calls = []
    a = _make_extension(name="a", hooks={"on_render_post": lambda _: calls.append("a")})
    b = _make_extension(name="b", hooks={"on_render_post": lambda _: calls.append("b")})

    hooks = RenderHooks()
    apply_extensions([a, b], hooks)
    hooks.on_render_post(RenderPostHookArgs(build_directory=Path("_build")))

    assert calls == ["a", "b"]


# website_inputs() =====================================================================


class _Element:
    """Stands in for an element class: website_inputs only passes it on."""


class _OtherElement:
    """Stands in for another element class."""


def test_website_inputs_of_no_extensions_is_empty():
    assert website_inputs([]) == WebsiteInputs()


def test_website_inputs_gathers_every_kind_of_contribution():
    ext = _make_extension(
        templates={"page.html": "<html>"},
        static_files={"style.css": "body {}"},
        elements={"thing": _Element},
        pages={"extra.md": "# Extra"},
    )

    assert website_inputs([ext]) == WebsiteInputs(
        templates={"page.html": "<html>"},
        static_files={"style.css": "body {}"},
        elements={"thing": _Element},
        pages={"extra.md": "# Extra"},
    )


def test_later_extension_overrides_templates():
    base = _make_extension(name="base", templates={"page.html": "<base>"})
    override = _make_extension(name="override", templates={"page.html": "<override>"})

    assert website_inputs([base, override]).templates == {"page.html": "<override>"}
    assert website_inputs([override, base]).templates == {"page.html": "<base>"}


def test_later_extension_overrides_static_files_elements_and_pages():
    base = _make_extension(
        name="base",
        static_files={"style.css": "base"},
        elements={"thing": _Element},
        pages={"extra.md": "base"},
    )
    override = _make_extension(
        name="override",
        static_files={"style.css": "override"},
        elements={"thing": _OtherElement},
        pages={"extra.md": "override"},
    )

    inputs = website_inputs([base, override])

    assert inputs.static_files == {"style.css": "override"}
    assert inputs.elements == {"thing": _OtherElement}
    assert inputs.pages == {"extra.md": "override"}


def test_extensions_accumulate_different_keys():
    theme = _make_extension(
        name="theme",
        templates={"page.html": "<html>", "parts/head.html": "<head>"},
        static_files={"style.css": "body {}"},
    )
    plugin = _make_extension(
        name="plugin",
        templates={"parts/head.html": "<my head>"},
        pages={"extra.md": "# Extra"},
    )

    inputs = website_inputs([theme, plugin])

    assert inputs.templates == {"page.html": "<html>", "parts/head.html": "<my head>"}
    assert inputs.static_files == {"style.css": "body {}"}
    assert inputs.pages == {"extra.md": "# Extra"}


def test_website_inputs_does_not_change_the_extensions():
    theme = _make_extension(name="theme", templates={"page.html": "<theme>"})
    plugin = _make_extension(name="plugin", templates={"page.html": "<plugin>"})

    website_inputs([theme, plugin])

    assert theme.templates == {"page.html": "<theme>"}


# extension_from_entry_point() =========================================================


def test_extension_from_entry_point_raises_helpful_error_on_unknown_name():
    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("schedule")

    assert 'Unknown extension "schedule"' in str(excinfo.value)


def test_extension_from_entry_point_raises_helpful_error_on_unknown_theme():
    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("dark", group=THEMES_GROUP)

    message = str(excinfo.value)
    assert 'Unknown theme "dark"' in message
    assert "default" in message


def test_extension_from_entry_point_hints_when_theme_is_used_as_extension():
    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("default", group=EXTENSIONS_GROUP)

    assert "website.theme" in str(excinfo.value)


def test_extension_from_entry_point_hints_when_extension_is_used_as_theme():
    eps = [
        _FakeEntryPoint(
            EXTENSIONS_GROUP, "my-ext", extension=_make_extension(name="my-ext")
        )
    ]

    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("my-ext", group=THEMES_GROUP, entry_points=eps)

    assert "extensions" in str(excinfo.value)


def test_extension_from_entry_point_calls_factory_with_validated_config():
    eps = [
        _FakeEntryPoint(
            EXTENSIONS_GROUP,
            "my-ext",
            schema=_TITLE_SCHEMA,
            make_extension=_factory("my-ext"),
        )
    ]

    ext = extension_from_entry_point(
        "my-ext", config={"title": "Hello"}, entry_points=eps
    )

    assert ext.config == {"title": "Hello", "subtitle": "none"}


def test_extension_from_entry_point_factory_builds_independent_extensions():
    eps = [
        _FakeEntryPoint(
            EXTENSIONS_GROUP,
            "my-ext",
            schema=_TITLE_SCHEMA,
            make_extension=_factory("my-ext"),
        )
    ]

    first = extension_from_entry_point(
        "my-ext", config={"title": "First"}, entry_points=eps
    )
    second = extension_from_entry_point(
        "my-ext", config={"title": "Second"}, entry_points=eps
    )

    assert first is not second
    assert first.config["title"] == "First"
    assert second.config["title"] == "Second"


def test_extension_from_entry_point_applies_defaults_when_config_omitted():
    schema = {
        "type": "dict",
        "optional_keys": {"subtitle": {"type": "string", "default": "none"}},
    }
    eps = [
        _FakeEntryPoint(
            EXTENSIONS_GROUP, "my-ext", schema=schema, make_extension=_factory("my-ext")
        )
    ]

    ext = extension_from_entry_point("my-ext", entry_points=eps)

    assert ext.config == {"subtitle": "none"}


def test_extension_from_entry_point_raises_on_missing_required_config():
    eps = [
        _FakeEntryPoint(
            EXTENSIONS_GROUP,
            "my-ext",
            schema=_TITLE_SCHEMA,
            make_extension=_factory("my-ext"),
        )
    ]

    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("my-ext", entry_points=eps)

    # loaded on its own, not from automata.yaml, the error names the extension
    assert str(excinfo.value) == (
        'Invalid configuration for extension "my-ext": Cannot resolve keypath '
        '"title": Dictionary is missing required key "title".'
    )


def test_extension_from_entry_point_raises_on_invalid_config():
    eps = [
        _FakeEntryPoint(
            EXTENSIONS_GROUP,
            "my-ext",
            schema=_TITLE_SCHEMA,
            make_extension=_factory("my-ext"),
        )
    ]

    with pytest.raises(Error):
        extension_from_entry_point(
            "my-ext", config={"title": "Hi", "bogus": 1}, entry_points=eps
        )


def test_extension_from_entry_point_uses_plain_extension_attribute():
    plain = _make_extension(name="my-ext")
    eps = [_FakeEntryPoint(EXTENSIONS_GROUP, "my-ext", extension=plain)]

    ext = extension_from_entry_point("my-ext", entry_points=eps)

    assert ext.name == "my-ext"
    assert ext.config == {}


def test_extension_from_entry_point_raises_if_plain_extension_given_config():
    eps = [
        _FakeEntryPoint(
            EXTENSIONS_GROUP, "my-ext", extension=_make_extension(name="my-ext")
        )
    ]

    with pytest.raises(Error) as excinfo:
        extension_from_entry_point(
            "my-ext", config={"title": "Hello"}, entry_points=eps
        )

    assert "my-ext" in str(excinfo.value)


def test_extension_from_entry_point_raises_if_module_exports_no_extension():
    eps = [_FakeEntryPoint(EXTENSIONS_GROUP, "my-ext")]

    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("my-ext", entry_points=eps)

    message = str(excinfo.value)
    assert "make_extension" in message
    assert "extension" in message


def test_an_invalid_schema_in_an_installed_module_blames_the_module():
    eps = [
        _FakeEntryPoint(
            EXTENSIONS_GROUP,
            "my-ext",
            __file__="/site-packages/my_ext/__init__.py",
            schema={"type": "dict", "required_keys": {"size": {"type": "integr"}}},
            make_extension=_factory("my-ext"),
        )
    ]

    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("my-ext", config={"size": 3}, entry_points=eps)

    assert str(excinfo.value) == (
        "/site-packages/my_ext/__init__.py: schema.required_keys.size.type: "
        # smartconfig 0.6 lists the valid types
        "Invalid type: integr. Valid types: any, dict, list, template, boolean, "
        "date, datetime, float, integer, string. A type other than any, dict, "
        "list or template must be the name of a converter."
    )


def test_an_invalid_schema_in_a_module_without_a_file_names_the_extension():
    eps = [
        _FakeEntryPoint(
            EXTENSIONS_GROUP,
            "my-ext",
            schema={"type": "dict", "requried_keys": {}},
            make_extension=_factory("my-ext"),
        )
    ]

    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("my-ext", entry_points=eps)

    assert str(excinfo.value) == (
        'The module of extension "my-ext": schema.requried_keys: Unexpected key.'
    )


def test_a_schema_in_an_installed_module_without_make_extension_is_an_error():
    eps = [
        _FakeEntryPoint(
            EXTENSIONS_GROUP,
            "my-ext",
            schema=_TITLE_SCHEMA,
            extension=_make_extension(name="my-ext"),
        )
    ]

    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("my-ext", entry_points=eps)

    assert str(excinfo.value) == (
        'Extension "my-ext" defines a config schema but no make_extension(config), '
        "so the schema is never used. Export make_extension(config), or remove "
        "the schema."
    )


# public API ===========================================================================


def test_extensions_package_exports_the_public_api():
    import automata.extensions

    assert set(automata.extensions.__all__) == {
        "EXTENSIONS_GROUP",
        "THEMES_GROUP",
        "Extension",
        "WebsiteInputs",
        "apply_extension",
        "apply_extensions",
        "extension_from_directory",
        "extension_from_entry_point",
        "website_inputs",
    }
    for name in automata.extensions.__all__:
        assert getattr(automata.extensions, name) is not None


def test_website_does_not_reexport_extension_loaders():
    import automata.website

    assert not hasattr(automata.website, "extension_from_directory")
    assert not hasattr(automata.website, "extension_from_entry_point")


def test_docs_do_not_import_the_private_extension_module():
    from pathlib import Path

    docs = Path(__file__).parent.parent / "doc" / "source"
    offenders = [
        f"{path.relative_to(docs)}:{lineno}"
        for path in docs.rglob("*.rst")
        for lineno, line in enumerate(path.read_text().splitlines(), start=1)
        if "automata._extension" in line
    ]

    assert offenders == []


def test_extension_config_accepts_date_phrases():
    import datetime

    schema = {"type": "dict", "required_keys": {"start": {"type": "date"}}}
    eps = [
        _FakeEntryPoint(
            EXTENSIONS_GROUP, "my-ext", schema=schema, make_extension=_factory("my-ext")
        )
    ]

    ext = extension_from_entry_point(
        "my-ext", config={"start": "7 days after 2026-01-01"}, entry_points=eps
    )

    assert ext.config["start"] == datetime.date(2026, 1, 8)


def test_extension_from_entry_point_rejects_a_factory_returning_a_non_extension():
    eps = [
        _FakeEntryPoint(EXTENSIONS_GROUP, "my-ext", make_extension=lambda config: 42)
    ]

    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("my-ext", entry_points=eps)

    assert "did not return an Extension" in str(excinfo.value)


def test_extension_from_entry_point_rejects_an_extension_attribute_of_wrong_type():
    eps = [_FakeEntryPoint(EXTENSIONS_GROUP, "my-ext", extension="not an extension")]

    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("my-ext", entry_points=eps)

    assert "is not an Extension" in str(excinfo.value)


def test_extension_from_entry_point_reports_a_failing_factory():
    def make_extension(config):
        return config["missing"]

    eps = [_FakeEntryPoint(EXTENSIONS_GROUP, "my-ext", make_extension=make_extension)]

    with pytest.raises(Error) as excinfo:
        extension_from_entry_point("my-ext", entry_points=eps)

    message = str(excinfo.value)
    assert 'make_extension() of extension "my-ext" failed' in message
    assert "KeyError" in message
