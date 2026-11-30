r"""Collect sources into the Secularism KB, each WITH ITS FULL REFERENCE (README rule 1).

    python -I -X utf8 tools\collect.py tools\batches\<batch>.jsonl

One JSON object per line in the batch file:
  {"kind": "wiki",      "folder": "...", "name": "slug", "title": "Wikipedia article title", "why": "..."}
  {"kind": "gutenberg", "folder": "...", "name": "slug", "id": 3300, "title": "...", "author": "...", "year": "1776", "why": "..."}
  {"kind": "url",       "folder": "...", "name": "slug", "url": "https://...", "title": "...", "author": "...", "year": "...",
                        "publisher": "...", "licence": "...", "doi": "", "why": "...", "must_contain": "optional words"}
  {"kind": "data",      "folder": ".../data", "name": "slug", "ext": "csv", "url": "https://...", ...the same reference fields...}
For every item it saves the original (.pdf / .html) and a clean .txt beside it, adds a row to the folder's
Sources-*.md and a line to SOURCES.tsv. An item that fails is written to tools\batches\<batch>.failed.tsv (never
dropped silently). Items already in SOURCES.tsv are skipped, so a batch can be run again.
Wikipedia pages are FINDING AIDS (dates, names, links to the primary sources): the paper cites the primary source.
"""
import datetime, hashlib, io, json, os, re, site, sys, time
sys.path.append(site.getusersitepackages())
import requests

ROOT = os.environ.get("KB_ROOT") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo-kb")
UA = {"User-Agent": "kb-collector/1.0 (research library builder; one request at a time)"}
TODAY = datetime.date.today().isoformat()
MAX = 95_000_000


_last = {}
QUICK = "--quick" in sys.argv                              # give up fast on dead links (use for news batches)
GAP = {"wikipedia.org": 4.0, "wikisource.org": 4.0, "gutenberg.org": 3.0, "archive.org": 2.5}      # polite seconds between requests to one site (default 1.5)


