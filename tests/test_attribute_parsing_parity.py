import datetime
import hashlib
import uuid
from typing import Any

from app import models


def _payload(
    model: type[Any],
    attributes: dict[str, Any],
    resource_id: str | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "type": model._s_type,
        "attributes": attributes,
    }
    if resource_id is not None:
        data["id"] = resource_id
    return {"data": data}


def _json(response: Any) -> dict[str, Any]:
    return response.get_json()


def test_temporal_values_are_parsed_by_the_active_adapter(client: Any, db_session: Any) -> None:
    suffix = uuid.uuid4().hex
    person_response = client.post(
        "/People/",
        json=_payload(
            models.Person,
            {
                "name": f"temporal-person-{suffix}",
                "email": f"temporal-{suffix}@example.test",
                "dob": "2024-02-29",
                "created": "2024-02-29 01:02:03.456789",
            },
        ),
    )
    book_response = client.post(
        "/Books/",
        json=_payload(
            models.Book,
            {
                "title": f"temporal-book-{suffix}",
                "published": "01:02:03.456789",
            },
        ),
    )

    assert person_response.status_code == 201, _json(person_response)
    assert book_response.status_code == 201, _json(book_response)

    person_id = _json(person_response)["data"]["id"]
    book_id = _json(book_response)["data"]["id"]
    db_session.expire_all()
    person = db_session.get(models.Person, person_id)
    book = db_session.get(models.Book, book_id)
    assert person.dob == datetime.date(2024, 2, 29)
    assert person.created == datetime.datetime(
        2024, 2, 29, 1, 2, 3, 456789
    )
    assert book.published == datetime.time(1, 2, 3, 456789)


def test_invalid_temporal_posts_return_400_without_persistence(
    client: Any,
    db_session: Any,
) -> None:
    cases = [
        (
            models.Person,
            "/People/",
            {"name": f"bad-date-{uuid.uuid4().hex}", "dob": "not-a-date"},
            "name",
            "Invalid date value",
        ),
        (
            models.Person,
            "/People/",
            {
                "name": f"bad-datetime-{uuid.uuid4().hex}",
                "created": "2024-02-29T01:02:03",
            },
            "name",
            "Invalid datetime value",
        ),
        (
            models.Book,
            "/Books/",
            {"title": f"bad-time-{uuid.uuid4().hex}", "published": "not-a-time"},
            "title",
            "Invalid time value",
        ),
    ]

    for model, path, attributes, identity_attr, expected_detail in cases:
        response = client.post(path, json=_payload(model, attributes))

        assert response.status_code == 400
        assert expected_detail in str(_json(response))
        db_session.expire_all()
        identity_value = attributes[identity_attr]
        assert (
            db_session.query(model)
            .filter(getattr(model, identity_attr) == identity_value)
            .one_or_none()
            is None
        )


def test_invalid_temporal_patches_return_400_without_changing_values(
    client: Any,
    db_session: Any,
) -> None:
    suffix = uuid.uuid4().hex
    person_response = client.post(
        "/People/",
        json=_payload(
            models.Person,
            {
                "name": f"temporal-person-{suffix}",
                "dob": "2024-02-29",
                "created": "2024-02-29 01:02:03",
            },
        ),
    )
    book_response = client.post(
        "/Books/",
        json=_payload(
            models.Book,
            {
                "title": f"temporal-book-{suffix}",
                "published": "01:02:03",
            },
        ),
    )
    assert person_response.status_code == 201, _json(person_response)
    assert book_response.status_code == 201, _json(book_response)
    person_id = str(_json(person_response)["data"]["id"])
    book_id = str(_json(book_response)["data"]["id"])

    cases = [
        (
            models.Person,
            f"/People/{person_id}/",
            person_id,
            {"dob": "not-a-date"},
            "Invalid date value",
        ),
        (
            models.Person,
            f"/People/{person_id}/",
            person_id,
            {"created": "2024-02-29T01:02:03"},
            "Invalid datetime value",
        ),
        (
            models.Book,
            f"/Books/{book_id}/",
            book_id,
            {"published": "not-a-time"},
            "Invalid time value",
        ),
    ]

    for model, path, resource_id, attributes, expected_detail in cases:
        response = client.patch(
            path,
            json=_payload(model, attributes, resource_id),
        )

        assert response.status_code == 400
        assert expected_detail in str(_json(response))

    db_session.expire_all()
    persisted_person = db_session.get(models.Person, person_id)
    persisted_book = db_session.get(models.Book, book_id)
    assert persisted_person.dob == datetime.date(2024, 2, 29)
    assert persisted_person.created == datetime.datetime(2024, 2, 29, 1, 2, 3)
    assert persisted_book.published == datetime.time(1, 2, 3)


def test_jsonapi_attr_writes_follow_the_safrs_reference_path(
    client: Any,
    db_session: Any,
) -> None:
    suffix = uuid.uuid4().hex
    email = f"jsonapi-parity-{suffix}@example.test"
    response = client.post(
        "/UsersWithJsonapiAttr/",
        json=_payload(
            models.UserWithJsonapiAttr,
            {
                "email": email,
                "some_attr": "parsed-name",
                "secret": "secret-value",
            },
        ),
    )

    assert response.status_code == 201, _json(response)
    resource_id = _json(response)["data"]["id"]
    db_session.expire_all()
    user = db_session.get(models.UserWithJsonapiAttr, resource_id)
    assert user.name == "parsed-name"
    assert user.secret_store == hashlib.sha256(b"secret-value").hexdigest()

    rejected_email = f"jsonapi-readonly-{suffix}@example.test"
    rejected = client.post(
        "/UsersWithJsonapiAttr/",
        json=_payload(
            models.UserWithJsonapiAttr,
            {
                "email": rejected_email,
                "readonly_value": "override",
            },
        ),
    )
    assert rejected.status_code == 400
    assert "read-only" in str(_json(rejected))
    assert (
        db_session.query(models.UserWithJsonapiAttr)
        .filter_by(email=rejected_email)
        .one_or_none()
        is None
    )
