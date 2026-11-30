r"""Cut texts into passages .

  book_passages(kb, short, title, rel)   a book: cut at headings (#) and at ~1,200 letters, never across a heading;
                                         page marks [vol N p M] or [p N] give the reference
  quran_passages(kb, dir)                one passage per verse: <dir>\quran-arabic-uthmani.txt + quran-english-sahih.txt
  hadith_passages(kb, part, spec)        one passage per hadith number: <prefix>-ara.txt + <prefix>-eng.txt
  part_passages(kb, part)                a part of parts.json, with its reference style (refs: pages /
                                         pages-or-section / section) or a KB's own builder (kind custom)
"""
import importlib, io, os, re, sys

TARGET = 1200


def book_passages(kb, short, title, rel):
    path = os.path.join(kb.texts, rel)
    lines = io.open(path, encoding="utf-8").read().split("\n")
    vol = page = None
    head = ""
    buf, start, pstart = [], None, None
    out = []

    def flush(end):
        nonlocal buf, start, pstart
        text = "\n".join(buf).strip()
        if len(text) > 40:
            out.append(dict(source=short, title=title, file=rel, line_from=start, line_to=end,
                            ref="%s, vol. %s, p. %s" % (title, pstart[0], pstart[1]) if pstart and pstart[0] not in (None, "0")
                            else "%s, p. %s" % (title, pstart[1]) if pstart else title,
                            heading=head, text=text))
        buf, start, pstart = [], None, None

    for i, raw in enumerate(lines, 1):
        m = re.match(r"^\[vol (\S+) p (\S+)\]\s*$", raw.strip())
        if m:
            vol, page = m.group(1), m.group(2)
            continue
        m = re.match(r"^\[p (\d+)\]\s*$", raw.strip())          # page marks of single-volume texts made from PDFs
        if m:
            vol, page = None, m.group(1)
            continue
        if raw.startswith("#"):
            if buf:
                flush(i - 1)
            head = raw.lstrip("#").strip()[:200]
            continue
        if not raw.strip():
            continue
        if start is None:
            start, pstart = i, (vol, page)
        buf.append(raw.strip())
        if sum(len(b) for b in buf) >= TARGET:
            flush(i)
    if buf:
        flush(len(lines))
    return out


def quran_passages(kb, qdir):
    ar = {}
    for l in io.open(os.path.join(qdir, "quran-arabic-uthmani.txt"), encoding="utf-8"):
        p = l.rstrip("\n").split("|")
        if len(p) == 3 and p[0].isdigit():
            ar[(int(p[0]), int(p[1]))] = p[2]
    en = {}
    for l in io.open(os.path.join(qdir, "quran-english-sahih.txt"), encoding="utf-8"):
        p = l.rstrip("\n").split("|")
        if len(p) == 3 and p[0].isdigit():
            en[(int(p[0]), int(p[1]))] = p[2]
    out = []
    for k in sorted(ar):
        out.append(dict(source="quran", title="The Qur'an", file=r"..\quran\quran-arabic-uthmani.txt", line_from=None,
                        line_to=None, ref="Qur'an %d:%d" % k, heading="%d:%d" % k,
                        text=ar[k] + "\n" + en.get(k, "")))
    return out


def hadith_passages(kb, part, spec):
    """spec: dir (relative to texts), prefix, title, label (the name in the file's [label N] marks)."""
    prefix, title, label = spec["prefix"], spec["title"], spec["label"]
    hdir = kb.path(os.path.join(kb.texts, spec["dir"]))

    def read(lang):
        d, cur, book = {}, None, ""
        for l in io.open(os.path.join(hdir, "%s-%s.txt" % (prefix, lang)), encoding="utf-8"):
            l = l.rstrip("\n")
            if l.startswith("## "):
                book = l[3:].strip()
                continue
            m = re.match(r"^\[%s ([\d.]+[a-z]?)\]\s*(.*)$" % re.escape(label), l)
            if m:
                cur = m.group(1)
                d[cur] = [book, m.group(2)]
            elif cur and l.strip():
                d[cur][1] += "\n" + l.strip()
        return d
    ar, en = read("ara"), read("eng")
    out = []
    for k, (book, t) in ar.items():
        e = en.get(k, ["", ""])[1]
        text = (t.strip() + "\n" + e.strip()).strip()
        if len(text) < 20:
            continue
        out.append(dict(source=part, title=title, file=os.path.join(spec["dir"], "%s-ara.txt" % prefix), line_from=None,
                        line_to=None, ref="%s, no. %s" % (title, k), heading=book, text=text))
    return out


def check_file(kb, part):
    """The file the readability lock reads for a part (None for a KB's own builder: it names its file)."""
    p = kb.parts[part]
    if p["kind"] == "hadith":
        return os.path.normpath(os.path.join(kb.texts, p["dir"], p["prefix"] + "-ara.txt"))
    if p["kind"] == "book":
        return os.path.normpath(os.path.join(kb.texts, p.get("check", p["file"])))
    return None


# the Majalla and other law codes: cite by article number(s)
ARTICLE = re.compile(r"المادة\s*:?\s*(\d+)")


def part_passages(kb, part, lock):
    """lock(path, part): the readability lock (quality.readable_or_stop), run before any passage is made."""
    p = kb.parts[part]
    if p["kind"] == "custom":                           # a KB's own builder module (in its local_modules_dir)
        if kb.local not in sys.path:
            sys.path.insert(0, kb.local)
        mod = importlib.import_module(p["module"])
        ps, stats = mod.build()
        lock(mod.TXT, part)
        print("%s: %d surahs, %d verse blocks, %d notes" % (part, *stats), flush=True)
        return ps
    if p["kind"] == "cards":                            # a pack of cards we write ourselves; its gate is the card check
        from kbengine.cards import card_passages
        return card_passages(kb, part)
    lock(check_file(kb, part), part)
    if p["kind"] == "hadith":
        return hadith_passages(kb, part, p)
    title, rel, refs = p["title"], p["file"], p.get("refs", "pages")
    ps = book_passages(kb, part, title, rel)
    if refs == "pages-or-section":   # page marks [p N] where the text has them, otherwise section heading + line numbers
        for q in ps:
            if q["ref"] == title or q["ref"].endswith("p. None"):
                q["ref"] = "%s, section \"%s\" (lines %s-%s)" % (title, q["heading"][:80], q["line_from"], q["line_to"]) \
                    if q["heading"] else "%s (lines %s-%s)" % (title, q["line_from"], q["line_to"])
            elif q["ref"].endswith("p. 0"):              # e.g. the Majalla: cite by article number(s) + lines
                arts = ARTICLE.findall(q["text"])
                q["ref"] = "%s, %s (lines %s-%s)" % (title, ("art. " + arts[0] + ("-" + arts[-1] if arts[-1] != arts[0] else ""))
                                                     if arts else "section \"%s\"" % (q["heading"] or "")[:80], q["line_from"], q["line_to"])
    elif refs == "section":          # papers with no volume/page marks: cite by section heading and line numbers
        for q in ps:
            q["ref"] = "%s, section \"%s\" (lines %s-%s)" % (title, q["heading"][:80], q["line_from"], q["line_to"]) \
                if q["heading"] else "%s (lines %s-%s)" % (title, q["line_from"], q["line_to"])
    return ps
