"""Dialect city names. Previous ids stay inside the alias module."""

from __future__ import annotations

from pathlib import Path

import pytest

from ipbuilding_debug.dialect import (
    DIALECTS,
    KESSEL_LO,
    LISSABON,
    TORHOUT,
    dialect_name,
    legacy_segments,
    present_dialect_id,
)
from ipbuilding_debug.tools import decode_test

TOOLKIT = Path(__file__).resolve().parents[1]


def test_ids_and_names_come_from_one_catalogue() -> None:
    assert [item.name for item in DIALECTS] == ["Kessel-Lo", "Torhout", "Lissabon"]
    assert KESSEL_LO.id == "kessel-lo"
    assert TORHOUT.id == "torhout"
    assert LISSABON.id == "lissabon"
    assert KESSEL_LO.message_types == ["dimmer.kessel-lo.*", "input.kessel-lo.*"]
    assert TORHOUT.message_types == ["*.torhout.*"]
    assert LISSABON.message_types == ["dimmer.lissabon.*"]
    assert KESSEL_LO.id in KESSEL_LO.description
    assert TORHOUT.name in TORHOUT.description


def test_legacy_segments_display_as_the_current_city() -> None:
    from ipbuilding_debug import dialect as dialect_mod

    assert legacy_segments()
    for segment, dialect in dialect_mod._LEGACY.items():
        assert dialect in DIALECTS
        families = dialect.families or ("relay", "dimmer", "input")
        for family in families:
            incoming = f"{family}.{segment}.status_reply"
            shown = present_dialect_id(incoming)
            assert shown == f"{family}.{dialect.id}.status_reply"
            assert segment not in shown
            assert dialect_name(incoming) == dialect.name


@pytest.mark.asyncio
async def test_decode_test_names_the_city_and_hides_the_previous_id() -> None:
    first = await decode_test("I0154110")
    second = await decode_test("I0115100")
    assert "Kessel-Lo" in first.message
    assert first.data["dialects"][0]["id"] == "kessel-lo"
    assert "dimmer.kessel-lo.status_reply" in first.render()
    assert "Torhout" in second.message
    assert second.data["dialects"][0]["id"] == "torhout"
    assert "dimmer.torhout.status_reply" in second.render()
    blob = first.render() + second.render()
    for segment in legacy_segments():
        assert f".{segment}." not in blob


@pytest.mark.asyncio
async def test_decode_test_names_the_family_31_city() -> None:
    """Issue #58: I0131199 was 'no decoder recognises this frame'."""
    result = await decode_test("I0131199")
    assert "Lissabon" in result.message
    assert result.data["dialects"][0]["id"] == "lissabon"
    assert "dimmer.lissabon.status_reply" in result.render()


def test_redaction_keeps_every_dialect_description() -> None:
    """A message type such as dimmer.lissabon.* is not a hostname."""
    from ipbuilding_debug.redact import redact_text

    for dialect in DIALECTS:
        assert redact_text(dialect.description) == dialect.description
        for message_type in dialect.message_types:
            assert redact_text(message_type) == message_type


def test_redaction_still_removes_a_two_label_hostname() -> None:
    from ipbuilding_debug.redact import redact_text

    assert redact_text("gateway op dimmer.example") == "gateway op [adres]"


def test_previous_ids_are_not_written_outside_the_alias() -> None:
    """Longer previous ids must not leak into docs, tests, or other modules."""
    watched = [segment for segment in legacy_segments() if len(segment) >= 4]
    assert watched
    skip = {".build", "dist", "__pycache__", ".pytest_cache"}
    offenders: list[str] = []
    for path in TOOLKIT.rglob("*"):
        if not path.is_file() or path.suffix == ".pyc":
            continue
        if skip.intersection(path.relative_to(TOOLKIT).parts):
            continue
        if path.name == "dialect.py":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for segment in watched:
            if segment in text:
                offenders.append(f"{path.relative_to(TOOLKIT)}: {segment}")
    assert offenders == []
