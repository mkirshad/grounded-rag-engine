r"""Run a few questions against the demo KB and write their real output to examples/demo-queries.md.

    python -X utf8 examples/run_demo_queries.py
Each question is given as plain English plus a few exact key words (the way the MCP connector asks Claude to search).
"""
import io, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from kbengine.config import use
from kbengine.search import Index

QUESTIONS = [
    ("Can the state force anyone to attend or pay for a church?", "compelled to frequent or support"),
    ("Who first wrote of a wall of separation between church and state?", "wall of separation"),
    ("Why should a magistrate not punish people for their religion?", "magistrate toleration"),
    ("What did the founder of secularism say it is for?", "secularism"),
    ("Must a poor defendant be given a lawyer by the state?", "counsel"),
    ("How many people in the United States live in poverty, according to the UN?", "poverty"),
    ("Do Black men receive longer federal sentences than White men?", "sentence length Black White"),
    ("What did world leaders promise to do about extreme poverty in 2000?", "halve the proportion"),
    ("How do I cook chicken biryani?", ""),
]

ix = Index(kb=use(os.path.join(ROOT, "demo-kb")))
L = ["# Example answers from the demo KB", "",
     "Real output of `examples/run_demo_queries.py` on the built demo KB (%d passages from 13 texts). For each question: the" % len(ix.rows),
     "evidence check, then the top three passages with the reference the engine stores for them. Text is cut to 300",
     "letters here; `read_passage` gives a passage in full.", ""]
for q, words in QUESTIONS:
    ev = ix.evidence(q, words)
    L += ["## %s" % q, "", "Key words: `%s`  " % (words or "(none)"),
          "Evidence: best meaning score %.3f, key words found %d%% -> **%s**" % (
              ev["meaning_top"], ev["word_coverage"] * 100, "related passages exist" if ev["found"] else "NOT IN THE KB"), ""]
    for n, (i, score) in enumerate(ix.hybrid(q, words, 3), 1):
        r = ix.row(i)
        text = " ".join(r["text"].split())
        L += ["%d. **%s**  " % (n, r["ref"]), "   > %s%s" % (text[:300], "..." if len(text) > 300 else ""), ""]
    L.append("")
io.open(os.path.join(HERE, "demo-queries.md"), "w", encoding="utf-8", newline="\n").write("\n".join(L))
print("wrote examples/demo-queries.md")
