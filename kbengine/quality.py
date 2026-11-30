r"""THE LOCK: is a text file readable, or broken machine reading of a scan? . Unreadable text never enters a RAG.

Method: from correctly TYPED text in Urdu, Arabic and English (the KB's kb.json "quality.word_lists") a word list
is built for each language; a text is scored by the share of its words (3 letters or longer) that are real words.
Typed text scores high; machine reading of a scan scores low, because its wrong letters make non-words.
    python -I -X utf8 -m kbengine.quality --kb <KB folder> <file> [<file> ...]
quality(path) returns (language, score 0-100, verdict). Latin-script text that is not English is "not checked".
Measured 26 Nov 2026: typed classical Arabic 91-98; typed hadith Urdu 99-100; our own modern papers 73-89;
rough machine English 80; machine-read Urdu scans 32-59; failed machine-read Arabic 57.
So: 70 and above = readable; 60-69 = doubtful, a person must look; below 60 = broken.
"""
import gzip, io, os, pickle, re, sys

MARKS = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭـ]")
FLOOR = {"urdu": 70, "arabic": 70, "english": 70}
DOUBT = 60


def verdict(lang, score):
    if score >= FLOOR[lang]:
        return "readable"
    return "DOUBTFUL (check by eye)" if score >= DOUBT else "BROKEN (machine reading failed)"


_vocab = {}


def norm(s):
    s = MARKS.sub("", s)
    s = re.sub("[آأإٱ]", "ا", s)
    return s.replace("ى", "ي").replace("ی", "ي").replace("ك", "ک").lower()


def words(s):
    return [w for w in re.findall(r"[^\W\d_]+", norm(s)) if len(w) >= 3]


def _kb():
    from kbengine.config import current
    return current()


def vocab(lang, kb=None):
    kb = kb or _kb()
    q = kb.j.get("quality", {})
    tag = q.get("cache_tag", kb.name)                # "" = the cache file the first KB has used since 26 Nov 2026
    key = (tag, lang)
    if key in _vocab:
        return _vocab[key]
    cache = os.path.join(os.environ.get("TEMP", "."), "kb-text-quality-vocab-v2-%s%s.pkl.gz" % (("%s-" % tag) if tag else "", lang))
    if os.path.exists(cache):
        _vocab[key] = pickle.load(gzip.open(cache, "rb"))
        return _vocab[key]
    count = {}
    for rel in q.get("word_lists", {}).get(lang, []):
        p = kb.path(rel)
        if os.path.exists(p):
            for w in words(io.open(p, encoding="utf-8", errors="replace").read()):
                count[w] = count.get(w, 0) + 1
    v = {w for w, c in count.items() if c >= 2}
    pickle.dump(v, gzip.open(cache, "wb"))
    _vocab[key] = v
    return v


def language(sample):
    ur = len(re.findall("[ٹپچڈڑژکگںھہیے]", sample))
    ar = len(re.findall("[؀-ۿ]", sample))
    la = len(re.findall("[A-Za-z]", sample))
    if la > ar:
        return "latin"
    return "urdu" if ar and ur / ar > 0.12 else "arabic"


def quality(path, limit=600000, kb=None):
    try:
        s = io.open(path, encoding="utf-8", errors="replace").read(limit)
    except OSError:
        return ("?", 0, "cannot read")
    s = s[len(s) // 10:] if len(s) > 20000 else s          # skip title pages and tables of contents
    lang = language(s)
    if lang == "latin":
        ws = words(s)
        if len(ws) < 150:
            return ("latin", 0, "too little text")
        en = 100.0 * sum(1 for w in ws if w in vocab("english", kb)) / len(ws)
        small = sum(1 for w in re.findall(r"[a-z]+", s.lower()) if w in ("the", "of", "and", "to", "in"))
        if small < 0.05 * len(re.findall(r"[a-z]+", s.lower())):     # hardly any English small words: another language
            return ("latin, not English", round(en), "not checked (not English)")
        return ("english", round(en), verdict("english", en))
    # an Urdu or Arabic text may quote the other language: count a word as real if either list knows it
    ws = [w for w in words(s) if re.match("[؀-ۿ]", w)]
    if len(ws) < 150:
        return (lang, 0, "too little text")
    v1, v2 = vocab("urdu", kb), vocab("arabic", kb)
    score = 100.0 * sum(1 for w in ws if w in v1 or w in v2) / len(ws)
    return (lang, round(score), verdict(lang, score))


def readable_or_stop(path, part, kb=None):
    """THE LOCK (design rule): text that is not readable never enters the RAG.
    Broken machine reading of a scan must be converted to proper text and checked first."""
    lang, share, v = quality(path, kb=kb)
    if v not in ("readable", "not checked (not English)", "too little text") and not ("--checked-by-eye" in sys.argv and v.startswith("DOUBTFUL")):
        raise SystemExit("STOPPED: '%s' is NOT added to the RAG. Its text is not readable (%s, %s common words per 1000: %s).\n"
                         "File: %s\nConvert it to proper text and check it first, then run again." % (part, lang, share, v, path))
    return lang, share


if __name__ == "__main__":
    for f in sys.argv[1:]:
        if f != "--calibrate":
            print("%-18s %3s  %-32s %s" % (quality(f) + (f[-80:],)))
