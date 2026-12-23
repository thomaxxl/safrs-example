from flask import request


def test_page_offset_uses_page_number_and_size(app, api):
    with app.test_request_context("/People?page[number]=3&page[size]=5"):
        assert request.page_offset == 10


def test_numbered_page_uses_only_the_named_relationship(app, api):
    query = "/People?page[books_read][number]=4&page[books_read][size]=6"
    with app.test_request_context(query):
        assert request.get_page_offset("books_read") == 18
        assert request.get_page_limit("books_read") == 6
        assert request.get_page_offset("books_written") == 0


def test_placeholder_is_not_a_wildcard_for_relationship_pages(app, api):
    query = "/People?page[limit]=2&page[{rel_name}][number]=4&page[{rel_name}][size]=6"
    with app.test_request_context(query):
        assert request.get_page_offset("books_read") == 0
        assert request.get_page_limit("books_read") == 2
