r"""Run kb-engine's readability lock over every collected .txt and write READABILITY.md (what may enter the RAG).
    python -I -X utf8 tools\readability_report.py"""
import io, os, sys
ROOT = os.environ.get("KB_ROOT") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo-kb")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the engine (this repo)
from kbengine.config import use
from kbengine.quality import quality
kb = use(ROOT)
rows = []
for l in io.open(os.path.join(ROOT, "SOURCES.tsv"), encoding="utf-8").read().split("\n")[1:]:
    rel = l.split("\t")[0]
    if rel.endswith(".txt"):
        f = os.path.join(ROOT, rel.replace("/", os.sep))
        if os.path.exists(f):
            lang, score, verdict = quality(f, kb=kb)
            rows.append((verdict, score, lang, rel, os.path.getsize(f)))
count = {}
for r in rows:
    count[r[0]] = count.get(r[0], 0) + 1
L = ["# Readability of the collected texts (kb-engine's lock)", "",
     "Made by `tools\readability_report.py`. Only `readable` texts (and non-English Latin texts, which the lock cannot score)", "go into the RAG; DOUBTFUL ones are checked by eye first; BROKEN ones are converted or left out.", "",
     "| Verdict | Texts |", "|---|---|"] + ["| %s | %d |" % kv for kv in sorted(count.items(), key=lambda x: -x[1])]
L += ["", "## Not plainly readable (check these)", "", "| Verdict | Score | Language | File | Size |", "|---|---|---|---|---|"]
for v, s, lang, rel, n in sorted(rows):
    if v != "readable":
        L.append("| %s | %s | %s | `%s` | %d KB |" % (v, s, lang, rel, n // 1000))
io.open(os.path.join(ROOT, "READABILITY.md"), "w", encoding="utf-8", newline="\n").write("\n".join(L) + "\n")
print(len(rows), "texts:", count)
