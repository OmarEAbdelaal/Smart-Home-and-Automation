# morning-news

A personal podcast feed that points to real Arabic news bulletins, in playing order. The audio stays on each broadcaster's own server and belongs to them.

- Feed: https://raw.githubusercontent.com/OmarEAbdelaal/morning-news/main/feed.xml
- `build_feed.py` picks the newest bulletins. `.github/workflows/feed.yml` runs it every morning.
- `status.json` shows what the feed holds now.
