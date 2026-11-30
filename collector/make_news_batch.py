r"""Make a batch of NEWS REPORTS and rights-group reports for the events folder, from the links the Wikipedia finding
aids cite (each event's .links.txt).

    python -I -X utf8 tools\make_news_batch.py tools\batches\batch-05-news.jsonl [per_event=8]
Only well-known news and rights-group sites are taken (list below), at most `per_event` per event, spread over the
sites. Each report is saved in <event group>\news\ by collect.py (kind "news": the title, date and site are read from
the page itself). They are copyright of their publishers: private research copies, short quotes only."""
import glob, io, json, os, re, sys

ROOT = os.environ.get("KB_ROOT") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo-kb")
SITES = {  # site -> name used in the reference
    "bbc.co.uk": "BBC News", "bbc.com": "BBC News", "reuters.com": "Reuters", "aljazeera.com": "Al Jazeera",
    "theguardian.com": "The Guardian", "apnews.com": "Associated Press", "france24.com": "France 24", "dw.com": "Deutsche Welle",
    "npr.org": "NPR", "rferl.org": "Radio Free Europe/Radio Liberty", "hrw.org": "Human Rights Watch", "amnesty.org": "Amnesty International",
    "thehindu.com": "The Hindu", "indianexpress.com": "The Indian Express", "dawn.com": "Dawn", "hurriyetdailynews.com": "Hurriyet Daily News",
    "middleeasteye.net": "Middle East Eye", "cbc.ca": "CBC News", "swissinfo.ch": "SWI swissinfo.ch", "euronews.com": "Euronews",
    "un.org": "United Nations", "news.un.org": "UN News", "pewresearch.org": "Pew Research Center", "uscirf.gov": "US Commission on International Religious Freedom",
}
out, per = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 8
seen, items = set(), []
for f in sorted(glob.glob(os.path.join(ROOT, "11-events-and-news", "*", "*.links.txt"))):
    group = os.path.basename(os.path.dirname(f))
    event = os.path.basename(f)[len("wikipedia-"):-len(".links.txt")]
    by_site = {}
    for u in io.open(f, encoding="utf-8").read().split():
        if u.startswith("//"):
            u = "https:" + u
        m = re.match(r"https?://(?:www\.|news\.|edition\.)?([^/]+)/(.+)", u)
        if not m or "web.archive.org" in u or u in seen or re.search(r"\.(jpg|png|gif|mp4|pdf)$", u, re.I):
            continue
        host = m.group(1).lower()
        site = next((s for s in SITES if host == s or host.endswith("." + s)), None)
        if not site or len(m.group(2)) < 12:                 # a front page or a section, not a report
            continue
        by_site.setdefault(site, []).append(u)
    picked, k = [], 0
    while len(picked) < per and any(by_site.values()):       # one from each site in turn
        for site in list(by_site):
            if by_site[site] and len(picked) < per:
                picked.append((site, by_site[site].pop(0)))
    for site, u in picked:
        seen.add(u)
        slug = re.sub(r"[^a-z0-9]+", "-", u.split("//", 1)[1].lower()).strip("-")[:90].strip("-")
        items.append({"kind": "news", "folder": "11-events-and-news/%s/news" % group, "name": slug, "url": u, "publisher": SITES[site],
                      "why": "report cited for: " + event.replace("-", " ")})
with io.open(out, "w", encoding="utf-8", newline="\n") as h:
    for it in items:
        h.write(json.dumps(it, ensure_ascii=False) + "\n")
print(len(items), "reports ->", out)
