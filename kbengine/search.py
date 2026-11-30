"""Search one KB's RAG: meaning search (BGE-M3, any language), exact-word search (FTS5), or both fused (reciprocal
rank fusion). Moved unchanged from the first KB's rag_search.py (30 Nov 2026); the KB comes from kbengine.config.

Every search takes sources=[...] to look in some books only, e.g. sources=["quran"] to find a verse: without it
a verse competes with every commentary passage that quotes it, and the commentary wins.
Index.search() is what the connector calls: the best verses AND the best passages, side by side."""
import glob, os, site, sqlite3, sys
sys.path.append(site.getusersitepackages())
import numpy as np
from kbengine.config import current
from kbengine.text import WORD, norm, stem, search_text

_models = {}
# How much the exact-word list counts against the meaning list when both are fused: WORD_WEIGHT x coverage^2, where
# coverage = the share of the typed words found in the word list's best passage (measured 26-27 Nov 2026 on
# the first KB: a quotation is trusted fully; loose words count little).
WORD_WEIGHT = 2.0
# Stay silent ("not in our KB") when BOTH the best meaning score and the word coverage are low (27 Nov 2026:
# 8 of 8 far-off questions silent, 0 of 83 answerable questions silenced). Close-but-unanswered questions are NOT
# caught by any score: the reader must check the passages.
SILENT_BELOW = 0.48
SILENT_COVERAGE = 0.6


