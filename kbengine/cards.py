r"""Card KBs: a KB whose texts are cards we write ourselves, not books (added 30 Nov 2026 for the Bio Systems KB
and the Data Engineering KB).

A card is one Markdown file: short fields between two '---' lines, then one '## Heading' per long field. The KB's
kb.json "cards" block says which fields, headings and groups a card must have; one section is the FIELD-FREE
SUMMARY (the same thing said without the field's own words), which is what gets matched across fields.

A pack of cards is one part in parts.json, kind "cards":
    "core": {"kind": "cards", "family": "kb-bio", "dir": "packs/core/cards", "title": "Bio Systems KB, core pack"}
Each card becomes TWO passages: its field-free summary alone (so its meaning-vector holds no field vocabulary),
and the full card. `add` builds a pack like any other part.

  python -I -X utf8 kb.py cards --kb <KB folder> check                  check every card of every cards part
  python -I -X utf8 kb.py cards --kb <KB folder> new <part> <card-id>   start a card from <KB>\templates\card.md
  python -I -X utf8 kb.py cards --kb <KB folder> refresh <part>         take a cards part out of its database, so that
                                                                        `add <part>` builds it again from the card files
The gate for cards is this check, not the readability lock: the lock detects broken machine reading of scans, and
cards are typed. A pack with any card that fails the check is not added.
"""
import glob, io, os, re, sqlite3, sys


def slug(heading):
    return re.sub(r"[^a-z0-9]+", "_", heading.lower()).strip("_")


def parse(path):
    """-> (header fields, [(heading, text), ...] in the card's order)"""
    text = io.open(path, encoding="utf-8").read().replace("\r\n", "\n")
    m = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    if not m:
        raise ValueError("no '---' header block")
    front, key = {}, None
    for line in m.group(1).split("\n"):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = re.match(r"\s+-\s+(.*)", line)
        if item and key:
            if not isinstance(front[key], list):
                front[key] = []
            front[key].append(item.group(1).strip())
            continue
        kv = re.match(r"(\w+):\s*(.*)", line)
        if not kv:
            raise ValueError("cannot read header line: " + line)
        key = kv.group(1)
        front[key] = kv.group(2).strip()
    parts = re.split(r"^## +(.+)$", m.group(2), flags=re.M)
    return front, [(parts[i].strip(), parts[i + 1].strip()) for i in range(1, len(parts), 2)]


def problems(cfg, front, sections, path):
    out, have = [], {slug(h): t for h, t in sections}
    stem = os.path.splitext(os.path.basename(path))[0]
    for k in cfg["required_fields"]:
        if not front.get(k):
            out.append("missing field '%s'" % k)
    if front.get("id") and front["id"] != stem:
        out.append("id '%s' must equal the file name '%s'" % (front["id"], stem))
    g = cfg["group_field"]
    if front.get(g) and front[g] not in cfg["groups"]:
        out.append("%s '%s' is not in kb.json cards.groups" % (g, front[g]))
    if front.get("status") and front["status"] not in cfg["statuses"]:
        out.append("status '%s' is not one of %s" % (front["status"], cfg["statuses"]))
    for h in cfg["required_sections"]:
        if len(have.get(slug(h), "")) < 20:
            out.append("section '## %s' is missing or too short" % h)
    srcs = front.get("sources")
    if not isinstance(srcs, list) or not srcs:
        out.append("needs at least one source line")
    else:
        for s in srcs:
            if len([p for p in s.split("|") if p.strip()]) != 3:
                out.append("source must be 'citation | link | licence': " + s[:60])
    return out


def card_parts(kb):
    return [p for p, spec in kb.parts.items() if spec.get("kind") == "cards"]


def load(kb, part, seen=None):
    """Every card of a cards part, checked -> ([(rel path, front, sections)], [error lines]). `seen` (id -> path)
    carries card ids across parts: an id is unique in the whole KB."""
    cfg, spec, seen = kb.j["cards"], kb.parts[part], {} if seen is None else seen
    cards, errors = [], []
    for path in sorted(glob.glob(os.path.join(kb.path(os.path.join(kb.texts, spec["dir"])), "*.md"))):
        rel = os.path.relpath(path, kb.root).replace("\\", "/")
        try:
            front, sections = parse(path)
            bad = problems(cfg, front, sections, path)
        except ValueError as e:
            front, sections, bad = {}, [], [str(e)]
        if not bad and front["id"] in seen:
            bad.append("id already used by " + seen[front["id"]])
        if bad:
            errors += ["%s: %s" % (rel, b) for b in bad]
        else:
            seen[front["id"]] = rel
            cards.append((rel, front, sections))
    return cards, errors


