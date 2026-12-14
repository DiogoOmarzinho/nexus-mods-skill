#!/usr/bin/env python3
"""Nexus Mods lookup helper (standard library only).

Read-only queries against the public Nexus Mods GraphQL API. No account, API
key or login is used, and no files are downloaded: people download from the
mod page themselves.
"""
import argparse
import calendar
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

APP_NAME = "claude-nexus-mods-skill"
APP_VERSION = "1.1.0"
GQL = "https://api.nexusmods.com/v2/graphql"
SITE = "https://www.nexusmods.com"
UA = f"{APP_NAME}/{APP_VERSION}"

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------- helpers

def die(msg, code=1):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


# Memory only: each run starts fresh, and other API clients are invisible here.
_RATE_STATE = {"until": 0}


def reset_epoch(value):
    """Accept epoch seconds, ISO timestamps and HTTP dates from API headers."""
    try:
        return float(value)
    except (TypeError, ValueError):
        pass
    try:
        date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        try:
            date = parsedate_to_datetime(str(value))
        except (TypeError, ValueError, OverflowError):
            return None
    if date is None:
        return None
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    return date.timestamp()


def quota_exhausted(headers):
    def remaining(name):
        try:
            return int(headers.get("x-rl-" + name + "-remaining"))
        except (TypeError, ValueError):
            return None
    known = [n for n in (remaining("daily"), remaining("hourly")) if n is not None]
    # Either allowance is enough to keep going, so stop only when none is left.
    return bool(known) and all(n <= 0 for n in known)


def observe_limits(headers, throttled=False):
    h = {k.lower(): v for k, v in headers.items()}
    if not throttled and not quota_exhausted(h):
        return
    now = time.time()
    until = None
    retry = h.get("retry-after")
    if retry is not None:
        try:
            until = now + max(0, int(retry))
        except ValueError:
            until = reset_epoch(retry)
    if until is None:
        resets = [reset_epoch(h.get("x-rl-" + period + "-reset")) for period in ("hourly", "daily")]
        future = [r for r in resets if r is not None and r > now]
        until = min(future) if future else now + 3600
    _RATE_STATE["until"] = max(now + 1, until)


