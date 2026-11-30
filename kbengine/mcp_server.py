r"""The MCP connector of ONE KB . Runs on a laptop
over stdio. Tools: search_kb, get_verse, read_passage, list_books. Everything comes from kbengine.search.Index (the
same search the tests measure); machine translations are shown next to the original, labelled rough.
The KB, the connector's name, title, instructions (CONNECTOR.md), search description and, where a KB wants its own,
the connector's wording ("wording", "verses") come from <KB>\kb.json.

Private books: for any shared/server copy set KB_EXCLUDE_SOURCES=private-* (comma-separated patterns).

Register one connector per KB, all from this engine:
  claude mcp add --scope user demo-kb -- python -X utf8 path\to\kbengine\mcp_server.py --kb path\to\demo-kb
Self-test without Claude:  python -X utf8 kbengine\mcp_server.py --kb <KB> --selftest
"""
import asyncio, fnmatch, glob, json, os, sys, threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the engine folder
from kbengine.config import current, MCP_LIB
KB = current()                                          # --kb <folder> or KB_ROOT: one connector per KB
_P = MCP_LIB                                            # the mcp library (installed with --target, long-path limit)
if _P:
    sys.path[:0] = [_P, os.path.join(_P, "win32"), os.path.join(_P, "win32", "lib")]
