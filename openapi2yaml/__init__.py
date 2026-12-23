"""Utilities for converting SAFRS OpenAPI documents into admin.yaml files."""

from .openapi_to_admin_yaml import build_admin_yaml, main

__all__ = ["build_admin_yaml", "main"]
