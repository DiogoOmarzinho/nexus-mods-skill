"""Offline tests: every network call is mocked."""
import contextlib
import importlib.util
import io
import json
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins/nexus-mods/skills/nexus-mods/scripts/nexus.py"
SPEC = importlib.util.spec_from_file_location("nexus", SCRIPT)
nexus = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(nexus)

GAME = {"game": {"id": "1704", "domainName": "skyrimspecialedition", "name": "Skyrim Special Edition"}}
FILES = {"modFiles": [
    {"fileId": 1, "name": "Old", "version": "1", "category": "OLD_VERSION", "sizeInBytes": "10", "date": 1, "description": ""},
    {"fileId": 2, "name": "Patch", "version": "2", "category": "OPTIONAL", "sizeInBytes": "2048", "date": 5, "description": None},
    {"fileId": 3, "name": "Main", "version": "2", "category": "MAIN", "sizeInBytes": "1048576", "date": 4,
     "description": "[url=https://example.test]Notes[/url]"}]}
MOD = {"mod": {
    "modId": 12604, "name": "SkyUI", "version": "6", "summary": "Menu &amp; HUD", "description": "[b]Hi[/b]",
    "author": "Team", "uploader": {"name": "up"}, "category": "User Interface", "endorsements": 1, "downloads": 2,
    "createdAt": "2017-10-01T00:00:00Z", "updatedAt": "2026-12-06T00:00:00Z", "adultContent": False,
    "status": "published", "modRequirements": {
        "nexusRequirements": {"nodes": [
            {"modId": "30379", "modName": "SKSE64", "externalRequirement": False, "url": "", "notes": ""},
            {"modId": "0", "modName": "Tool", "externalRequirement": True, "url": "https://example.test/tool", "notes": "new"}]},
        "dlcRequirements": [{"gameExpansion": {"name": "Dawnguard"}, "notes": None}]}}}
SEARCH = {"mods": {"totalCount": 1, "nodes": [
    {"modId": 12604, "name": "SkyUI", "summary": "a\nb", "endorsements": 1, "downloads": 2, "author": "Team",
     "updatedAt": "2026-12-06T00:00:00Z", "adultContent": False, "category": "User Interface", "version": "6"}]}}


def response(payload, headers=None):
    value = io.BytesIO(json.dumps(payload).encode())
    value.headers = headers or {}
    return value


class Base(unittest.TestCase):
    def setUp(self):
        nexus._RATE_STATE["until"] = 0

    def failure(self, fn):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            fn()
        return err.getvalue()

    def run_cli(self, argv, *answers):
        out = io.StringIO()
        with patch.object(nexus, "gql", side_effect=list(answers)) as call, contextlib.redirect_stdout(out):
            nexus.main(argv)
        return out.getvalue(), call


class TransportTests(Base):
    def test_identifies_itself_and_sends_no_credentials(self):
        with patch.object(nexus, "_open_url", return_value=response({"data": {"ok": 1}})) as send:
            self.assertEqual(nexus.gql("query { ok }"), {"ok": 1})
        req = send.call_args[0][0]
        headers = {k.lower(): v for k, v in req.header_items()}
        self.assertEqual(req.full_url, "https://api.nexusmods.com/v2/graphql")
        self.assertEqual(headers["application-name"], nexus.APP_NAME)
        self.assertEqual(headers["application-version"], nexus.APP_VERSION)
        self.assertFalse({"apikey", "authorization", "cookie"} & set(headers))

    def test_script_has_no_key_or_download_support(self):
        source = SCRIPT.read_text(encoding="utf-8").lower()
        for word in ("apikey", "nexus_api_key", "nxm", "winreg", "os.environ", "/v1"):
            self.assertNotIn(word, source)

    def test_429_stops_without_retry(self):
        error = HTTPError(nexus.GQL, 429, "limited", {"Retry-After": "120"}, io.BytesIO(b""))
        with patch.object(nexus.time, "time", return_value=1000), \
                patch.object(nexus, "_open_url", side_effect=error) as send:
            self.assertIn("No automatic retry", self.failure(lambda: nexus.gql("q")))
            self.assertIn("limit reached", self.failure(lambda: nexus.gql("q")))
            self.assertEqual(send.call_count, 1)
        self.assertEqual(nexus._RATE_STATE["until"], 1120)

    def test_quota_needs_every_known_allowance_empty(self):
        self.assertFalse(nexus.quota_exhausted({}))
        self.assertFalse(nexus.quota_exhausted({"x-rl-daily-remaining": "bad"}))
        self.assertFalse(nexus.quota_exhausted({"x-rl-daily-remaining": "0", "x-rl-hourly-remaining": "9"}))
        self.assertTrue(nexus.quota_exhausted({"x-rl-daily-remaining": "0", "x-rl-hourly-remaining": "0"}))

    def test_reset_formats_and_fallback(self):
        self.assertEqual(nexus.reset_epoch("1970-01-01T00:20:00Z"), 1200)
        self.assertEqual(nexus.reset_epoch("Thu, 01 Jan 1970 00:20:00 GMT"), 1200)
        with patch.object(nexus.time, "time", return_value=1000):
            nexus.observe_limits({"Retry-After": "garbage"}, throttled=True)
        self.assertEqual(nexus._RATE_STATE["until"], 4600)

    def test_network_http_and_graphql_errors_are_clean(self):
        for error in (URLError("x"), TimeoutError(), HTTPError(nexus.GQL, 500, "x", {}, io.BytesIO(b""))):
            with patch.object(nexus, "_open_url", side_effect=error):
                self.assertTrue(self.failure(lambda: nexus.gql("q")).startswith("ERROR:"))
        with patch.object(nexus, "_open_url", return_value=response({"errors": [{"message": "Unknown field"}]})):
            self.assertIn("Unknown field", self.failure(lambda: nexus.gql("q")))
        html_page = io.BytesIO(b"<html>")
        html_page.headers = {}
        with patch.object(nexus, "_open_url", return_value=html_page):
            self.assertIn("not JSON", self.failure(lambda: nexus.gql("q")))

    def test_redirects_need_plain_https(self):
        req = urllib.request.Request("https://api.nexusmods.com/x")
        follow = nexus.SafeRedirect().redirect_request
        self.assertEqual(follow(req, None, 302, "r", {}, "https://example.test/a").full_url, "https://example.test/a")
        for url in ("http://example.test/a", "https://user:pw@example.test/a"):
            with self.assertRaises(HTTPError):
                follow(req, None, 302, "r", {}, url)


