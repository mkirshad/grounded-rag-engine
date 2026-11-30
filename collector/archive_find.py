r"""Find PUBLIC-DOMAIN books on the Internet Archive (it keeps Project Gutenberg's typed texts as items ending in "gut").

    python -I -X utf8 tools\archive_find.py "creator words | title words" ...
Prints up to 6 items for each, typed Gutenberg texts first. Nothing is downloaded: the chosen identifiers go into a
batch for collect.py (kind "archive"). Only books published before 1929 (public domain) are to be chosen."""
import site, sys, time
sys.path.append(site.getusersitepackages())
import requests

UA = {"User-Agent": "kb-collector/1.0 (research library builder; one request at a time)"}
for arg in sys.argv[1:]:
    creator, title = [x.strip() for x in arg.split("|")]
    q = "title:(%s) AND creator:(%s) AND mediatype:texts" % (title, creator)
    r = requests.get("https://archive.org/advancedsearch.php", headers=UA, timeout=60, params={
        "q": q, "fl[]": ["identifier", "title", "year", "downloads", "language"], "rows": 40, "output": "json", "sort[]": "downloads desc"})
    docs = r.json()["response"]["docs"] if r.status_code == 200 else []
    docs.sort(key=lambda d: (not d["identifier"].endswith("gut"), -int(d.get("downloads", 0))))
    print("== %s | %s (%d found)" % (creator, title, len(docs)))
    for d in docs[:6]:
        print("   %-45s %-6s %-5s %s" % (d["identifier"], d.get("year", ""), str(d.get("language", ""))[:5], str(d.get("title"))[:70]))
    time.sleep(2)
