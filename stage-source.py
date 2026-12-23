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
files = git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
for name in sorted(set(files.decode().split("\0")) - {""}):
    p = Path(name)
    if any(part in {".secrets", ".git", ".venv", "__pycache__"} or part.startswith(".env") for part in p.parts) or p.suffix in {".db",".sqlite",".sqlite3",".pem",".key",".pyc"}:
        continue
    f = src/p
    if not f.exists() and not f.is_symlink():
        continue
    if not f.parent.resolve().is_relative_to(src.resolve()):
        raise ValueError(p)
    if f.is_symlink() and not f.resolve().is_relative_to(src.resolve()):
        raise ValueError(f"Source symlink leaves checkout: {p}")
    dest = out/p
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(f, dest, follow_symlinks=False)

# Supply the versioned export helper when it is absent from the source checkout.
helper = Path("tmp/export_specs.py")
if sys.argv[2] in {"test", "all"} and not (out/helper).exists():
    (out/helper).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(repository / "support/export_specs.py", out/helper)
    print("Test support:", helper)
manifest = "".join(hashlib.sha256(f.read_bytes()).hexdigest()+"  "+str(f.relative_to(out))+"\n"
                   for f in sorted((out/"safrs").rglob("*")) if f.is_file())
if not (out/"safrs/__init__.py").is_file():
    raise RuntimeError("Missing local SAFRS package")
(out/"package.sha256").write_text(manifest)
print("Package manifest", hashlib.sha256(manifest.encode()).hexdigest())
