"""Self-updater: checks the GitHub releases of this project and swaps in a newer BB2Editor.exe."""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import urllib.request
import zipfile

APP_VERSION = "1.16"
REPO = "Landeel/BB2-Standalone-Save-Editor"
API_LATEST = "https://api.github.com/repos/%s/releases/latest" % REPO
RELEASES_PAGE = "https://github.com/%s/releases/latest" % REPO
ASSET_NAME = "BB2Editor-portable.zip"
EXE_NAME = "BB2Editor.exe"
HEADERS = {"User-Agent": "BB2Editor-updater", "Accept": "application/vnd.github+json"}


class UpdateError(Exception):
    pass


def parse_version(tag):
    nums = re.findall(r"\d+", tag or "")
    return tuple(int(n) for n in nums) or (0,)


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def exe_path():
    return os.path.abspath(sys.executable)


def cleanup_old():
    """Remove the previous exe left behind by an update."""
    if is_frozen():
        old = exe_path() + ".old"
        try:
            if os.path.exists(old):
                os.remove(old)
        except OSError:
            pass


def check_latest(timeout=8):
    """Return dict(version, tag, notes, url, size, sha256, page) for the latest release, or raise."""
    req = urllib.request.Request(API_LATEST, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        info = json.load(r)
    asset = next((a for a in info.get("assets", []) if a.get("name") == ASSET_NAME), None)
    digest = (asset or {}).get("digest") or ""
    return {
        "tag": info.get("tag_name", ""),
        "version": parse_version(info.get("tag_name", "")),
        "notes": info.get("body") or "",
        "url": asset["browser_download_url"] if asset else None,
        "size": asset.get("size") if asset else None,
        "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else None,
        "page": info.get("html_url") or RELEASES_PAGE,
    }


def is_newer(latest):
    return latest["version"] > parse_version(APP_VERSION)


def download_and_install(latest, progress=None, timeout=30):
    """Download the release zip, verify it, and put the new exe in place of the running one.
    Returns the path of the new exe. The running exe is renamed to BB2Editor.exe.old."""
    if not is_frozen():
        raise UpdateError("Automatic install only works in the packaged BB2Editor.exe.")
    if not latest.get("url"):
        raise UpdateError("The latest release doesn't include %s." % ASSET_NAME)
    req = urllib.request.Request(latest["url"], headers={"User-Agent": HEADERS["User-Agent"]})
    buf = io.BytesIO()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        total = latest.get("size") or int(r.headers.get("Content-Length") or 0)
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            buf.write(chunk)
            if progress and total:
                progress(buf.tell() / total)
    data = buf.getvalue()
    if latest.get("size") and len(data) != latest["size"]:
        raise UpdateError("Download was incomplete (%d of %d bytes)." % (len(data), latest["size"]))
    if latest.get("sha256") and hashlib.sha256(data).hexdigest() != latest["sha256"]:
        raise UpdateError("Downloaded file failed its checksum check.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            name = next((n for n in z.namelist() if os.path.basename(n) == EXE_NAME), None)
            if not name:
                raise UpdateError("%s isn't in the downloaded zip." % EXE_NAME)
            new_exe = z.read(name)
    except zipfile.BadZipFile:
        raise UpdateError("The downloaded file isn't a valid zip.")
    if new_exe[:2] != b"MZ":
        raise UpdateError("The downloaded program isn't a Windows executable.")

    cur = exe_path()
    folder = os.path.dirname(cur)
    tmp = os.path.join(folder, EXE_NAME + ".new")
    old = cur + ".old"
    try:
        with open(tmp, "wb") as f:
            f.write(new_exe)
        if os.path.exists(old):
            os.remove(old)
        os.rename(cur, old)          # Windows allows renaming a running exe
        try:
            os.rename(tmp, cur)
        except OSError:
            os.rename(old, cur)      # put the original back
            raise
    except OSError as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise UpdateError("Couldn't replace the program in %s (%s).\n"
                          "Download the new version from the releases page instead." % (folder, e))
    return cur


def relaunch(path):
    env = dict(os.environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"  # start the new exe as a fresh, independent process
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([path], cwd=os.path.dirname(path), env=env, close_fds=True, creationflags=flags)