class CommandTests(Base):
    def test_mod_table(self):
        out, _ = self.run_cli(["mod", "skyrimspecialedition", "12604", "--description"], GAME, MOD, FILES)
        for text in ("Menu & HUD", "SKSE64 (Nexus mod 30379)", "Tool (https://example.test/tool): new",
                     "DLC Dawnguard", "Description:\nHi", "1.0 MB"):
            self.assertIn(text, out)
        self.assertNotIn("OLD_VERSION", out)
        self.assertLess(out.index("MAIN"), out.index("OPTIONAL"))

    def test_mod_accepts_links(self):
        for link in ("https://www.nexusmods.com/skyrimspecialedition/mods/12604?tab=files",
                     "nexusmods.com/games/skyrimspecialedition/mods/12604"):
            out, call = self.run_cli(["mod", link, "--json"], GAME, MOD, FILES)
            self.assertEqual(json.loads(out)["requirements"][1]["url"], "https://example.test/tool")
            self.assertEqual(call.call_args_list[0][0][1], {"d": "skyrimspecialedition"})
            self.assertEqual(call.call_args_list[1][0][1], {"m": "12604", "g": "1704"})

    def test_mod_needs_an_id(self):
        self.assertIn("MOD_ID", self.failure(lambda: nexus.main(["mod", "skyrim"])))

    def test_missing_mod_and_game(self):
        with patch.object(nexus, "gql", side_effect=[GAME, {"mod": None}]):
            self.assertIn("not found", self.failure(lambda: nexus.main(["mod", "skyrim", "1"])))
        with patch.object(nexus, "gql", return_value={"game": None}):
            self.assertIn("games <name>", self.failure(lambda: nexus.main(["search", "nope"])))

    def test_files_all_and_json(self):
        out, _ = self.run_cli(["files", "skyrim", "1", "--all-files", "--json"], GAME, FILES)
        files = json.loads(out)
        self.assertEqual([f["file_id"] for f in files], [3, 2, 1])
        self.assertEqual(files[0]["description"], "Notes")

    def test_search_filters(self):
        out, call = self.run_cli(["search", "skyrim", "ui", "--updated-after", "2026-01-01", "--count", "5"], GAME, SEARCH)
        variables = call.call_args[0][1]
        self.assertEqual(variables["f"]["updatedAt"], [{"value": "1767225600", "op": "GTE"}])
        self.assertEqual(variables["f"]["adultContent"], [{"value": False, "op": "EQUALS"}])
        self.assertEqual(variables["n"], 5)
        self.assertIn("a b", out)

    def test_adult_is_opt_in(self):
        _, call = self.run_cli(["search", "skyrim", "--adult", "--json"], GAME, SEARCH)
        self.assertNotIn("adultContent", call.call_args[0][1]["f"])

    def test_bad_arguments(self):
        for argv in (["search", "g", "--count", "0"], ["search", "g", "--count", "81"],
                     ["search", "g", "--updated-after", "yesterday"]):
            self.assertIn("error", self.failure(lambda: nexus.main(argv)))

    def test_games_and_empty_table(self):
        out, _ = self.run_cli(["games", "x"], {"games": {"nodes": []}})
        self.assertIn("nothing found", out)


class TextTests(unittest.TestCase):
    def test_plain(self):
        raw = "[size=4][b]T[/b][/size]<br />[list][*]one[/*][*]two[/*][/list][img]https://x.test/a.png[/img] a &lt; b [1.5]"
        self.assertEqual(nexus.plain(raw), "T\n\n- one\n- two a < b [1.5]")
        self.assertEqual(nexus.plain(None), "")


class ManifestTests(unittest.TestCase):
    def test_versions_match(self):
        plugin = json.loads((ROOT / "plugins/nexus-mods/.claude-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["version"], nexus.APP_VERSION)
        self.assertIn(f"## {nexus.APP_VERSION}", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
