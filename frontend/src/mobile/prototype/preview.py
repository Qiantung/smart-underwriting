"""Build a self-contained review copy from the same mobile sources used by Vite."""
from pathlib import Path
import base64
import json
import sys

src = Path(__file__).resolve().parent
frontend = src.parents[2]
assets = frontend / "public/mobile-demo/assets"
out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("柳荫护家-手机端原型.html")
media = {
    p.name: "data:image/" + ("png" if p.suffix == ".png" else "webp") + ";base64," +
            base64.b64encode(p.read_bytes()).decode("ascii")
    for p in assets.iterdir() if p.is_file()
}
page = (src / "screen.html").read_text(encoding="utf-8")
for marker, name in [("STYLE", "style.css"), ("DATA", "mock.js"), ("REPORT", "report.js"), ("API", "api.js"), ("APP", "app.js")]:
    page = page.replace("/*" + marker + "*/", (src / name).read_text(encoding="utf-8"))
page = page.replace("return 'ASSET/'+name", "return embeddedImages[name]")
page = page.replace("const paths=", "const embeddedImages=" + json.dumps(media) + ";\nconst paths=", 1)
for key, url in media.items():
    page = page.replace("ASSET/" + key, url)
out.write_text(page, encoding="utf-8")
print(out)

