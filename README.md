# Nexus Mods skill for Claude Code

[![Tests](https://github.com/DiogoOmarzinho/nexus-mods-skill/actions/workflows/tests.yml/badge.svg)](https://github.com/DiogoOmarzinho/nexus-mods-skill/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Lets [Claude Code](https://claude.com/claude-code) look up mods on [Nexus Mods](https://www.nexusmods.com) for any game. It uses Nexus's public GraphQL API, so there is no account, no API key and no page scraping.

You can ask things like:

- *"find the most endorsed UI mods for Skyrim SE updated this year"*
- *"what does this mod need to work?"* (paste the Nexus link)
- *"my game was patched on Tuesday, which of these mods were updated since?"*
- *"which file should I download, and how big is it?"*

## Install

In Claude Code:

```
/plugin marketplace add DiogoOmarzinho/nexus-mods-skill
/plugin install nexus-mods@nexus-mods-skill
```

Or copy `plugins/nexus-mods/skills/nexus-mods` into `~/.claude/skills/`.

It needs Python 3.8 or newer and nothing else: one script, standard library only.

## What it can look up

| Command | What you get |
|---|---|
| `games` | The name Nexus uses for a game (`baldur` → `baldursgate3`) |
| `search` | Mods by name, category, author or update date, sorted by endorsements, downloads or date |
| `mod` | Version, author, dates, current files, and **requirements**: other mods, outside tools and DLC |
| `files` | Files with version, size, date and a direct link to each one's page |

Adult mods stay hidden unless you ask for them. Add `--json` to any command for machine-readable output.

The script also works without Claude:

```
$ cd plugins/nexus-mods/skills/nexus-mods/scripts
$ python nexus.py mod https://www.nexusmods.com/skyrimspecialedition/mods/12604

SkyUI  v6.12  [User Interface]
https://www.nexusmods.com/skyrimspecialedition/mods/12604
by SkyUI Team (uploaded by schlangster) | 511519 endorsements | 26937871 downloads | created 2017-10-01 | updated 2026-12-06 | status published

Summary: Elegant, PC-friendly interface mod with many advanced features. Upgraded with full support for all modern game versions.

Requirements:
  - Skyrim Script Extender (SKSE64) (Nexus mod 30379)
...
```

## What it doesn't do

- **Download mods.** You get the link and download from the mod page. Version 1.0 could download with a personal API key, but Nexus only allows those keys for testing and personal use, so 1.1 removed it. Downloads may come back if Nexus registers this project as an application.
- **Touch your account.** It can't endorse, comment or track.
- **Bulk collection.** It answers one question at a time, and stops when the API says the limit was reached.

Upgrading from 1.0 and used `register-nxm`? Run `unregister-nxm` with the old version first. See the [changelog](CHANGELOG.md).

## Data and AI

Whatever Claude looks up becomes part of your conversation and is handled under your own Claude account settings. The [Nexus Mods terms](https://help.nexusmods.com/article/18-terms-of-service) don't allow their data to be used for scraping or for training AI models. If your Claude plan has a setting that lets chats be used for training, turn it off before using this skill.

## Contributing

Bug reports and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) is short.

## License

[MIT](LICENSE). This is an unofficial community project, not affiliated with or endorsed by Nexus Mods or Anthropic.
