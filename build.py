"""Build the plugin zip, the new-project file and the files KiCad needs to offer it as an update.

python build.py                 -> dist/board-manager-<version>.zip, dist/new-pcb-project.bat
python build.py OWNER/REPO      -> also packages.json and repository.json
"""
import hashlib
import json
import sys
import time
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent
meta = json.loads((root / "metadata.json").read_text(encoding="utf-8"))
version = meta["versions"][0]["version"]
core = (root / "plugins" / "core.py").read_text(encoding="utf-8")
if 'VERSION = "%s"' % version not in core:
    raise SystemExit("Version differs between metadata.json and plugins/core.py")

dist = root / "dist"
dist.mkdir(exist_ok=True)
out = dist / ("board-manager-%s.zip" % version)
files = [root / "metadata.json"] + [
    p for folder in ("plugins", "resources") for p in sorted((root / folder).rglob("*"))
    if p.is_file() and "__pycache__" not in p.parts]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for p in files:
        z.write(p, p.relative_to(root).as_posix())
print("Built", out)

# One self-contained file for Windows: script and stamps inside a .bat.
script = (root / "new_project" / "new_project.ps1").read_text(encoding="ascii")
for mark, stamp in (("{{SCH_STAMP}}", "sch"), ("{{PCB_STAMP}}", "pcb")):
    text = (root / "plugins" / "stamps" / ("board_manager_%s.kicad_wks" % stamp)).read_text(encoding="ascii")
    script = script.replace(mark, text.rstrip("\n"))
bat = dist / "new-pcb-project.bat"
header = (root / "new_project" / "header.bat").read_text(encoding="ascii")
bat.write_bytes((header + script).replace("\n", "\r\n").encode("ascii"))
print("Built", bat)

if len(sys.argv) > 1:
    base = "https://github.com/%s/releases/download/v%s/" % (sys.argv[1], version)
    meta["versions"][0].update(
        download_url=base + out.name,
        download_sha256=hashlib.sha256(out.read_bytes()).hexdigest(),
        download_size=out.stat().st_size,
        install_size=sum(p.stat().st_size for p in files))
    packages = json.dumps({"packages": [meta]}, indent=2).encode()
    (dist / "packages.json").write_bytes(packages)
    now = int(time.time())
    (dist / "repository.json").write_text(json.dumps({
        "$schema": "https://go.kicad.org/pcm/schemas/v1#/definitions/Repository",
        "name": "Board Manager",
        "maintainer": meta["maintainer"],
        "packages": {
            "url": base + "packages.json",
            "sha256": hashlib.sha256(packages).hexdigest(),
            "update_time_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(now)),
            "update_timestamp": now}}, indent=2), encoding="utf-8")
    print("KiCad repository link: https://github.com/%s/releases/latest/download/repository.json"
          % sys.argv[1])