def card_passages(kb, part):
    """The passages of a cards part: per card, the field-free summary, then the full card."""
    cfg, spec = kb.j["cards"], kb.parts[part]
    cards, errors = load(kb, part)
    if errors:
        raise SystemExit("STOPPED: '%s' is NOT added to the RAG; its cards fail the check:\n  %s" % (part, "\n  ".join(errors)))
    ff, g, out = slug(cfg["field_free_section"]), cfg["group_field"], []
    for rel, front, sections in cards:
        base = dict(source=part, title=spec["title"], file=rel, line_from=None, line_to=None, heading=front["title"])
        summary = next(t for h, t in sections if slug(h) == ff)
        # no heading on the summary: the card's title carries the field's words, and heading + text is what is embedded
        out.append(dict(base, heading="", ref='%s, card "%s" (field-free summary)' % (spec["title"], front["id"]), text=summary))
        head = "%s: %s | status: %s" % (g, front[g], front["status"])
        body = "\n\n".join("## %s\n%s" % (h, t) for h, t in sections if slug(h) != ff)
        srcs = "## Sources\n" + "\n".join("- " + s for s in front["sources"])
        out.append(dict(base, ref='%s, card "%s" (full card)' % (spec["title"], front["id"]),
                        text="\n\n".join((head, body, srcs))))
    return out


def refresh(kb, part):
    """Take a cards part out of its database and drop its vectors; `add <part>` then builds it from the card files."""
    from kbengine.text import search_text
    if kb.parts.get(part, {}).get("kind") != "cards":
        raise SystemExit("STOPPED: '%s' is not a cards part; only cards parts are refreshed." % part)
    for name in kb.dbs():
        f = os.path.join(kb.rag, name + ".sqlite")
        if not os.path.exists(f):
            continue
        con = sqlite3.connect(f, timeout=60)
        r = con.execute("select id_from, id_to from parts where source=?", (part,)).fetchone()
        if r:
            if name in kb.frozen:
                raise SystemExit("STOPPED: %s.sqlite is frozen." % name)
            rows = con.execute("select id, source, heading, text from passages where id between ? and ? and source=?",
                               (r[0], r[1], part)).fetchall()
            for i, source, heading, text in rows:        # the word index keeps no text: a row is deleted by its words
                con.execute("insert into fts(fts, rowid, norm, stem) values('delete',?,?,?)", (i, *search_text(source, heading, text)))
            con.execute("delete from passages where id between ? and ? and source=?", (r[0], r[1], part))
            con.execute("delete from parts where source=?", (part,))
            con.commit()
            print("%s: %d passages taken out of %s" % (part, len(rows), name))
        con.close()
    for ext in (".npy", ".done.npy"):
        v = os.path.join(kb.rag, "parts", part + ext)
        if os.path.exists(v):
            os.remove(v)


def main():
    from kbengine.config import current
    kb, a = current(), sys.argv[1:]
    if "cards" not in kb.j:
        raise SystemExit("%s is not a card KB (its kb.json has no \"cards\" block)." % kb.name)
    if a[:1] == ["check"]:
        seen, n, bad = {}, 0, 0
        for part in card_parts(kb):
            cards, errors = load(kb, part, seen)
            n, bad = n + len(cards), bad + len(errors)
            for e in errors:
                print("ERROR", e)
        print("%d card(s) pass in %d part(s), %d error(s)" % (n, len(card_parts(kb)), bad))
        sys.exit(1 if bad else 0)
    elif a[:1] == ["new"] and len(a) == 3:
        if kb.parts.get(a[1], {}).get("kind") != "cards":
            raise SystemExit("'%s' is not a cards part of parts.json" % a[1])
        path = os.path.join(kb.path(os.path.join(kb.texts, kb.parts[a[1]]["dir"])), a[2] + ".md")
        if os.path.exists(path):
            raise SystemExit("already exists: " + path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        t = io.open(kb.path("templates/card.md"), encoding="utf-8").read().replace("CARD-ID", a[2])
        io.open(path, "w", encoding="utf-8", newline="\n").write(t)
        print("written", path)
    elif a[:1] == ["refresh"] and len(a) == 2:
        refresh(kb, a[1])
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