if _P and os.path.isdir(os.path.join(_P, "pywin32_system32")):
    os.add_dll_directory(os.path.join(_P, "pywin32_system32"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")          # the model is already on disk: never wait on the network
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

from mcp.server.mcpserver import MCPServer

MAX_CHARS = 2500                                       # per text in search results; read_passage gives it all
EXCLUDE = [p.strip() for p in os.environ.get("KB_EXCLUDE_SOURCES", "").split(",") if p.strip()]

INSTRUCTIONS = KB.text("instructions_file")

# The connector's own words. A KB changes any of them in its kb.json "wording" block; these defaults suit a KB of
# Arabic sources. "verses": false in kb.json leaves the get_verse tool out (a KB with no Qur'an part).
W = dict({
    "words_found": "Arabic words found",
    "found": "Related passages exist: answer only if a passage really says it, else say our books do not address it.",
    "not_found": "NOT IN OUR KB: nothing close in any book (below are only the nearest passages).",
    "search_help": "a question. Give the question in English (or Urdu/Arabic) and, for much better results, a few Arabic "
                   "(or Urdu) words in arabic_words. books: optional list of book keys from list_books, to search only "
                   "those. Returns the best Qur'an verses and the best passages, each with its reference, original text "
                   "and rough English, plus a check whether the KB covers the question at all.",
    "read_help": "Read one passage in full by its passage number (from search_kb), optionally with up to 3 "
                 "neighbouring passages before and after it from the same book, for context.",
    "list_help": "List the books in our KB with their keys (for search_kb's books filter) and passage counts.",
    "list_header": "key | title | passages | English search",
}, **KB.j.get("wording", {}))
VERSES = KB.j.get("verses", True)

server = MCPServer(name=KB.connector, title=KB.title, instructions=INSTRUCTIONS, version="1.0")

_ix = None
_trans = {}
_ready = threading.Event()
_lock = threading.Lock()
_error = None


def _load():
    """Load the index once, in a background thread (~20-60 s), so the connection itself is never kept waiting."""
    global _ix, _error
    try:
        # nothing here may print to stdout (it belongs to the protocol; the model's messages go to stderr).
        # NOT contextlib.redirect_stdout: it swaps sys.stdout for the whole process, so the server answered on stderr.
        from kbengine.search import Index, model
        ix = Index(threads=True, kb=KB)                          # tools run in worker threads (one at a time: _lock)
        for f in glob.glob(os.path.join(KB.rag, "translations", KB.translation_model, "*.jsonl")):
            for line in open(f, encoding="utf-8"):
                r = json.loads(line)
                _trans[r["id"]] = r["en"]
        model(KB.model)                                   # load the model now, not on the first question
        _ix = ix
    except Exception as e:                                # shown to Claude by every tool
        _error = repr(e)
    finally:
        _ready.set()


_started = threading.Lock()
_loader = []


def _start():
    """Load on the FIRST question, not at start: every Claude Code session starts this server, and the model
    takes ~3 GB of memory, so sessions that never ask the KB must not pay for it."""
    with _started:
        if not _loader:
            _loader.append(threading.Thread(target=_load, daemon=True))
            _loader[0].start()


LOAD_WAIT = 40          # seconds; Claude's client gives up after about a minute


def _locked(fn):
    def run(*a):
        _start()
        if not _ready.wait(LOAD_WAIT):
            # after a restart the model loads from a cold disk (can pass a minute): answer, don't time out
            return ("The KB is still loading (first question after a restart, about 1-2 minutes). "
                    "Please ask the same question again in a minute.")
        with _lock:
            return fn(*a)
    return run


def _index():
    _ready.wait()
    if _error:
        raise RuntimeError("the KB index could not load: " + _error)
    return _ix


def _allowed(src):
    return not any(fnmatch.fnmatch(src, p) for p in EXCLUDE)


def _books(ix):
    seen = {}
    for r in ix.rows:
        if _allowed(r[1]):
            seen.setdefault(r[1], [r[2], 0])[1] += 1
    return seen


def _sources(ix, books):
    """The books to search: the ones asked for (by key), minus the excluded ones; None = everything allowed."""
    allowed = _books(ix)
    if books:
        bad = [b for b in books if b not in allowed]
        if bad:
            raise ValueError("unknown book key(s): %s. Use list_books for the keys." % ", ".join(bad))
        return list(books)
    return None if not EXCLUDE else list(allowed)


def _cut(t, n):
    return t if n is None or len(t) <= n else t[:n] + " [...cut; read_passage gives the full text]"


def _fmt(ix, i, n=None, score=None, limit=MAX_CHARS):
    r = ix.row(i)
    where = r["ref"] or ""
    if r["file"] and r["line_from"]:
        where += "%s(file %s, lines %s-%s)" % ("  " if where else "", r["file"], r["line_from"], r["line_to"])
    out = ["%spassage %d | %s | %s" % ("[%d] " % n if n else "", r["id"], r["title"], where)]
    if r["heading"]:
        out.append("Heading: " + r["heading"])
    out.append(_cut(r["text"], limit))
    en = _trans.get(r["id"])
    if en:
        out.append("English (machine translation, rough): " + _cut(en, limit))
    return "\n".join(out)


def _search(question, arabic_words, books, k):
    ix = _index()
    k = max(1, min(int(k), 20))
    src = _sources(ix, books)
    ev = ix.evidence(question, arabic_words)
    verses = [] if not VERSES or (src is not None and "quran" not in src) else ix.hybrid(question, arabic_words, 3, sources=["quran"])
    passages = ix.hybrid(question, arabic_words, k, sources=src)
    head = ("Evidence: best meaning score %.3f, %s %d%%. " % (ev["meaning_top"], W["words_found"], ev["word_coverage"] * 100)
            + (W["found"] if ev["found"] else W["not_found"]))
    out = [head]
    if verses:
        out += ["", "===== QUR'AN VERSES ====="] + [_fmt(ix, i, n) for n, (i, _) in enumerate(verses, 1)]
    out += ["", "===== PASSAGES ====="] + [_fmt(ix, i, n) + "\n" for n, (i, _) in enumerate(passages, 1)]
    return "\n".join(out)


@server.tool(description=KB.j.get("search_description", "Search our books for ") + W["search_help"])
async def search_kb(question: str, arabic_words: str = "", books: list[str] | None = None, k: int = 8) -> str:
    return await asyncio.to_thread(_locked(_search), question, arabic_words, books, k)


def _verse(sura, ayah):
    ix = _index()
    r = ix.verse(int(sura), int(ayah))
    if not r:
        return "No such verse: %s:%s" % (sura, ayah)
    return _fmt(ix, ix.pos[r["id"]], limit=None)


if VERSES:
    @server.tool(description="Get one Qur'an verse by its number, e.g. sura 2, ayah 275.")
    async def get_verse(sura: int, ayah: int) -> str:
        return await asyncio.to_thread(_locked(_verse), sura, ayah)


def _read(passage_id, neighbours):
    ix = _index()
    pos = ix.pos
    if passage_id not in pos or not _allowed(ix.rows[pos[passage_id]][1]):
        return "No such passage: %s" % passage_id
    i, src = pos[passage_id], ix.rows[pos[passage_id]][1]
    nb = max(0, min(int(neighbours), 3))
    out = []
    for j in range(i - nb, i + nb + 1):
        if 0 <= j < len(ix.rows) and ix.rows[j][1] == src:
            out.append(("" if j == i else "(neighbouring passage) ") + _fmt(ix, j, limit=None))
    return "\n\n".join(out)


@server.tool(description=W["read_help"])
async def read_passage(passage_id: int, neighbours: int = 0) -> str:
    return await asyncio.to_thread(_locked(_read), passage_id, neighbours)


def _list():
    ix = _index()
    eng = {ix.rows[i][1] for i in ix.trans_ids} if ix.trans_ids is not None else set()
    out = [W["list_header"]]
    for src, (title, n) in sorted(_books(ix).items()):
        out.append("%s | %s | %d | %s" % (src, title, n, "machine translation" if src in eng else "original/English text"))
    return "\n".join(out)


@server.tool(description=W["list_help"])
async def list_books() -> str:
    return await asyncio.to_thread(_locked(_list))


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        t = KB.j.get("selftest", {})
        _start(); _ready.wait()
        print(_list()); print()
        if t.get("question"):
            print(_search(t["question"], t.get("words", ""), None, 2)[:3000]); print()
        if t.get("verse"):
            print(_verse(*t["verse"])[:600]); print()
        if t.get("passage") is not None:
            print(_read(t["passage"], 1)[:1200])
    else:
        server.run("stdio")
