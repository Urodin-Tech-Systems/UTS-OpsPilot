"""Template rendering/branding unit tests (MVP 3.3)."""

from __future__ import annotations

import pytest
from opspilot_api.email.provider import MESSAGE_CATEGORIES
from opspilot_api.email.templates import (
    DEFAULT_TEMPLATES,
    TemplateValidationError,
    default_template,
    render_email,
    sample_variables,
    substitute,
    validate_template,
)


def test_substitution_escapes_html_and_is_single_pass() -> None:
    assert substitute("Hi {{ name }}", {"name": "<script>"}, html_escape=True) == (
        "Hi &lt;script&gt;"
    )
    value = "{{ name }} <img onerror=x>"
    rendered = substitute("{{ value }}", {"value": value}, html_escape=True)
    assert "{{ name }}" in rendered
    assert "<img" not in rendered
    assert "&lt;img" in rendered


def test_url_variables_reject_unsafe_schemes() -> None:
    assert substitute(
        '<a href="{{ action_url }}">x</a>', {"action_url": "javascript:alert(1)"}
    ) == '<a href="">x</a>'
    assert substitute("{{ logo_url }}", {"logo_url": "data:text/html,x"}) == ""
    assert substitute(
        "{{ action_url }}", {"action_url": "https://app.example.com/path"}
    ) == "https://app.example.com/path"


def test_unknown_placeholders_render_empty() -> None:
    assert substitute("A{{ missing }}B", {}) == "AB"
    assert substitute("{{   spaced   }}", {"spaced": "ok"}) == "ok"


def test_render_wraps_with_branding_and_escapes_values() -> None:
    rendered = render_email(
        subject_template="Alert: {{ title }}",
        html_template="<p>{{ message }}</p>",
        text_template="{{ message }}",
        variables={"title": "Outage", "message": "<b>broken</b>", "organisation_name": "Acme"},
        branding={
            "brand_name": "Acme Ops",
            "primary_color": "#123456",
            "logo_url": "https://cdn.example.com/logo.png",
            "support_email": "support@example.com",
        },
    )
    assert rendered.subject == "Alert: Outage"
    assert "Acme Ops" in rendered.html_body
    assert "#123456" in rendered.html_body
    assert "https://cdn.example.com/logo.png" in rendered.html_body
    assert "&lt;b&gt;broken&lt;/b&gt;" in rendered.html_body
    assert "<b>broken</b>" not in rendered.html_body
    assert rendered.text_body == "<b>broken</b>"


def test_all_categories_have_renderable_defaults() -> None:
    assert set(DEFAULT_TEMPLATES) == set(MESSAGE_CATEGORIES)
    for category in MESSAGE_CATEGORIES:
        template = default_template(category)
        rendered = render_email(
            subject_template=template["subject"],
            html_template=template["html"],
            text_template=template["text"],
            variables=sample_variables(category),
        )
        assert rendered.subject
        assert rendered.html_body.startswith("<!doctype html>")
        assert rendered.text_body


def test_validate_template_rejects_bad_shapes() -> None:
    with pytest.raises(TemplateValidationError) as exc:
        validate_template("bad\nsubject", "<p>x</p>", "x")
    assert exc.value.code == "invalid_subject_template"
    with pytest.raises(TemplateValidationError) as exc:
        validate_template("ok", "", "x")
    assert exc.value.code == "invalid_html_template"
    with pytest.raises(TemplateValidationError) as exc:
        validate_template("ok", "<p>x</p>", "")
    assert exc.value.code == "invalid_text_template"
    with pytest.raises(TemplateValidationError):
        default_template("not_a_category")


def test_subject_with_newline_from_variable_is_rejected() -> None:
    with pytest.raises(TemplateValidationError) as exc:
        render_email(
            subject_template="{{ title }}",
            html_template="<p>x</p>",
            text_template="x",
            variables={"title": "Line1\nBcc: evil@example.com"},
        )
    assert exc.value.code == "rendered_subject_invalid"
