from __future__ import annotations

from openapi2yaml.openapi_to_admin_yaml import build_admin_yaml


def _synthetic_openapi() -> dict[str, object]:
    return {
        "openapi": "3.1.0",
        "paths": {
            "/api/Author": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {
                                "application/vnd.api+json": {
                                    "schema": {"$ref": "#/components/schemas/AuthorDocumentCollection"}
                                }
                            }
                        }
                    }
                },
                "post": {
                    "requestBody": {
                        "content": {
                            "application/vnd.api+json": {
                                "schema": {"$ref": "#/components/schemas/AuthorDocumentCreate"}
                            }
                        }
                    }
                },
            },
            "/api/Book": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {
                                "application/vnd.api+json": {
                                    "schema": {"$ref": "#/components/schemas/BookDocumentCollection"}
                                }
                            }
                        }
                    }
                },
                "post": {
                    "requestBody": {
                        "content": {
                            "application/vnd.api+json": {
                                "schema": {"$ref": "#/components/schemas/BookDocumentCreate"}
                            }
                        }
                    }
                },
            },
        },
        "components": {
            "schemas": {
                "AuthorAttributes": {
                    "type": "object",
                    "properties": {
                        "Id": {"type": "integer"},
                        "name": {"type": "string"},
                        "bio": {"type": "string"},
                    },
                },
                "BookAttributes": {
                    "type": "object",
                    "properties": {
                        "Id": {"type": "integer"},
                        "title": {"type": "string"},
                        "price": {"type": "number"},
                        "author_id": {"type": "integer"},
                    },
                },
                "AuthorRelationships": {
                    "type": "object",
                    "properties": {
                        "books": {
                            "type": "object",
                            "properties": {
                                "data": {
                                    "type": "array",
                                    "items": {"$ref": "#/components/schemas/BookResourceIdentifier"},
                                }
                            },
                        }
                    },
                },
                "BookRelationships": {
                    "type": "object",
                    "properties": {
                        "author": {
                            "type": "object",
                            "properties": {
                                "data": {"$ref": "#/components/schemas/AuthorResourceIdentifier"}
                            },
                        }
                    },
                },
                "AuthorResourceIdentifier": {
                    "type": "object",
                    "properties": {"type": {"const": "Author"}, "id": {"type": "string"}},
                },
                "BookResourceIdentifier": {
                    "type": "object",
                    "properties": {"type": {"const": "Book"}, "id": {"type": "string"}},
                },
                "AuthorCreateResource": {
                    "type": "object",
                    "properties": {
                        "type": {"const": "Author"},
                        "attributes": {"$ref": "#/components/schemas/AuthorCreateAttributes"},
                    },
                },
                "BookCreateResource": {
                    "type": "object",
                    "required": ["id"],
                    "properties": {
                        "type": {"const": "Book"},
                        "id": {"type": "string"},
                        "attributes": {"$ref": "#/components/schemas/BookCreateAttributes"},
                    },
                },
                "AuthorCreateAttributes": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "name": {"type": "string"},
                        "bio": {"type": "string"},
                    },
                },
                "BookCreateAttributes": {
                    "type": "object",
                    "required": ["title", "price"],
                    "properties": {
                        "title": {"type": "string"},
                        "price": {"type": "number"},
                    },
                },
                "AuthorDocumentCollection": {"type": "object"},
                "BookDocumentCollection": {"type": "object"},
                "AuthorDocumentCreate": {"type": "object"},
                "BookDocumentCreate": {"type": "object"},
            }
        },
    }


def _path_named_openapi() -> dict[str, object]:
    return {
        "openapi": "3.1.0",
        "paths": {
            "/api/artists": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {
                                "application/vnd.api+json": {
                                    "schema": {"$ref": "#/components/schemas/ArtistDocumentCollection"}
                                }
                            }
                        }
                    }
                }
            },
            "/api/dashboard": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {
                                    "schema": {"type": "object", "additionalProperties": True}
                                }
                            }
                        }
                    }
                }
            },
            "/api/media-types": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {
                                "application/vnd.api+json": {
                                    "schema": {"$ref": "#/components/schemas/MediaTypeDocumentCollection"}
                                }
                            }
                        }
                    }
                }
            },
        },
        "components": {
            "schemas": {
                "ArtistAttributes": {
                    "type": "object",
                    "properties": {
                        "ArtistId": {"type": "integer"},
                        "Name": {"type": "string"},
                    },
                },
                "ArtistRelationships": {"type": "object", "properties": {}},
                "ArtistDocumentCollection": {"type": "object"},
                "MediaTypeAttributes": {
                    "type": "object",
                    "properties": {
                        "MediaTypeId": {"type": "integer"},
                        "Name": {"type": "string"},
                    },
                },
                "MediaTypeRelationships": {"type": "object", "properties": {}},
                "MediaTypeDocumentCollection": {"type": "object"},
            }
        },
    }


def _empty_attrs_openapi() -> dict[str, object]:
    return {
        "openapi": "3.1.0",
        "paths": {
            "/api/status": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {
                                "application/vnd.api+json": {
                                    "schema": {"$ref": "#/components/schemas/StatusDocumentCollection"}
                                }
                            }
                        }
                    }
                }
            }
        },
        "components": {
            "schemas": {
                "StatusAttributes": {"type": "object", "properties": {}},
                "StatusRelationships": {"type": "object", "properties": {}},
                "StatusDocumentCollection": {"type": "object"},
            }
        },
    }


def test_build_admin_yaml_generates_generic_admin_from_safrs_openapi() -> None:
    generated = build_admin_yaml(_synthetic_openapi(), about_date="June 13, 2025 22:02:28")

    assert list(generated["resources"]) == ["Author", "Book"]
    assert generated["info"] == {"number_relationships": 2, "number_tables": 2}
    assert generated["about"]["date"] == "June 13, 2025 22:02:28"

    author = generated["resources"]["Author"]
    assert author["user_key"] == "name"
    assert author["attributes"][0] == {
        "name": "name",
        "label": " name*",
        "search": True,
        "sort": True,
        "required": True,
    }
    assert author["tab_groups"] == [
        {"direction": "tomany", "fks": ["author_id"], "name": "books", "resource": "Book"}
    ]

    book = generated["resources"]["Book"]
    assert book["user_key"] == "title"
    assert book["attributes"][0]["name"] == "title"
    assert book["attributes"][0]["required"] is True
    assert book["attributes"][1]["name"] == "author_id"
    assert book["attributes"][2] == {"name": "price", "required": True, "type": "DECIMAL"}
    assert book["attributes"][-1]["name"] == "Id"
    assert book["attributes"][-1]["required"] is True
    assert book["tab_groups"] == [
        {"direction": "toone", "fks": ["author_id"], "name": "author", "resource": "Author"}
    ]


def test_build_admin_yaml_uses_document_refs_not_path_names() -> None:
    generated = build_admin_yaml(_path_named_openapi(), about_date="June 13, 2025 22:02:28")

    assert list(generated["resources"]) == ["Artist", "MediaType"]
    assert "dashboard" not in generated["resources"]
    assert generated["resources"]["Artist"]["user_key"] == "Name"
    assert generated["resources"]["MediaType"]["user_key"] == "Name"


def test_build_admin_yaml_handles_empty_attribute_schemas() -> None:
    generated = build_admin_yaml(_empty_attrs_openapi(), about_date="June 13, 2025 22:02:28")

    status = generated["resources"]["Status"]
    assert status["attributes"] == []
    assert "user_key" not in status
