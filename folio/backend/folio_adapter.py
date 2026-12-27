"""Static bindings for one launcher-selected, locally guarded playbook."""
from safrs import SAFRSBase as Resource, jsonapi_rpc

MULTI_CLIENT = False


def authorize_documents(model, rows):
    # Local middleware checks the launch key. The DB holds just that workspace.
    return rows


class PeriodFeatures:
    @jsonapi_rpc(http_methods=["GET"])
    def komptine(self, expected_run: str):
        """Read the optional comparison for this complete period."""
        from komptine_view import read

        return read(self, expected_run)

    @jsonapi_rpc(http_methods=["GET"])
    def komptine_draft(self, expected_run: str, slot: int, digest: str):
        """Download a verified draft by position and digest in this period."""
        from komptine_view import read

        return read(self, expected_run, selection=(slot, digest))