def model(name=None):
    name = name or current().model
    if name not in _models:
        from sentence_transformers import SentenceTransformer
        import torch
        torch.set_num_threads(max(1, (os.cpu_count() or 2) // 2))   # half the cores: a search must not make the laptop heavy
        m = SentenceTransformer(name, device="cpu")
        m.max_seq_length = 512
        _models[name] = m
    return _models[name]


def databases(kb=None):
    """All databases of the KB, in passage-id order (the base first, then kb-* by their first id)."""
    kb = kb or current()
    base = kb.base_db

    def first_id(path):
        try:
            r = sqlite3.connect(path).execute("select min(id) from passages").fetchone()[0]
        except sqlite3.OperationalError:
            r = None
        return -1 if path == base else (r if r is not None else float("inf"))
    return sorted(([base] if base else []) + glob.glob(os.path.join(kb.rag, kb.db_glob)), key=first_id)


class Index:
    def __init__(self, threads=False, kb=None):
        """threads=True: the connections may be used from worker threads (the MCP server, one call at a time)."""
        self.kb = kb = kb or current()
        self.cons, self.rows, vecs = [], [], []
        self.db_of = []                                  # per database: (first row, last row + 1, connection)
        pdir = os.path.join(kb.rag, "parts")
        for path in databases(kb):
            con = sqlite3.connect(path, check_same_thread=not threads)
            rows = con.execute("select id, source, title, file, line_from, line_to, ref, heading, text "
                               "from passages order by id").fetchall()
            if not rows:
                con.close(); continue
            # the first build's vectors (base DB only), then one file per part added later (add.py), in id
            # order; a part whose vectors are missing or unfinished gets zeros (found by exact words only until done)
            n0 = len(self.rows)
            if path == kb.base_db and kb.base_vec:
                vecs.append(np.load(kb.base_vec).astype(np.float32))
            try:
                parts = con.execute("select source, id_from, id_to from parts order by id_from").fetchall()
            except sqlite3.OperationalError:
                parts = []
            for source, a, b in parts:
                f = os.path.join(pdir, source + ".npy")
                v = np.load(f).astype(np.float32) if os.path.exists(f) else np.zeros((b - a + 1, 1024), dtype=np.float32)
                assert v.shape[0] == b - a + 1, source
                vecs.append(v)
            self.rows += rows
            self.cons.append(con)
            self.db_of.append((n0, len(self.rows), con))
        self.con = self.cons[0]                          # the first database (the first KB: the Qur'an lives there)
        self.vecs = np.vstack(vecs)
        assert self.vecs.shape[0] == len(self.rows), (self.vecs.shape, len(self.rows))
        ids = [r[0] for r in self.rows]
        assert ids == sorted(ids) and len(set(ids)) == len(ids), "passage ids must be unique and rising across databases"
        self.pos = {r[0]: n for n, r in enumerate(self.rows)}   # passage id -> row number
        self.sources = np.array([r[1] for r in self.rows])
        # a second vector for some passages (a Qur'an verse's translation on its own): id -> row of self.extra
        self.extra = self.extra_ids = None
        f = os.path.join(pdir, "quran-meaning.npy")
        if os.path.exists(f):
            self.extra = np.load(f).astype(np.float32)
            self.extra_ids = np.array([n for n, r in enumerate(self.rows) if r[1] == "quran"])
            assert self.extra.shape[0] == len(self.extra_ids)
        # an English vector for machine-translated passages (translate.py + embed.py): used in EVERY search
        self.trans = self.trans_ids = None
        tv, ti = [], []
        for f in sorted(glob.glob(os.path.join(kb.rag, "translations", kb.translation_model, "*.ids.npy"))):
            v = f[:-len(".ids.npy")] + ".npy"
            if os.path.exists(v):
                tv.append(np.load(v).astype(np.float32)); ti.append(np.load(f))
        if tv:
            self.trans, self.trans_ids = np.vstack(tv), np.concatenate(ti)
            self.trans_ids = np.array([self.pos[int(i)] for i in self.trans_ids])

    def _mask(self, sources):
        return None if not sources else np.isin(self.sources, list(sources))

    def dense(self, question, k=10, sources=None, second=None, english=True):
        """second: use the verses' translation-only vectors. By default ONLY in a Qur'an-only search: in a search
        of everything they lift English verses above the Arabic-only books for every English question
        (measured 26 Nov 2026: the 27-question test fell from 15 to 12 found by meaning)."""
        q = model(self.kb.model).encode([question], normalize_embeddings=True)[0].astype(np.float32)
        s = self.vecs @ q
        if second is None:
            second = bool(sources) and set(sources) == {"quran"}
        if second and self.extra is not None:
            s[self.extra_ids] = np.maximum(s[self.extra_ids], self.extra @ q)
        if self.trans is not None and english:
            s[self.trans_ids] = np.maximum(s[self.trans_ids], self.trans @ q)
        m = self._mask(sources)
        if m is not None:
            s = np.where(m, s, -1.0)
        top = np.argsort(-s)[:k]
        return [(int(i), float(s[i])) for i in top if s[i] > -1.0]

    def words(self, arabic_terms, k=10, sources=None):
        """Exact words (full weight), the same words without their joined particles (less weight), and each
        pair of neighbouring words as a phrase (a quotation scores above scattered words)."""
        toks = list(dict.fromkeys(WORD.findall(norm(arabic_terms))))
        if not toks:
            return []
        seq = WORD.findall(norm(arabic_terms))
        parts = ['norm : "%s"' % t for t in toks]
        parts += ['stem : "%s"' % s for s in dict.fromkeys(stem(t) for t in toks)]
        parts += ['norm : "%s %s"' % (a, b) for a, b in dict.fromkeys(zip(seq, seq[1:]))]
        q = " OR ".join(parts)
        found = []
        for n0, n1, con in self.db_of:
            sql = "select fts.rowid, bm25(fts, 1.0, 0.5) from fts"
            args = [q]
            if sources:
                sql += " join passages on passages.id = fts.rowid where fts match ? and passages.source in (%s)" % ",".join("?" * len(sources))
                args += list(sources)
            else:
                sql += " where fts match ?"
            found += [(self.pos[int(r)], -float(b)) for r, b in con.execute(sql + " order by 2 limit ?", args + [k]).fetchall()
                      if int(r) in self.pos]              # skip rows a running add.py wrote after this index loaded
        return sorted(found, key=lambda x: -x[1])[:k]

    def coverage(self, arabic_terms, i):
        """Share of the typed words that occur in passage i (exact word or light stem)."""
        toks = list(dict.fromkeys(WORD.findall(norm(arabic_terms))))
        if not toks:
            return 0.0
        r = self.rows[i]
        ex, st = search_text(r[1], r[7], r[8])
        ex, st = set(WORD.findall(ex)), set(st.split())
        return sum(1 for t in toks if t in ex or stem(t) in st) / len(toks)

    def hybrid(self, question, arabic_terms, k=10, depth=50, sources=None, word_weight=None):
        """Meaning list + exact-word list, fused by reciprocal rank. word_weight=None: WORD_WEIGHT x coverage^2."""
        lists = [(1.0, self.dense(question, depth, sources))]
        if arabic_terms:
            w = self.words(arabic_terms, depth, sources)
            if w:
                ww = word_weight if word_weight is not None else WORD_WEIGHT * self.coverage(arabic_terms, w[0][0]) ** 2
                lists.append((ww, w))
        score = {}
        for wt, lst in lists:
            for rank, (i, _) in enumerate(lst):
                score[i] = score.get(i, 0) + wt / (60 + rank + 1)
        return sorted(score.items(), key=lambda x: -x[1])[:k]

    def evidence(self, question, arabic_terms=""):
        """A first check for staying silent: found=False means 'not in our KB' (far from every book).
        found=True only means something RELATED exists: the reader must still check that a passage answers."""
        top = self.dense(question, 1)
        best = top[0][1] if top else 0.0
        w = self.words(arabic_terms, 1) if arabic_terms else []
        cov = self.coverage(arabic_terms, w[0][0]) if w else 0.0
        return {"meaning_top": round(best, 3), "word_coverage": round(cov, 2),
                "found": not (best < SILENT_BELOW and cov < SILENT_COVERAGE)}

    def search(self, question, arabic_terms="", k=10, verses=3):
        """The best Qur'an verses and the best passages from everything, separately, so a verse is never crowded
        out by the commentary that quotes it; plus the silence check."""
        return {"verses": self.hybrid(question, arabic_terms, verses, sources=["quran"]),
                "passages": self.hybrid(question, arabic_terms, k),
                "evidence": self.evidence(question, arabic_terms)}

    def verse(self, sura, ayah):
        """One verse by its number, e.g. verse(2, 275)."""
        r = self.con.execute("select id from passages where source='quran' and ref=?", ("Qur'an %d:%d" % (sura, ayah),)).fetchone()
        return self.row(self.pos[r[0]]) if r else None

    def row(self, i):
        r = self.rows[i]
        return dict(id=r[0], source=r[1], title=r[2], file=r[3], line_from=r[4], line_to=r[5], ref=r[6],
                    heading=r[7], text=r[8])