def check_limits():
    until = _RATE_STATE["until"]
    if until > time.time():
        when = datetime.fromtimestamp(until, timezone.utc).isoformat()
        die(f"Nexus API limit reached; wait until {when} before trying again. No automatic retry.")


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        destination = urllib.parse.urlsplit(newurl)
        if destination.scheme != "https" or destination.username or destination.password:
            raise urllib.error.HTTPError(req.full_url, code, "Redirect refused", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_url(req, timeout):
    return urllib.request.build_opener(SafeRedirect()).open(req, timeout=timeout)


def gql(query, variables=None):
    check_limits()
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    req = urllib.request.Request(GQL, data=body, headers={
        "User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json",
        "Application-Name": APP_NAME, "Application-Version": APP_VERSION})
    try:
        with _open_url(req, timeout=60) as r:
            observe_limits(r.headers)
            res = json.load(r)
    except urllib.error.HTTPError as e:
        observe_limits(e.headers or {}, throttled=e.code == 429)
        e.close()
        if e.code == 429:
            check_limits()
        die(f"HTTP {e.code} from the Nexus API. No automatic retry.")
    except (urllib.error.URLError, TimeoutError):
        die("network error talking to the Nexus API. No automatic retry.")
    except ValueError:
        die("the Nexus API returned something that is not JSON.")
    if res.get("errors"):
        die("GraphQL: " + " | ".join(e.get("message", "?") for e in res["errors"]))
    return res["data"]


def fmt_size(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def fmt_date(v):
    if v is None:
        return "?"
    if isinstance(v, (int, float)) or str(v).isdigit():
        return time.strftime("%Y-%m-%d", time.gmtime(int(v)))
    return str(v)[:10]


def plain(text):
    """Turn the BBCode/HTML mix used on Nexus into readable text."""
    text = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.I)
    text = re.sub(r"\[(img|youtube)[^\]]*\].*?\[/\1\]", " ", text, flags=re.I | re.S)
    text = re.sub(r"\s*\[\*\]\s*", "\n- ", text.replace("[/*]", "").replace("﻿", ""))
    text = re.sub(r"\[/?(?:url|b|i|u|s|size|color|font|center|left|right|quote|code|spoiler|list|line|heading)"
                  r"(?:=[^\]]*)?\]", "", text, flags=re.I)
    text = html.unescape(re.sub(r"</?[a-z][^>]*>", " ", text, flags=re.I))
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\s*\n\s*\n\s*", "\n\n", text).strip()


def one_line(text):
    return re.sub(r"\s+", " ", plain(text)).strip()


def mod_url(domain, mod_id, file_id=None):
    base = f"{SITE}/{domain}/mods/{mod_id}"
    return f"{base}?tab=files&file_id={file_id}" if file_id else base


def resolve_game(game):
    """Accept a domain name (skyrimspecialedition) or a numeric id; return (id, domain, name)."""
    if str(game).isdigit():
        g = gql("query($id:ID){ game(id:$id){ id name domainName } }", {"id": str(game)})["game"]
    else:
        g = gql("query($d:String){ game(domainName:$d){ id name domainName } }", {"d": game.lower()})["game"]
    if not g:
        die(f"game '{game}' not found on Nexus. Use `games <name>` to find its domain name.")
    return int(g["id"]), g["domainName"], g["name"]


def resolve_target(a):
    """Accept `GAME MOD_ID` or a pasted mod page link; return (game, mod_id)."""
    m = re.match(r"(?:https?://)?(?:www\.)?nexusmods\.com/(?:games/)?([a-z0-9_-]+)/mods/(\d+)", a.game, re.I)
    if m:
        return m.group(1), int(m.group(2))
    if a.mod_id is None:
        die("give GAME and MOD_ID, or a https://www.nexusmods.com/<game>/mods/<id> link.")
    return a.game, a.mod_id


def print_table(rows, cols):
    if not rows:
        print("(nothing found)")
        return
    widths = [min(70, max(len(c), *(len(str(r.get(c, ""))) for r in rows))) for c in cols]
    print("  ".join(c.ljust(w) for c, w in zip(cols, widths)).rstrip())
    for r in rows:
        print("  ".join(str(r.get(c, ""))[:w].ljust(w) for c, w in zip(cols, widths)).rstrip())


def print_json(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- commands

def cmd_games(a):
    d = gql("query($f:GamesSearchFilter){ games(filter:$f, count:25){ nodes{ id name domainName } } }",
            {"f": {"name": [{"value": a.name, "op": "WILDCARD"}]}})
    rows = [{"id": g["id"], "domain": g["domainName"], "name": g["name"]} for g in d["games"]["nodes"]]
    if a.json:
        return print_json(rows)
    print_table(rows, ["id", "domain", "name"])


def cmd_search(a):
    _, domain, gname = resolve_game(a.game)
    f = {"gameDomainName": [{"value": domain, "op": "EQUALS"}]}
    if a.term:
        f["name"] = [{"value": a.term, "op": "WILDCARD"}]
    if a.category:
        f["categoryName"] = [{"value": a.category, "op": "EQUALS"}]
    if a.author:
        f["author"] = [{"value": a.author, "op": "WILDCARD"}]
    if a.updated_after:
        # the API wants a unix timestamp as a string
        f["updatedAt"] = [{"value": str(a.updated_after), "op": "GTE"}]
    if not a.adult:
        f["adultContent"] = [{"value": False, "op": "EQUALS"}]
    q = """query($f:ModsFilter, $s:[ModsSort!], $n:Int, $o:Int){ mods(filter:$f, sort:$s, count:$n, offset:$o){
             totalCount nodes{ modId name summary endorsements downloads updatedAt adultContent category version author } } }"""
    d = gql(q, {"f": f, "s": [{a.sort: {"direction": "DESC"}}], "n": a.count, "o": a.offset})["mods"]
    rows = [{"id": m["modId"], "name": m["name"], "author": m["author"], "version": m["version"],
             "category": m["category"], "endorsements": m["endorsements"], "downloads": m["downloads"],
             "updated": fmt_date(m["updatedAt"]), "adult": bool(m["adultContent"]),
             "summary": one_line(m["summary"]), "url": mod_url(domain, m["modId"])} for m in d["nodes"]]
    if a.json:
        return print_json({"game": domain, "total": d["totalCount"], "mods": rows})
    print(f"{gname} ({domain}) - {d['totalCount']} matches, showing {len(rows)} sorted by {a.sort}"
          + ("" if a.adult else " (adult content hidden; --adult to include)"))
    for r in rows:
        r["18+"] = "x" if r["adult"] else ""
    print_table(rows, ["id", "endorsements", "updated", "18+", "category", "name", "summary"])


def fetch_files(gid, domain, mod_id, all_files):
    files = gql("""query($m:ID!,$g:ID!){ modFiles(modId:$m, gameId:$g){ fileId name version category
                     sizeInBytes date description } }""", {"m": str(mod_id), "g": str(gid)})["modFiles"] or []
    order = {"MAIN": 0, "UPDATE": 1, "OPTIONAL": 2, "MISCELLANEOUS": 3, "OLD_VERSION": 4, "ARCHIVED": 5}
    if not all_files:
        files = [f for f in files if f["category"] not in ("OLD_VERSION", "ARCHIVED", "DELETED")]
    files.sort(key=lambda f: (order.get(f["category"], 9), -int(f["date"] or 0)))
    return [{"file_id": f["fileId"], "category": f["category"], "version": f["version"],
             "size_bytes": int(f["sizeInBytes"] or 0), "size": fmt_size(f["sizeInBytes"]),
             "date": fmt_date(f["date"]), "name": f["name"], "description": one_line(f["description"]),
             "url": mod_url(domain, mod_id, f["fileId"])} for f in files]


def print_files(files, domain, mod_id, all_files):
    print("Files" + ("" if all_files else " (old versions hidden; --all-files to show)") + ":")
    print_table(files, ["file_id", "category", "version", "size", "date", "name", "description"])
    print(f"\nPage to download from: {mod_url(domain, mod_id)}?tab=files")


def cmd_mod(a):
    game, mod_id = resolve_target(a)
    gid, domain, _ = resolve_game(game)
    q = """query($m:ID!,$g:ID!){ mod(modId:$m, gameId:$g){ modId name version summary description author
             uploader{ name } category endorsements downloads createdAt updatedAt adultContent status
             modRequirements{ nexusRequirements{ nodes{ modId modName externalRequirement url notes } }
                              dlcRequirements{ gameExpansion{ name } notes } } } }"""
    m = gql(q, {"m": str(mod_id), "g": str(gid)})["mod"]
    if not m:
        die(f"mod {mod_id} not found for {domain} (it may be hidden or deleted).")
    req = m.get("modRequirements") or {}
    reqs = [{"name": r["modName"], "mod_id": None if r["externalRequirement"] else r["modId"],
             "url": r["url"] if r["externalRequirement"] else mod_url(domain, r["modId"]),
             "notes": one_line(r.get("notes"))} for r in (req.get("nexusRequirements") or {}).get("nodes") or []]
    dlc = [{"name": (r.get("gameExpansion") or {}).get("name"), "notes": one_line(r.get("notes"))}
           for r in req.get("dlcRequirements") or []]
    files = fetch_files(gid, domain, mod_id, a.all_files)
    info = {"id": m["modId"], "name": m["name"], "version": m["version"], "category": m["category"],
            "adult": bool(m["adultContent"]), "status": m["status"], "author": m["author"],
            "uploader": (m.get("uploader") or {}).get("name"), "endorsements": m["endorsements"],
            "downloads": m["downloads"], "created": fmt_date(m["createdAt"]), "updated": fmt_date(m["updatedAt"]),
            "url": mod_url(domain, m["modId"]), "summary": one_line(m["summary"]),
            "requirements": reqs, "dlc": dlc, "files": files}
    if a.description:
        info["description"] = plain(m["description"])
    if a.json:
        return print_json(info)

    print(f"{info['name']}  v{info['version']}  [{info['category']}]" + ("  ADULT" if info["adult"] else ""))
    print(info["url"])
    print(f"by {info['author']} (uploaded by {info['uploader']}) | {info['endorsements']} endorsements | "
          f"{info['downloads']} downloads | created {info['created']} | updated {info['updated']} | "
          f"status {info['status']}")
    print(f"\nSummary: {info['summary']}")
    if reqs or dlc:
        print("\nRequirements:")
        for r in reqs:
            where = f"Nexus mod {r['mod_id']}" if r["mod_id"] else r["url"]
            print(f"  - {r['name']} ({where})" + (f": {r['notes']}" if r["notes"] else ""))
        for r in dlc:
            print(f"  - DLC {r['name']}" + (f": {r['notes']}" if r["notes"] else ""))
    if a.description:
        text = info["description"]
        print("\nDescription:\n" + text[:6000])
        if len(text) > 6000:
            print(f"[cut at 6000 of {len(text)} characters; --json has the full text]")
    print()
    print_files(files, domain, mod_id, a.all_files)


def cmd_files(a):
    game, mod_id = resolve_target(a)
    gid, domain, _ = resolve_game(game)
    files = fetch_files(gid, domain, mod_id, a.all_files)
    if a.json:
        return print_json(files)
    print_files(files, domain, mod_id, a.all_files)


# ---------------------------------------------------------------- main

def date_arg(value):
    try:
        return calendar.timegm(time.strptime(value, "%Y-%m-%d"))
    except ValueError:
        raise argparse.ArgumentTypeError("use YYYY-MM-DD")


def count_arg(value):
    # The API silently caps a page at 80 results.
    if not value.isdigit() or not 1 <= int(value) <= 80:
        raise argparse.ArgumentTypeError("use a number from 1 to 80 (--offset gets the next page)")
    return int(value)


def build_parser():
    p = argparse.ArgumentParser(description="Look up games and mods on Nexus Mods (read-only, no account needed)")
    p.add_argument("--version", action="version", version=f"%(prog)s {APP_VERSION}")
    sp = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print JSON instead of a table")

    s = sp.add_parser("games", parents=[common], help="find a game's domain name")
    s.add_argument("name")
    s.set_defaults(fn=cmd_games)

    s = sp.add_parser("search", parents=[common], help="search mods of a game")
    s.add_argument("game")
    s.add_argument("term", nargs="?")
    s.add_argument("--category")
    s.add_argument("--author")
    s.add_argument("--updated-after", type=date_arg, metavar="YYYY-MM-DD")
    s.add_argument("--sort", default="endorsements",
                   choices=["endorsements", "downloads", "uniqueDownloads", "updatedAt", "createdAt", "relevance", "name"])
    s.add_argument("--count", type=count_arg, default=25, help="1 to 80 (default 25)")
    s.add_argument("--offset", type=int, default=0)
    s.add_argument("--adult", action="store_true", help="include adult content")
    s.set_defaults(fn=cmd_search)

    for name, fn, text in (("mod", cmd_mod, "details, requirements and files of a mod"),
                           ("files", cmd_files, "list a mod's files")):
        s = sp.add_parser(name, parents=[common], help=text)
        s.add_argument("game", help="game domain name or id, or a mod page link")
        s.add_argument("mod_id", nargs="?", type=int)
        s.add_argument("--all-files", action="store_true", help="include old versions")
        if name == "mod":
            s.add_argument("--description", action="store_true", help="include the full description")
        s.set_defaults(fn=fn)
    return p


def main(argv=None):
    a = build_parser().parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
