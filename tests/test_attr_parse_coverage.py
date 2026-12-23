import datetime
from types import SimpleNamespace

import pytest
import sqlalchemy

from safrs.attr_parse import parse_attr
from safrs.errors import ValidationError


class _TypeRaisesNotImplemented:
    @property
    def python_type(self):
        raise NotImplementedError("custom type python_type not implemented")


def test_parse_attr_uses_column_default_when_value_is_none():
    """
    Covers attr_parse.py:16-17
    """
    col = SimpleNamespace(
        default=SimpleNamespace(arg="DEFAULT_VALUE"),
        type=SimpleNamespace(python_type=str),
    )
    assert parse_attr(col, None) == "DEFAULT_VALUE"


def test_parse_attr_uses_column_python_type_and_returns_on_notimplemented():
    """
    Covers:
      - attr_parse.py:24 (column.python_type coercion)
      - attr_parse.py:28-37 (NotImplementedError -> log.debug -> return raw)
    """
    col = SimpleNamespace(
        default=None,
        python_type=int,  # custom deserializer at column level
        type=_TypeRaisesNotImplemented(),
    )
    assert parse_attr(col, "7") == 7


def test_parse_attr_skips_type_coercion_for_json_columns(monkeypatch):
    """
    Covers attr_parse.py:41 (JSON short-circuit)

    Some SQLAlchemy versions may have JSON.python_type behave differently;
    patch it to be safe so the code reaches the JSON branch instead of
    returning early from the NotImplementedError handler.
    """
    monkeypatch.setattr(
        sqlalchemy.sql.sqltypes.JSON,
        "python_type",
        property(lambda _self: object),
        raising=False,
    )
    col = SimpleNamespace(default=None, type=sqlalchemy.sql.sqltypes.JSON())
    payload = {"a": 1, "b": ["x", "y"]}
    assert parse_attr(col, payload) == payload


def test_parse_attr_parses_datetime_without_microseconds():
    """
    Covers attr_parse.py:55 (datetime.strptime without microseconds)
    """
    col = SimpleNamespace(default=None, type=SimpleNamespace(python_type=datetime.datetime))
    dt = parse_attr(col, "2025-01-02 03:04:05")
    assert dt == datetime.datetime(2025, 1, 2, 3, 4, 5)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("03:04:05", datetime.time(3, 4, 5)),
        ("03:04:05.678901", datetime.time(3, 4, 5, 678901)),
    ],
)
def test_parse_attr_parses_time_with_and_without_microseconds(value, expected):
    col = SimpleNamespace(default=None, type=SimpleNamespace(python_type=datetime.time))

    assert parse_attr(col, value) == expected


def test_parse_attr_rejects_invalid_time():
    col = SimpleNamespace(default=None, type=SimpleNamespace(python_type=datetime.time))

    with pytest.raises(ValidationError) as exc_info:
        parse_attr(col, "not-a-time")

    assert exc_info.value.message.endswith("Invalid time value")
    assert "not-a-time" not in exc_info.value.message


@pytest.mark.parametrize("exception_type", [TypeError, ValueError, OverflowError])
def test_parse_attr_maps_custom_deserializer_errors_to_validation_error(exception_type):
    def reject_value(_value):
        raise exception_type("custom conversion failed")

    col = SimpleNamespace(default=None, key="custom_value", python_type=reject_value)

    with pytest.raises(ValidationError) as exc_info:
        parse_attr(col, "invalid")

    assert 'Invalid value for attribute "custom_value"' in exc_info.value.message
    assert '"invalid"' not in exc_info.value.message
    assert isinstance(exc_info.value.__cause__, exception_type)


@pytest.mark.parametrize("invalid_value", ["not-an-integer", []])
def test_parse_attr_maps_sqlalchemy_coercion_errors_to_validation_error(invalid_value):
    col = sqlalchemy.Column("count", sqlalchemy.Integer)

    with pytest.raises(ValidationError) as exc_info:
        parse_attr(col, invalid_value)

    assert 'Invalid value for attribute "count"' in exc_info.value.message
    assert str(invalid_value) not in exc_info.value.message
    assert isinstance(exc_info.value.__cause__, (TypeError, ValueError))
