"""Builds feed.xml: this morning's real Arabic bulletins, in playing order.

The audio stays on each broadcaster's own server. This file only links to it.
"""
import datetime as dt
import email.utils as eu
import json
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

IT = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
UTC = dt.timezone.utc
DUBAI = dt.timezone(dt.timedelta(hours=4))
BASE = "https://raw.githubusercontent.com/OmarEAbdelaal/morning-news/main/"

AJ = ("الجزيرة", "https://www.omnycontent.com/d/playlist/9c074afa-3313-47e8-b802-a9f900789975/39b6c830-709a-4d93-96aa-ad0b016b412b/13dae36f-3099-43f1-8fc8-ad0b016bb390/podcast.rss")
AAA = ("الشرق الأوسط", "https://www.spreaker.com/show/5453734/episodes/feed")
BBC = ("بي بي سي عربي", "https://podcasts.files.bbci.co.uk/p0h6d6nm.rss")


def get(url, rng=None):
    headers = {"User-Agent": "morning-news-feed/1.0"}
    if rng:
        headers["Range"] = rng
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=40)


def seconds(text):
    total = 0
    for part in (text or "0").strip().split(":"):
        total = total * 60 + int(float(part or 0))
    return total


def episodes(source):
    name, url = source
    out = []
    with get(url) as r:
        root = ET.fromstring(r.read())
    for item in root.iter("item"):
        enc = item.find("enclosure")
        if enc is None:
            continue
        out.append({
            "source": name,
            "title": " ".join((item.findtext("title") or "").split()),
            "date": eu.parsedate_to_datetime(item.findtext("pubDate")).astimezone(UTC),
            "seconds": seconds(item.findtext(IT + "duration")),
            "url": enc.get("url"),
            "length": enc.get("length") or "0",
            "guid": (item.findtext("guid") or enc.get("url")).strip(),
        })
    return sorted(out, key=lambda e: e["date"], reverse=True)


def choose(aj, aaa, bbc, now):
    """Al Jazeera bulletin, then Asharq Al-Awsat. BBC only when Asharq Al-Awsat has nothing from today."""
    def fresh(eps, hours):
        return [e for e in eps if now - dt.timedelta(hours=hours) <= e["date"] <= now][:1]
    today = [e for e in aaa if e["date"].astimezone(DUBAI).date() == now.astimezone(DUBAI).date()][:1]
    return fresh(aj, 30) + (today or fresh(bbc, 72))


def audio_ok(ep):
    try:
        with get(ep["url"], "bytes=0-1023") as r:
            kind = r.headers.get("Content-Type", "")
            size = (r.headers.get("Content-Range") or "").rpartition("/")[2]
            if size.isdigit():
                ep["length"] = size
            return kind.startswith("audio/") and len(r.read(1024)) > 0
    except Exception as err:
        print("audio failed:", ep["source"], err)
        return False


def render(picked):
    items = []
    # Same day's items get dates one minute apart, so date order equals playing order.
    if picked:
        first = max(e["date"] for e in picked) - dt.timedelta(minutes=len(picked) - 1)
    for n, e in enumerate(picked):
        when = first + dt.timedelta(minutes=n)
        items.append(f"""<item>
<title>{escape(e['source'] + ': ' + e['title'])}</title>
<guid isPermaLink="false">{escape(e['guid'])}</guid>
<pubDate>{eu.format_datetime(when)}</pubDate>
<itunes:duration>{e['seconds']}</itunes:duration>
<enclosure url={quoteattr(e['url'])} length="{e['length']}" type="audio/mpeg"/>
</item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
<channel>
<title>أخبار الصباح</title>
<link>https://github.com/OmarEAbdelaal/morning-news</link>
<language>ar</language>
<description>قائمة شخصية تشير إلى نشرات الجزيرة والشرق الأوسط وبي بي سي عربي على خوادمها الأصلية. الحقوق لأصحابها.</description>
<itunes:author>أخبار الصباح</itunes:author>
<itunes:block>Yes</itunes:block>
{chr(10).join(reversed(items))}
</channel>
</rss>
"""


def collect():
    now = dt.datetime.now(UTC)
    got, status = {}, {"day": str(now.astimezone(DUBAI).date()),
                       "checked": now.astimezone(DUBAI).isoformat(timespec="minutes"), "sources": {}}
    for source in (AJ, AAA, BBC):
        try:
            got[source[0]] = episodes(source)
            status["sources"][source[0]] = {
                "last_times_dubai": [e["date"].astimezone(DUBAI).strftime("%a %d %b %H:%M") for e in got[source[0]][:14]]}
        except Exception as err:
            got[source[0]] = []
            status["sources"][source[0]] = {"error": str(err)}
    picked = [e for e in choose(got[AJ[0]], got[AAA[0]], got[BBC[0]], now) if audio_ok(e)]
    status["playing"] = [{"source": e["source"], "title": e["title"], "seconds": e["seconds"], "bytes": e["length"]} for e in picked]
    status["minutes"] = round(sum(e["seconds"] for e in picked) / 60, 1)
    return picked, status


def main():
    """No argument: publish what is newest now. "wait": the morning run, which publishes once a day.

    Asharq Al-Awsat comes out at 07:00 Dubai, Sunday to Thursday. The morning run waits for it until 07:40.
    One change a day keeps the phone's queue short and in order.
    """
    wait = sys.argv[1:] == ["wait"]
    while True:
        local = dt.datetime.now(DUBAI)
        if wait:
            try:
                old = json.load(open("status.json", encoding="utf-8"))
            except FileNotFoundError:
                old = {}
            if old.get("final_for") == str(local.date()):
                return print("Today's feed is already out.")
            if local.hour >= 11:
                return print("Too late in the day for a morning feed.")
        picked, status = collect()
        weekend = local.weekday() in (4, 5)  # Friday, Saturday
        has_main = any(e["source"] == AAA[0] for e in picked)
        minute = local.hour * 60 + local.minute
        ready = has_main or (weekend and minute >= 6 * 60) or minute >= 7 * 60 + 40
        if not wait or (ready and picked):
            break
        if minute >= 9 * 60:
            sys.exit("No fresh bulletin found: the previous feed is kept.")
        time.sleep(60)
    print(json.dumps(status, ensure_ascii=False, indent=1))
    if not picked:
        sys.exit("No fresh bulletin found: the previous feed is kept.")
    if wait:
        status["final_for"] = status["day"]
    open("feed.xml", "w", encoding="utf-8").write(render(picked))
    json.dump(status, open("status.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
