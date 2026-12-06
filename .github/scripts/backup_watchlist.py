"""Nightly backup of the watchlist from Firestore into backups/.

Writes the same JSON shape as the app's Export button, so any file here can
be restored with the app's Import button.

Signs in the same way the app does (Firebase anonymous auth, using the
app's public web API key), reads watchlist/progress, then deletes the
throwaway anonymous account so they don't pile up. Standard library only.
"""
import datetime
import json
import os
import pathlib
import sys
import urllib.request

API_KEY = "AIzaSyBrmKXcXeLMVPMDa8eR0h9ryWCsdZvKIEk"   # public web key, same as index.html
PROJECT = "hussain-watchlist"
DOC_URL = (f"https://firestore.googleapis.com/v1/projects/{PROJECT}"
           "/databases/(default)/documents/watchlist/progress")
OUT_DIR = pathlib.Path(os.environ.get("BACKUP_DIR", "backups"))
KEEP = 30                       # newest backups kept; the fullest one is always kept too
FIELDS = ["statuses", "custom", "cache", "overrides", "deleted", "meta"]   # = app's Export


def call(url, body=None, token=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def plain(v):
    """Firestore REST typed value -> plain JSON value."""
    (kind, x), = v.items()
    if kind == "mapValue":
        return {k: plain(y) for k, y in x.get("fields", {}).items()}
    if kind == "arrayValue":
        return [plain(y) for y in x.get("values", [])]
    if kind == "integerValue":
        return int(x)
    if kind == "nullValue":
        return None
    return x                    # string, double, boolean, timestamp


def titles(d):
    return len(d.get("statuses", {})) + len(d.get("custom", []))


def main():
    auth = call(f"https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={API_KEY}",
                {"returnSecureToken": True})
    token = auth["idToken"]
    try:
        doc = call(DOC_URL, token=token)
    finally:
        try:
            call(f"https://identitytoolkit.googleapis.com/v1/accounts:delete?key={API_KEY}",
                 {"idToken": token})
        except Exception as e:                       # cleanup only; never fail the backup
            print("note: could not delete temp account:", e)

    fields = doc.get("fields", {})
    data = {k: plain(fields[k]) for k in FIELDS if k in fields}
    data.setdefault("statuses", {})
    data.setdefault("custom", [])

    OUT_DIR.mkdir(exist_ok=True)
    files = sorted(OUT_DIR.glob("watchlist-*.json"))
    if files and json.loads(files[-1].read_text()) == data:
        print("No change since", files[-1].name, "- nothing to save.")
        return

    day = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    out = OUT_DIR / f"watchlist-{day}.json"
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"Saved {out} ({titles(data)} titles)")

    if files and titles(data) < titles(json.loads(files[-1].read_text())) * 0.5:
        print("::warning::Watchlist shrank by more than half since the last backup. "
              "Older backups are kept; restore one with the app's Import button if this was not intended.")

    # prune: keep the newest KEEP files, plus the fullest one ever saved
    files = sorted(OUT_DIR.glob("watchlist-*.json"))
    fullest = max(files, key=lambda f: titles(json.loads(f.read_text())))
    for f in files[:-KEEP]:
        if f != fullest:
            f.unlink()
            print("Pruned", f.name)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("::error::Backup failed:", e)
        sys.exit(1)
