r"""Turn a "folder | Wikipedia title | why" list into a batch for collect.py, checking that every article exists.

    python -I -X utf8 tools\make_wiki_batch.py tools\batches\_wiki_candidates.txt tools\batches\batch-01-wikipedia.jsonl
Articles that do not exist are printed with the nearest titles the search finds (fix the list and run again)."""
import io, json, re, site, sys, time, unicodedata
sys.path.append(site.getusersitepackages())
import requests

UA = {"User-Agent": "kb-collector/1.0 (research library builder; one request at a time)"}
API = "https://en.wikipedia.org/w/api.php"
rows = [[c.strip() for c in l.split("|")] for l in io.open(sys.argv[1], encoding="utf-8") if l.strip() and not l.startswith("#")]
titles = [r[1] for r in rows]
found = {}
for i in range(0, len(titles), 40):
    for attempt in range(8):
        r = requests.get(API, headers=UA, timeout=60, params={"action": "query", "format": "json", "redirects": 1,
                                                              "titles": "|".join(titles[i:i + 40]), "prop": "info"})
        if r.status_code == 200:
            break
        time.sleep(30 * (attempt + 1))                   # the site says slow down: wait and ask again
    q = r.json()["query"]
    m = {t: t for t in titles[i:i + 40]}
    for n in q.get("normalized", []):
        m[n["from"]] = n["to"]
    red = {r["from"]: r["to"] for r in q.get("redirects", [])}
    pages = {p["title"]: p for p in q["pages"].values()}
    for t in titles[i:i + 40]:
        x = red.get(m[t], m[t])
        p = pages.get(x)
        found[t] = (x, p.get("length", 0)) if p and "missing" not in p else None
    time.sleep(5)


def slug(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    return "wikipedia-" + re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:70]


missing = 0
with io.open(sys.argv[2], "w", encoding="utf-8", newline="\n") as h:
    for folder, t, why in rows:
        if not found[t]:
            try:
                s = requests.get(API, headers=UA, timeout=60, params={"action": "query", "format": "json", "list": "search",
                                                                      "srsearch": t, "srlimit": 4}).json()
                near = " ; ".join(x["title"] for x in s["query"]["search"])
            except Exception:
                near = "(search busy: try again)"
            print("MISSING %s -> %s" % (t, near))
            missing += 1
            time.sleep(5)
            continue
        real, length = found[t]
        if real != t or length < 3000:
            print("note    %s -> %s (%d bytes)" % (t, real, length))
        h.write(json.dumps({"kind": "wiki", "folder": folder, "name": slug(real), "title": real, "why": why}, ensure_ascii=False) + "\n")
print("%d of %d articles found; %d missing" % (len(rows) - missing, len(rows), missing))
