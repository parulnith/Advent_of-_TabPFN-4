"""Stage a small allowlisted Flask release. Never copy local credentials."""
from pathlib import Path
import shutil,json
dest=Path(".release")
dest.mkdir(exist_ok=True)
for path in ("app.py records.py templates/records.html prior_auth.py hosted.py forecast.py meter.py profiles.py dynamic.py history.py fleet.py operations.py static/app.js static/style.css templates/index.html data/network.csv data/monthly.csv data/service.csv data/outlook.csv data/demo.csv data/fleet_accounts.csv".split()):
    (dest/path).parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(path,dest/path)
course=Path(".deps/tabpfn-agent")
shutil.copyfile(course/".mcp.json",dest/"server.json")
shutil.copyfile(course/".claude/skills/tabpfn-handoff/SKILL.md",dest/"handoff.md")
for name in ('meter.py','hosted.py'):
    path=dest/name
    path.write_text(path.read_text().replace('".deps/tabpfn-agent"','"."').replace('".mcp.json"','"server.json"').replace('".claude/skills/tabpfn-handoff/SKILL.md"','"handoff.md"'))
(dest/"hosted-release").touch()
(dest/"requirements.txt").write_text("".join(s+"\n" for s in Path("requirements.in").read_text().splitlines() if s.startswith(("flask","requests","httpx","mcp","numpy","pandas","python-dotenv","openpyxl"))))
(dest/".python-version").write_text("3.12\n")
(dest/"vercel.json").write_text(json.dumps(dict(framework="flask",functions={"app.py":{"maxDuration":300}})))
(dest/".vercelignore").write_text(".env*\n__pycache__\n")
