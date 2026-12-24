"""Prepare the local working tree for BuildKit without mounting it in the VM."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

repository = Path(__file__).resolve().parent
local_config = repository / ".safrs-source"
configured = os.environ.get("SAFRS_SOURCE")
if not configured and local_config.is_file():
    configured = local_config.read_text().strip()
src = Path(configured).expanduser().resolve() if configured else repository / "safrs"
if not (src / ".git").exists():
    raise SystemExit("Initialize the SAFRS submodule or set SAFRS_SOURCE to a Git checkout")
out = Path(sys.argv[1])
def git(*args):
    return subprocess.check_output(["git", "-C", src, *args])

assert Path(git("rev-parse","--show-toplevel").decode().strip()).samefile(src)
print("Local SAFRS", src, git("rev-parse","HEAD").decode().strip())
# Only this reviewed, public, tracked database may cross the private-file filter.
public_fixtures = {
    "examples/docker_fastapi_demo/backend/data/northwind.sqlite":
        "3716584eb836611c25cec9893c58a837dbc234dfc50ade9293eb2eeade1df781",
}
tracked = set(git("ls-files", "-z", "--cached").decode().split("\0"))
files = git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
for name in sorted(set(files.decode().split("\0")) - {""}):
    p = Path(name)
    if any(part in {".secrets", ".git", ".venv", "__pycache__"} or part.startswith(".env") for part in p.parts):
        continue
    f = src/p
    if not f.exists() and not f.is_symlink():
        continue
    if not f.parent.resolve().is_relative_to(src.resolve()):
        raise ValueError(p)
    if f.is_symlink() and not f.resolve().is_relative_to(src.resolve()):
        raise ValueError(f"Source symlink leaves checkout: {p}")
    if p.suffix in {".db", ".sqlite", ".sqlite3", ".pem", ".key", ".pyc"}:
        expected = public_fixtures.get(name)
        if expected is None or name not in tracked:
            continue
        if f.is_symlink() or hashlib.sha256(f.read_bytes()).hexdigest() != expected:
            raise SystemExit(f"Reviewed public fixture was modified: {name}")
    dest = out/p
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(f, dest, follow_symlinks=False)

# These integration fixtures belong to this suite, independent of SAFRS tmp files.
if sys.argv[2] in {"test", "all"}:
    for source in sorted((repository / "support").glob("*.py")):
        helper = Path("tmp") / source.name
        if not (out / helper).exists():
            (out / helper).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, out / helper)
            print("Test support:", helper)
manifest = "".join(hashlib.sha256(f.read_bytes()).hexdigest()+"  "+str(f.relative_to(out))+"\n"
                   for f in sorted((out/"safrs").rglob("*")) if f.is_file())
if not (out/"safrs/__init__.py").is_file():
    raise RuntimeError("Missing local SAFRS package")
(out/"package.sha256").write_text(manifest)
print("Package manifest", hashlib.sha256(manifest.encode()).hexdigest())
