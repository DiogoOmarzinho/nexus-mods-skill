# Contributing

Run the tests before opening a pull request. They are offline and need only Python:

```
python -m unittest discover -s tests -v
```

A few rules keep the project small and within the [Nexus API policy](https://help.nexusmods.com/article/114-api-acceptable-use-policy):

- Standard library only, Python 3.8+.
- No API keys, logins, downloads or page scraping.
- One user question should cost a handful of requests. No crawling, no automatic retries.
- New behavior comes with a test that mocks the network.
- When you change the version, update `nexus.py`, `plugin.json` and `CHANGELOG.md` together.

For a bug, include the command you ran, its output and your Python version.
