"""Unit tests for the inventory constraint-violation translation.

The store used to report every ``IntegrityError`` as ``duplicate_name``. These
tests pin the narrower mapping so a foreign-key or check violation can never be
presented to a user as a name conflict.
"""

from __future__ import annotations

import pytest
from opspilot_api.inventory_store import (
    InventoryConflict,
    InventoryValidationError,
    _translate_integrity_error,
)
from sqlalchemy.exc import IntegrityError


class _FakeDiagnostic:
    def __init__(self, constraint_name: str | None) -> None:
        self.constraint_name = constraint_name


class _FakeDriverError(Exception):
    def __init__(
        self, sqlstate: str | None, constraint_name: str | None = None
    ) -> None:
        super().__init__("synthetic driver error")
        self.sqlstate = sqlstate
        self.diag = _FakeDiagnostic(constraint_name)


def _integrity_error(
    sqlstate: str | None, constraint_name: str | None = None
) -> IntegrityError:
    return IntegrityError(
        "INSERT INTO synthetic", {}, _FakeDriverError(sqlstate, constraint_name)
    )


def test_unique_violation_maps_to_duplicate_name() -> None:
    translated = _translate_integrity_error(
        _integrity_error("23505", "sites_organisation_name_key_unique")
    )
    assert isinstance(translated, InventoryConflict)
    assert translated.code == "duplicate_name"


def test_composite_site_foreign_key_maps_to_invalid_site() -> None:
    translated = _translate_integrity_error(
        _integrity_error("23503", "assets_organisation_site_fk")
    )
    assert isinstance(translated, InventoryValidationError)
    assert translated.code == "invalid_site"


def test_check_violation_maps_to_generic_constraint_violation() -> None:
    translated = _translate_integrity_error(
        _integrity_error("23514", "sites_name_bounds")
    )
    assert isinstance(translated, InventoryValidationError)
    assert translated.code == "constraint_violation"


@pytest.mark.parametrize("sqlstate", [None, "40001", "23502"])
def test_unknown_integrity_failure_is_not_a_duplicate(sqlstate: str | None) -> None:
    translated = _translate_integrity_error(_integrity_error(sqlstate))
    assert isinstance(translated, InventoryValidationError)
    assert translated.code == "constraint_violation"
