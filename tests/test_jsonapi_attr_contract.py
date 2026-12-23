from __future__ import annotations

from typing import Any

import pytest
from flask import Flask

import safrs.base as safrs_base
import safrs.swagger_doc as swagger_doc
from app.base_model import db
from safrs import SAFRSBase, jsonapi_attr
from safrs.errors import ValidationError


_REQUEST_APP = Flask("jsonapi-attr-contract")


def _clear_jsonapi_caches(model_cls: type) -> None:
    if hasattr(model_cls, "_cached_jsonapi_attrs"):
        delattr(model_cls, "_cached_jsonapi_attrs")
    try:
        safrs_base.SAFRSBase.__dict__["_s_jsonapi_attrs"].expr.cache_clear()
    except Exception:
        pass
    try:
        safrs_base.SAFRSBase.__dict__["_s_check_perm"].expr.cache_clear()
    except Exception:
        pass


class _InheritedJsonapiMixin:
    @jsonapi_attr
    def inherited_value(self: Any) -> str:
        """
        description: Inherited writable computed field
        default: inherited-sample
        swagger_type: string
        ---
        Demonstrates mixin-defined jsonapi_attr support.
        """
        return self.name or ""

    @inherited_value.setter
    def inherited_value(self: Any, value: str) -> None:
        self.name = f"mixin:{value}"


class InheritedJsonapiAttrModel(_InheritedJsonapiMixin, SAFRSBase, db.Model):
    __tablename__ = "test_jsonapi_attr_inherited"

    id = db.Column(db.String, primary_key=True)
    name = db.Column(db.String, default="")


class ReadOnlyJsonapiAttrModel(SAFRSBase, db.Model):
    __tablename__ = "test_jsonapi_attr_readonly"

    id = db.Column(db.String, primary_key=True)
    name = db.Column(db.String, default="")

    @jsonapi_attr
    def readonly_value(self: Any) -> str:
        """
        description: Getter-only computed field
        default: readonly-sample
        swagger_type: string
        """
        return f"computed:{self.name}"


class ValidatedJsonapiAttrModel(SAFRSBase, db.Model):
    __tablename__ = "test_jsonapi_attr_validated"

    id = db.Column(db.String, primary_key=True)
    name = db.Column(db.String, default="")
    secret_store = db.Column(db.String, default="")

    @jsonapi_attr
    def secret(self: Any) -> str:
        """
        description: Secret write-through field
        default: example-secret
        swagger_type: string
        ---
        Setters validate raw request values.
        """
        return "********"

    @secret.setter
    def secret(self: Any, value: Any) -> None:
        if not isinstance(value, str):
            raise TypeError("secret must be a string")
        if len(value) < 4:
            raise ValueError("secret too short")
        self.secret_store = value[::-1]


def test_jsonapi_attr_inherited_attr_is_exposed_and_patchable(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_jsonapi_caches(InheritedJsonapiAttrModel)

    assert "inherited_value" in InheritedJsonapiAttrModel._s_jsonapi_attrs
    assert InheritedJsonapiAttrModel._s_check_perm("inherited_value", "w") is True

    obj = InheritedJsonapiAttrModel(name="before")
    monkeypatch.setattr(InheritedJsonapiAttrModel, "get_instance", classmethod(lambda cls, _id: obj))
    with _REQUEST_APP.test_request_context("/InheritedJsonapiAttrModel/1", method="PATCH"):
        obj._s_patch(inherited_value="after")

    assert obj.name == "mixin:after"


def test_jsonapi_attr_readonly_request_write_returns_validation_error() -> None:
    _clear_jsonapi_caches(ReadOnlyJsonapiAttrModel)

    with _REQUEST_APP.test_request_context("/ReadOnlyJsonapiAttrModel", method="POST"):
        with pytest.raises(ValidationError) as exc_info:
            ReadOnlyJsonapiAttrModel(readonly_value="ignored")
    assert "read-only" in exc_info.value.message

    obj = ReadOnlyJsonapiAttrModel(name="before")
    with _REQUEST_APP.test_request_context("/ReadOnlyJsonapiAttrModel/1", method="PATCH"):
        with pytest.raises(ValidationError) as exc_info:
            obj._s_patch(readonly_value="ignored")
    assert "read-only" in exc_info.value.message


def test_jsonapi_attr_patch_ignores_unchanged_readonly_value(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_jsonapi_caches(ReadOnlyJsonapiAttrModel)
    obj = ReadOnlyJsonapiAttrModel(name="before")
    monkeypatch.setattr(ReadOnlyJsonapiAttrModel, "get_instance", classmethod(lambda cls, _id: obj))

    with _REQUEST_APP.test_request_context("/ReadOnlyJsonapiAttrModel/1", method="PATCH"):
        obj._s_patch(readonly_value="computed:before")

    assert obj.name == "before"


@pytest.mark.parametrize(
    ("value", "message"),
    [("abc", "secret too short"), (123, "secret must be a string")],
)
def test_jsonapi_attr_setter_input_errors_become_validation_errors(value: Any, message: str) -> None:
    _clear_jsonapi_caches(ValidatedJsonapiAttrModel)
    obj = ValidatedJsonapiAttrModel(name="before")

    with _REQUEST_APP.test_request_context("/ValidatedJsonapiAttrModel/1", method="PATCH"):
        with pytest.raises(ValidationError) as exc_info:
            obj._s_patch(secret=value)
    assert "Invalid value for attribute 'secret'" in exc_info.value.message
    assert message not in exc_info.value.message


def test_jsonapi_attr_setter_updates_backing_storage(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_jsonapi_caches(ValidatedJsonapiAttrModel)
    obj = ValidatedJsonapiAttrModel(name="before")
    monkeypatch.setattr(ValidatedJsonapiAttrModel, "get_instance", classmethod(lambda cls, _id: obj))

    with _REQUEST_APP.test_request_context("/ValidatedJsonapiAttrModel/1", method="PATCH"):
        obj._s_patch(secret="abcd")

    assert obj.secret_store == "dcba"


def test_jsonapi_attr_request_schema_uses_metadata_and_skips_read_only() -> None:
    _clear_jsonapi_caches(InheritedJsonapiAttrModel)
    _clear_jsonapi_caches(ReadOnlyJsonapiAttrModel)
    _clear_jsonapi_caches(ValidatedJsonapiAttrModel)

    writable_schema = swagger_doc._attributes_schema_for_model(ValidatedJsonapiAttrModel, for_patch=False)
    secret_schema = writable_schema["properties"]["secret"]
    assert secret_schema["type"] == "string"
    assert secret_schema["default"] == "example-secret"
    assert secret_schema["description"] == "Secret write-through field"

    inherited_schema = swagger_doc._attributes_schema_for_model(InheritedJsonapiAttrModel, for_patch=False)
    assert "inherited_value" in inherited_schema["properties"]

    readonly_schema = swagger_doc._attributes_schema_for_model(ReadOnlyJsonapiAttrModel, for_patch=False)
    assert "readonly_value" not in readonly_schema["properties"]