def get(url, **kw):
    """One polite request: a fixed gap per site, and wait as long as the site asks (Retry-After) when it says slow down."""
    host = url.split("/")[2]
    gap = next((g for h, g in GAP.items() if host.endswith(h)), 1.5)
    err = None
    tries, limit = (2, 30) if QUICK else (6, 90)            # --quick: news links are often dead; do not wait minutes on each
    for attempt in range(tries):
        wait = _last.get(host, 0) + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        try:
            r = requests.get(url, headers=UA, timeout=limit, **kw)
            _last[host] = time.time()
            if r.status_code in (429, 503) and attempt < tries - 1:
                ra = r.headers.get("retry-after", "")
                time.sleep(min(300, (int(ra) if ra.isdigit() else 10) + 15 * (attempt + 1)))
                continue
            return r
        except requests.RequestException as e:
            err = e
            time.sleep(10)
    raise RuntimeError("network: %r" % err)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def size(n):
    return "%.1f MB" % (n / 1e6) if n >= 1e6 else "%d KB" % max(1, n // 1000)


def cell(s):
    return " ".join(str(s or "").replace("|", "/").split())      # one line: no line breaks, tabs or runs of spaces inside a cell


def known():
    f = os.path.join(ROOT, "SOURCES.tsv")
    return {l.split("\t")[0] for l in io.open(f, encoding="utf-8").read().split("\n")[1:] if l.strip()}


def record(it, rel, nbytes, digest, url):
    """One row in the folder's Sources-*.md and one line in SOURCES.tsv."""
    folder = it["folder"].split("/")[0]
    md = os.path.join(ROOT, folder, "Sources-%s.md" % folder)
    row = "| %s |\n" % " | ".join(cell(x) for x in (
        "`%s`" % rel.split("/", 1)[1], it.get("title"), it.get("author"), it.get("year"), it.get("publisher"), url,
        it.get("doi"), TODAY, it.get("licence"), size(nbytes), it.get("why")))
    io.open(md, "a", encoding="utf-8", newline="\n").write(row)
    io.open(os.path.join(ROOT, "SOURCES.tsv"), "a", encoding="utf-8", newline="\n").write("\t".join(cell(x).replace("\t", " ") for x in (
        rel, url, it.get("title"), it.get("author"), it.get("year"), TODAY, it.get("licence"), digest)) + "\n")


def save(rel, data):
    p = os.path.join(ROOT, rel.replace("/", os.sep))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    open(p, "wb").write(data)
    return len(data)


def html_text(b):
    from bs4 import BeautifulSoup
    s = BeautifulSoup(b, "lxml")
    for t in s(["script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg", "iframe"]):
        t.decompose()
    main = s.find("article") or s.find("main") or s.body or s
    out = []
    for el in main.find_all(["h1", "h2", "h3", "h4", "p", "li", "blockquote", "td", "pre"]):
        t = re.sub(r"\s+", " ", el.get_text(" ", strip=True))
        if not t:
            continue
        out.append(("# " + t) if el.name in ("h1", "h2", "h3", "h4") else t)
    text = "\n\n".join(out)
    # old pages keep their text in bare <div>/<font>/<br> lines: if the tags above caught under 60% of it, take every line
    lines = [re.sub(r"[ \t\xa0]+", " ", l).strip() for l in main.get_text("\n").split("\n")]
    plain = "\n".join(l for l in lines if l)
    return text if len(text) >= 0.6 * len(plain) else plain


def pdf_text(b):
    import fitz
    doc = fitz.open(stream=b, filetype="pdf")
    return "\n\n".join("[p %d]\n%s" % (n + 1, pg.get_text().strip()) for n, pg in enumerate(doc))


def head(it, url):
    return "Title: %s\nAuthor: %s\nYear: %s\nSource: %s\nRetrieved: %s\nLicence: %s\n\n" % (
        it.get("title", ""), it.get("author", ""), it.get("year", ""), url, TODAY, it.get("licence", ""))


def do_wiki(it):
    lang = it.get("lang", "en")
    site_ = it.get("site", "wikipedia")                     # "wikisource": the text of a law, treaty or old book
    api = "https://%s.%s.org/w/api.php" % (lang, site_)
    j = get(api, params={"action": "query", "format": "json", "redirects": 1, "titles": it["title"], "prop": "extracts|revisions|info",
                         "explaintext": 1, "exsectionformat": "wiki", "rvprop": "ids|timestamp", "inprop": "url"}).json()
    page = next(iter(j["query"]["pages"].values()))
    if "missing" in page or not page.get("extract"):
        raise RuntimeError("no such Wikipedia article: %s" % it["title"])
    rev = page["revisions"][0]
    url = "https://%s.%s.org/w/index.php?title=%s&oldid=%s" % (lang, site_, page["title"].replace(" ", "_"), rev["revid"])
    text = re.sub(r"(?m)^(=+)\s*(.*?)\s*=+\s*$", lambda m: "# " + m.group(2), page["extract"])
    if site_ == "wikisource":                               # a primary text: keep the item's own title, author, year, licence
        if it.get("must_contain") and it["must_contain"].lower() not in text.lower():
            raise RuntimeError("the Wikisource page does not contain '%s'" % it["must_contain"])
        it = dict(it, title=it.get("doc_title") or page["title"], publisher="%s; text from Wikisource (revision of %s)" % (it.get("publisher", ""), rev["timestamp"][:10]))
    else:
        it = dict(it, title=page["title"] + " (Wikipedia article)", author="Wikipedia contributors", year=rev["timestamp"][:4],
                  publisher="Wikipedia, Wikimedia Foundation (revision of %s)" % rev["timestamp"][:10], licence="CC BY-SA 4.0 (finding aid: cite the primary sources)")
    # the article's outside links: where its facts come from (primary sources and news to collect next)
    links, cont = [], {}
    while True:
        e = get(api, params=dict({"action": "query", "format": "json", "titles": page["title"], "prop": "extlinks", "ellimit": "max"}, **cont)).json()
        for pg in e.get("query", {}).get("pages", {}).values():
            links += [x.get("*") or x.get("url") for x in pg.get("extlinks", [])]
        cont = e.get("continue", {})
        if not cont:
            break
    rel = "%s/%s.txt" % (it["folder"], it["name"])
    n = save(rel, head(it, url) + text)
    if links:
        save("%s/%s.links.txt" % (it["folder"], it["name"]), "\n".join(sorted(set(l for l in links if l))) + "\n")
    record(it, rel, n, sha((head(it, url) + text).encode("utf-8")), url)
    return rel, n


def do_gutenberg(it):
    for url in ("https://www.gutenberg.org/cache/epub/%d/pg%d.txt" % (it["id"], it["id"]),
                "https://www.gutenberg.org/files/%d/%d-0.txt" % (it["id"], it["id"])):
        r = get(url)
        if r.status_code == 200 and len(r.content) > 5000:
            break
    else:
        raise RuntimeError("Gutenberg %s: no plain text" % it["id"])
    t = r.content.decode("utf-8", "replace").replace("\r\n", "\n")
    m = re.search(r"\*\*\* ?START OF (THE|THIS) PROJECT GUTENBERG EBOOK[^\n]*\*\*\*", t)
    e = re.search(r"\*\*\* ?END OF (THE|THIS) PROJECT GUTENBERG EBOOK", t)
    title = re.search(r"(?m)^Title: (.+)$", t[:3000])
    if it.get("must_contain") and it["must_contain"].lower() not in t[:6000].lower():
        raise RuntimeError("Gutenberg %s is not the expected book (title: %s)" % (it["id"], title.group(1) if title else "?"))
    body = t[m.end():e.start()] if m and e else t
    it = dict(it, publisher="Project Gutenberg ebook #%d" % it["id"], licence="public domain (Project Gutenberg)")
    rel = "%s/%s.txt" % (it["folder"], it["name"])
    text = head(it, "https://www.gutenberg.org/ebooks/%d" % it["id"]) + body.strip() + "\n"
    n = save(rel, text)
    record(it, rel, n, sha(text.encode("utf-8")), "https://www.gutenberg.org/ebooks/%d" % it["id"])
    return rel, n


def do_url(it):
    if it.get("urls"):                                      # several copies of the same paper: the first that works
        errs = []
        for u in it["urls"]:
            try:
                return do_url(dict(it, url=u, urls=None))
            except Exception as e:
                errs.append("%s: %s" % (u.split("/")[2], str(e)[:60]))
        raise RuntimeError("no copy could be fetched (" + "; ".join(errs) + ")")
    local = os.path.join(ROOT, it["folder"].replace("/", os.sep), it["name"] + ".pdf")
    if os.path.exists(local):                               # saved by hand in a browser (Manual-Downloads.md): use that file
        b, ctype = open(local, "rb").read(), "application/pdf"
        if b[:5] != b"%PDF-":
            raise RuntimeError("the file saved by hand is not a PDF: " + local)
    else:
        r = get(it["url"])
        if r.status_code != 200:
            raise RuntimeError("HTTP %s" % r.status_code)
        b = r.content
        ctype = r.headers.get("content-type", "").lower()
    if len(b) > MAX:
        raise RuntimeError("too large (%s)" % size(len(b)))
    if b[:5] == b"%PDF-" or "pdf" in ctype:
        ext, text = "pdf", pdf_text(b)
    elif "html" in ctype or b.lstrip()[:1] == b"<":
        ext, text = "html", html_text(b)
    else:
        ext, text = None, b.decode("utf-8", "replace")
    if it.get("expect") == "pdf" and ext != "pdf":
        raise RuntimeError("not a PDF (a landing page): get it by hand or from another copy")
    if len(text.strip()) < 400:
        raise RuntimeError("no readable text (%d letters): a scan or a script-only page" % len(text.strip()))
    if it.get("must_contain") and it["must_contain"].lower() not in text.lower():
        raise RuntimeError("the page does not contain '%s' (wrong document?)" % it["must_contain"])
    rel = "%s/%s.txt" % (it["folder"], it["name"])
    n = len(b)
    if ext:
        save("%s/%s.%s" % (it["folder"], it["name"], ext), b)
    save(rel, head(it, it["url"]) + text.strip() + "\n")
    record(it, rel, n, sha(b), it["url"])
    return rel, n


def do_data(it):
    """A dataset (CSV, Excel, JSON): kept as data under <folder>, never put in the RAG (README rule 4)."""
    r = get(it["url"])
    if r.status_code != 200:
        raise RuntimeError("HTTP %s" % r.status_code)
    b = r.content
    if len(b) > MAX:
        raise RuntimeError("too large (%s)" % size(len(b)))
    ext = it["ext"]
    if ext in ("xlsx", "zip") and b[:2] != b"PK":
        raise RuntimeError("not a real .%s file (the site sent a web page)" % ext)
    if ext == "csv" and b.lstrip()[:1] == b"<":
        raise RuntimeError("not a CSV (the site sent a web page)")
    rel = "%s/%s.%s" % (it["folder"], it["name"], ext)
    save(rel, b)
    record(it, rel, len(b), sha(b), it["url"])
    return rel, len(b)


def do_news(it):
    """A news or rights-group report: the title, date and author are read from the page itself."""
    from bs4 import BeautifulSoup
    r = get(it["url"])
    if r.status_code != 200:
        raise RuntimeError("HTTP %s" % r.status_code)
    b = r.content
    if b[:5] == b"%PDF-":
        return do_url(dict(it, title=it.get("title") or it["url"].rsplit("/", 1)[-1], licence="copyright of the publisher; private research copy, short quotes only"))
    soup = BeautifulSoup(b, "lxml")

    def meta(*names):
        for n in names:
            t = soup.find("meta", attrs={"property": n}) or soup.find("meta", attrs={"name": n})
            if t and t.get("content"):
                return t["content"].strip()
        return ""
    title = meta("og:title", "twitter:title") or (soup.title.get_text(strip=True) if soup.title else "")
    date = meta("article:published_time", "date", "pubdate", "DC.date.issued", "parsely-pub-date", "og:article:published_time")
    if not date:
        tm = soup.find("time")
        date = (tm.get("datetime") or tm.get_text(strip=True)) if tm else ""
    author = meta("author", "article:author", "byl", "parsely-author")
    if author.startswith("http"):
        author = ""
    text = html_text(b)
    if len(text) < 1200:
        raise RuntimeError("no report text on the page (%d letters): moved, removed or behind a wall" % len(text))
    if not title:
        raise RuntimeError("no title on the page")
    it = dict(it, title=title, author=author or it["publisher"], year=date[:10] or "date not on the page",
              licence="copyright of the publisher; free to read; private research copy, short quotes only")
    rel = "%s/%s.txt" % (it["folder"], it["name"])
    save("%s/%s.html" % (it["folder"], it["name"]), b)
    save(rel, head(it, it["url"]) + text.strip() + "\n")
    record(it, rel, len(b), sha(b), it["url"])
    return rel, len(b)


def do_archive(it):
    """A public-domain book from the Internet Archive: Project Gutenberg's typed text (items ending in "gut"), or
    the machine-read text of a scan (_djvu.txt: the readability lock decides later whether it may enter the RAG)."""
    meta = get("https://archive.org/metadata/" + it["id"]).json()
    names = [f["name"] for f in meta.get("files", [])]
    txt = [n for n in names if n.lower().endswith(".txt") and not n.lower().endswith(("_meta.txt", "readme.txt"))]
    typed = [n for n in txt if not n.endswith("_djvu.txt")] if it["id"].endswith("gut") else []
    pick = (sorted(typed, key=lambda n: (not n.endswith("-0.txt"), not n.endswith("-8.txt"), len(n))) or [n for n in txt if n.endswith("_djvu.txt")] or [None])[0]
    if not pick:
        raise RuntimeError("no text file in archive.org item %s" % it["id"])
    url = "https://archive.org/download/%s/%s" % (it["id"], requests.utils.quote(pick))
    r = get(url)
    if r.status_code != 200 or len(r.content) < 5000:
        raise RuntimeError("HTTP %s for %s" % (r.status_code, pick))
    t = r.content.decode("utf-8", "replace") if not pick.endswith("-8.txt") else r.content.decode("latin-1")
    t = t.replace("\r\n", "\n")
    m = re.search(r"\*\*\* ?START OF (THE|THIS) PROJECT GUTENBERG EBOOK[^\n]*\*\*\*", t)
    e = re.search(r"\*\*\* ?END OF (THE|THIS) PROJECT GUTENBERG EBOOK", t)
    body = t[m.end():e.start()] if m and e else t
    if pick.endswith("_djvu.txt"):                          # scans come with runs of spaces between words: phrase search needs one
        body = re.sub(r"\n{4,}", "\n\n\n", re.sub(r"[ \t]{2,}", " ", body))
    if it.get("must_contain") and it["must_contain"].lower() not in body.lower():
        raise RuntimeError("archive.org item %s is not the expected book" % it["id"])
    how = "typed text (Project Gutenberg)" if not pick.endswith("_djvu.txt") else "machine-read text of the scan (check before quoting)"
    it = dict(it, publisher="%s; Internet Archive item %s, %s" % (it.get("publisher", ""), it["id"], how), licence="public domain")
    page = "https://archive.org/details/" + it["id"]
    rel = "%s/%s.txt" % (it["folder"], it["name"])
    text = head(it, page) + body.strip() + "\n"
    n = save(rel, text)
    record(it, rel, n, sha(text.encode("utf-8")), page)
    return rel, n


KINDS = {"wiki": do_wiki, "gutenberg": do_gutenberg, "url": do_url, "data": do_data, "news": do_news, "archive": do_archive}


def main():
    batch = sys.argv[1]
    have, ok, bad = known(), 0, []
    for line in io.open(batch, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        it = json.loads(line)
        rel = "%s/%s.%s" % (it["folder"], it["name"], it.get("ext", "txt") if it["kind"] == "data" else "txt")
        if rel in have:
            continue
        try:
            rel, n = KINDS[it["kind"]](it)
            ok += 1
            print("ok   %-8s %s" % (size(n), rel), flush=True)
        except Exception as e:
            bad.append((it, str(e)[:300]))
            print("FAIL %s: %s" % (rel, str(e)[:200]), flush=True)
    if bad:
        f = batch[:-len(".jsonl")] + ".failed.tsv"
        with io.open(f, "w", encoding="utf-8", newline="\n") as h:
            h.write("folder\tname\tkind\ttitle\turl_or_id\twhy_it_failed\n")
            for it, e in bad:
                h.write("\t".join(cell(x) for x in (it["folder"], it["name"], it["kind"], it.get("title"), it.get("url") or it.get("id") or "", e)) + "\n")
    print("done: %d saved, %d failed%s" % (ok, len(bad), (" (see %s)" % f) if bad else ""))


if __name__ == "__main__":
    main()
