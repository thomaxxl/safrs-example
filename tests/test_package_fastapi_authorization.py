"""Include the package authorization regressions in the container test gate."""

from pathlib import Path
import subprocess
import sys


def test_package_fastapi_authorization_contract() -> None:
    package = Path(__file__).resolve().parents[1] / "safrs"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--override-ini=addopts=",
         "tests/test_fastapi_authorization_contract.py",
         "tests/test_fastapi_dependencies.py", "tests/test_target_authorization.py",
         "tests/test_docs_security.py", "tests/test_security_reassessment.py",
         "tests/test_security_regressions.py", "tests/test_authorization_registry.py"],
        cwd=package, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
