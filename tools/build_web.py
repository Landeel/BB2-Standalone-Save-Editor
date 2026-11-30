"""Bundle web/ into one self-contained HTML file (works offline and on GitHub Pages).

    python tools/build_web.py            -> web/dist/index.html (+ BB2Editor-web.html copy)
"""
import base64
import os
import re
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
DIST = os.path.join(WEB, "dist")


def read(*p):
    with open(os.path.join(WEB, *p), encoding="utf-8") as f:
        return f.read()


def app_version():
    with open(os.path.join(ROOT, "src", "updater.py"), encoding="utf-8") as f:
        return re.search(r'APP_VERSION = "([\d.]+)"', f.read()).group(1)


def main():
    html = read("index.html")
    ver = app_version()
    with open(os.path.join(ROOT, "assets", "BB2Editor.png"), "rb") as f:
        icon = "data:image/png;base64," + base64.b64encode(f.read()).decode()
    html = html.replace('href="icon.png"', 'href="%s"' % icon).replace('src="icon.png"', 'src="%s"' % icon)
    html = html.replace('<link rel="stylesheet" href="style.css">', "<style>\n%s</style>" % read("style.css"))

    def script(m):
        code = read(*m.group(1).split("/"))
        assert "</script" not in code.lower(), m.group(1)
        return "<script>\n%s</script>" % code
    first = True

    def inline(m):
        nonlocal first
        out = ("<script>window.BB2_VERSION = %r;</script>\n" % ver if first else "") + script(m)
        first = False
        return out
    html = re.sub(r'<script src="([^"]+)"></script>', inline, html)
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, "index.html")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    shutil.copyfile(out, os.path.join(DIST, "BB2Editor-web.html"))
    print("wrote %s (%d KB, v%s)" % (out, os.path.getsize(out) // 1024, ver))


if __name__ == "__main__":
    main()
