# Changelog

## 1.1.0 - 2026-12-13

Lookup only: no account, API key or download support.

### Removed
- Every command that needed a personal API key: `download`, `md5`, `updated`, `whoami`, and the `nxm://` handler (`register-nxm`, `unregister-nxm`, `handle-nxm`). The Nexus API policy limits personal keys to testing and personal use.

### Before you upgrade
- If you ran `register-nxm` on 1.0, run `unregister-nxm` with that version first. Otherwise Windows keeps sending `nxm://` links to a command that no longer exists.
- You can delete the key you saved in `NEXUS_API_KEY` or in the `nexus-mods/apikey` file. This version never reads it.

### Added
- `mod` and `files` accept a pasted Nexus link.
- `--json` on every command.
- Each listed file has a link to its own page in the JSON output.
- Offline tests, run on Linux and Windows.

### Changed
- Uses the documented endpoint, `https://api.nexusmods.com/v2/graphql`, and identifies itself by name and version.
- Stops when the API reports that the limit was reached, and never retries by itself.
- `--count` goes up to 80, the most the API returns per page.

### Fixed
- BBCode such as `[url=...]` and HTML entities no longer leak into summaries and descriptions.
- `--updated-after` uses UTC instead of the computer's time zone.
- An invalid date or count gives a clear message instead of a traceback.

## 1.0.0 - 2026-09-23

- First version.
