"""Static bindings for the multi-client demo, independent of request parameters."""
from safrs.base import authorize_collection_before_metadata
from policy import ProtectedResource as Resource

MULTI_CLIENT = True


class PeriodFeatures:
    """The synthetic application has no playbook or draft file access."""


def authorize_documents(model, rows):
    return authorize_collection_before_metadata(model, model._s_query_scope(rows))
