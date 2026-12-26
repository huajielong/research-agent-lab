"""Render the guest workspace and stage only the files required by Netlify."""
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
import sys

from jinja2 import Environment, FileSystemLoader, StrictUndefined

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STAGE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE
PUBLIC = STAGE / "public"

assets = ("static/workspace.css", "static/workspace.js", "static/vendor/purify.min.js")
version = sha256()
for name in assets:
    target = PUBLIC / name
    target.parent.mkdir(exist_ok=True, parents=True)
    copyfile(ROOT / name, target)
    version.update(target.read_bytes())

env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True,
                  undefined=StrictUndefined)
page = env.get_template("index.html").render(
    mode="guest", demo=None, cloud=True, crossref=False,
    workspace_version=version.hexdigest()[:12],
)
page = page.replace("智能体可调用 Tavily 搜索网页", "通过 Tavily 搜索网页或通过 Crossref 检索文献")
page = page.replace(">网页搜索<", ">资料检索<")
(PUBLIC / "index.html").write_text(page, encoding="utf-8")

if STAGE != HERE:
    for name in ("package.json", "package-lock.json", "netlify.toml",
                 "functions/workspace.mjs", "lib/research.mjs", "lib/sources.mjs"):
        target = STAGE / name
        target.parent.mkdir(exist_ok=True, parents=True)
        copyfile(HERE / name, target)
