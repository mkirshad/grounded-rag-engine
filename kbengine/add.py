r"""Add parts (books) of a KB to its RAG, one after another .

A part is added on top of what is already built; nothing is rebuilt. A part can be stopped and started again: it
continues from where it stopped (checkpoint every ~500 passages). The parts are listed in the KB's parts.json.

  python -I -X utf8 -m kbengine.add --kb <KB folder> --list            every part and its state
  python -I -X utf8 -m kbengine.add --kb <KB folder> bukhari tirmidhi  add these parts
  python -I -X utf8 -m kbengine.add --kb <KB folder> --group hadith    all parts of a group not yet done
  (--dir <folder>: write the databases somewhere else, e.g. a throwaway copy for a test; --limit N passages)

Databases (kb.json): the base database is FROZEN when kb.json says so; every new part goes into the first database
of its family (parts.json "family") that still has room under max_db_mb, else the next file of that family is
started (kb-more, kb-more-2, ...), each with its own passage-id range. Each part's vectors go into
parts\<part>.npy with parts\<part>.done.npy (which rows are finished). THE LOCK: unreadable text never goes in.
"""
import os, site, sqlite3, sys, time
sys.path.append(site.getusersitepackages())
import numpy as np
from kbengine.config import current
from kbengine.text import search_text
from kbengine.passages import part_passages
from kbengine.quality import readable_or_stop


def db_for(kb, part, out, chars):
    """The database for a NEW part of `chars` letters: the first of its family with room for it."""
    est = chars * kb.bytes_per_char
    if est > kb.max_db:
        raise SystemExit("STOPPED: part %s (~%d MB) is larger than one database may be; split the book first." % (part, est / 1e6))
    for k in range(1, kb.max_files + 1):
        name = kb.family(part) + ("" if k == 1 else "-%d" % k)
        f = os.path.join(out, name + ".sqlite")
        if (os.path.getsize(f) if os.path.exists(f) else 0) + est <= kb.max_db:
            return name
    raise SystemExit("STOPPED: no room in %s-1..%d" % (kb.family(part), kb.max_files))


def open_db(out, name):
    con = sqlite3.connect(os.path.join(out, name + ".sqlite"), timeout=60)
    con.execute("create table if not exists passages(id integer primary key, source, title, file, line_from, line_to, ref, heading, text)")
    if not con.execute("select 1 from sqlite_master where name='fts'").fetchone():
        con.execute("create virtual table fts using fts5(norm, stem, content='', tokenize='unicode61 remove_diacritics 2')")
    con.execute("create table if not exists parts(source text primary key, id_from integer, id_to integer, embedded integer)")
    con.commit()
    return con


def main(argv=None):
    kb = current()
    args = list(sys.argv[1:] if argv is None else argv)
    out = args[args.index("--dir") + 1] if "--dir" in args else kb.rag
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else None
    pdir = os.path.join(out, "parts")
    os.makedirs(pdir, exist_ok=True)
    DBS = kb.dbs()
    first = kb.first_dbs()
    cons = {name: open_db(out, name) for name in DBS      # the databases that exist (+ the first ones); others on demand
            if name in first or os.path.exists(os.path.join(out, name + ".sqlite"))}
    state, home = {}, {}
    for name, c in cons.items():
        for r in c.execute("select source, id_from, id_to, embedded from parts"):
            state[r[0]], home[r[0]] = r, name

    if "--list" in args:
        for name, c in cons.items():
            print("passages in %s: %d" % (name, c.execute("select count(*) from passages").fetchone()[0]))
        for g, names in kb.groups.items():
            for p in names:
                s = state.get(p)
                print("  %-10s %-40s %-11s %s" % (g, p, home.get(p, kb.family(p) + "*"), "not added" if not s else
                      ("DONE, %d passages" % (s[2] - s[1] + 1) if s[3] else "started, %d passages, not finished" % (s[2] - s[1] + 1))))
        return
    want = []
    if "--group" in args:
        want = [p for p in kb.groups[args[args.index("--group") + 1]] if not (state.get(p) and state[p][3])]
    want += [a for a in args if a in kb.parts]
    if not want:
        print("nothing to do")
        return

    from sentence_transformers import SentenceTransformer
    import torch
    torch.set_num_threads(os.cpu_count())
    model = SentenceTransformer(kb.model, device="cpu")
    model.max_seq_length = 512

    for part in want:
        s = state.get(part)
        if s and s[3]:
            print(part, "already done")
            continue
        if s:                                           # a part already started stays in its database (also the base)
            name = home[part]
        else:  # new part: write its passages and exact-word index first, never into a frozen database
            ps = part_passages(kb, part, lambda path, p: readable_or_stop(path, p, kb))
            if limit:
                ps = ps[:limit]
            name = db_for(kb, part, out, sum(len(p["text"]) + len(p["heading"] or "") for p in ps))
            if name not in cons:
                cons[name] = open_db(out, name)
        con = cons[name]
        if not s:
            assert name not in kb.frozen, "%s.sqlite is frozen" % name
            i0 = max(DBS[name], con.execute("select coalesce(max(id), -1) from passages").fetchone()[0] + 1)
            for k, p in enumerate(ps):
                con.execute("insert into passages values(?,?,?,?,?,?,?,?,?)",
                            (i0 + k, p["source"], p["title"], p["file"], p["line_from"], p["line_to"], p["ref"], p["heading"], p["text"]))
                con.execute("insert into fts(rowid, norm, stem) values(?,?,?)",
                            (i0 + k, *search_text(p["source"], p["heading"], p["text"])))
            con.execute("insert into parts values(?,?,?,0)", (part, i0, i0 + len(ps) - 1))
            con.commit()
            s = (part, i0, i0 + len(ps) - 1, 0)
            print("%s: %d passages written to %s (ids %d-%d); exact-word search ready" % (part, len(ps), name, s[1], s[2]), flush=True)
        n = s[2] - s[1] + 1
        texts = [(h + "\n" + t)[:2000] for h, t in con.execute(
            "select heading, text from passages where id between ? and ? order by id", (s[1], s[2]))]
        vp, dp = os.path.join(pdir, part + ".npy"), os.path.join(pdir, part + ".done.npy")
        if os.path.exists(vp) and os.path.exists(dp) and np.load(dp).shape[0] == n:
            vecs, done = np.load(vp), np.load(dp)
            print("%s: continuing, %d of %d already done" % (part, int(done.sum()), n), flush=True)
        else:
            vecs, done = np.zeros((n, 1024), dtype=np.float16), np.zeros(n, dtype=bool)
        order = [i for i in sorted(range(n), key=lambda i: len(texts[i])) if not done[i]]
        t0, bs, since = time.time(), 16, 0
        for a in range(0, len(order), bs):
            idx = order[a:a + bs]
            v = model.encode([texts[i] for i in idx], batch_size=bs, normalize_embeddings=True, show_progress_bar=False)
            vecs[idx] = v.astype(np.float16)
            done[idx] = True
            since += len(idx)
            if since >= 512 or a + bs >= len(order):
                np.save(vp, vecs); np.save(dp, done)
                since = 0
                d, el = a + len(idx), time.time() - t0
                print("%s: %d/%d  %.0fs  (%.1f/s, ~%.0f min left)" % (part, int(done.sum()), n, el, d / el,
                      (len(order) - d) / (d / el) / 60), flush=True)
        np.save(vp, vecs); np.save(dp, done)
        con.execute("update parts set embedded=1 where source=?", (part,))
        con.commit()
        print("%s: DONE" % part, flush=True)
    print("all requested parts done")


if __name__ == "__main__":
    main()
