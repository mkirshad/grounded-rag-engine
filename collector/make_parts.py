r"""Write parts.json: the list of texts kb-engine puts into the RAG (run AFTER collecting, before the build).

    python -I -X utf8 tools\make_parts.py            writes parts.json and prints what is in and what is left out
Rules:
  - a text goes in only if the readability lock says `readable`, or it is a real text in another language
    (French, Spanish ...: `not checked (not English)` with enough real words); see LEFT_OUT for the fixed exceptions;
  - data files (CSV, Excel, JSON) and .links.txt never go in (README rule 4);
  - family: the KB's SECOND family (kb.json) for copyrighted pages kept as private research copies (news reports, pages
    whose licence says copyright or is not stated), its FIRST family for public-domain, official and open-licence texts;
  - groups = the folders, so  kb.py add --kb <this KB> --group 02-the-secular-promise  adds one folder at a time,
    most important first (ORDER below).
Then:  python -I -X utf8 path\to\grounded-rag-engine\kb.py add --kb path\to\demo-kb --group <group>"""
import io, json, os, re, sys

ROOT = os.environ.get("KB_ROOT") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo-kb")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the engine (this repo)
from kbengine.config import use
from kbengine.quality import quality
kb = use(ROOT)

LEFT_OUT = {  # fixed decisions (30 Nov 2026), with the reason
    "05-critiques-and-defences/bhandar-2009-the-ties-that-bind-multiculturalism-and-secularism-reconside.txt": "the PDF's text layer is scrambled: needs typing out",
    "02-the-secular-promise/icescr-1966-un-treaty-text.txt": "UN scan in several languages: the clean typed copy icescr-1966-clean-text.txt is in",
    "04-justice-record/wjp-rule-of-law-index-2025-report.txt": "mostly tables: the figures are in data/ as Excel",
    "04-justice-record/wjp-rule-of-law-index-2026-report.txt": "mostly tables: the figures are in data/ as Excel",
}
ORDER = ["02-the-secular-promise", "01-what-secularism-is", "04-justice-record", "03-poverty-record", "09-prior-art", "05-critiques-and-defences",
         "10-country-cases", "11-rulings-laws-and-reports", "11-studies", "11-finding-aids", "11-news"]


def group_of(rel):
    if not rel.startswith("11-"):
        return rel.split("/")[-2]                             # the folder that holds the text
    if "/news/" in rel:
        return "11-news"
    if "/studies/" in rel:
        return "11-studies"
    return "11-finding-aids" if "/wikipedia-" in rel else "11-rulings-laws-and-reports"


parts, groups, out = {}, {g: [] for g in ORDER}, []
chars = {f: 0 for f in kb.families[:2]}
for line in io.open(os.path.join(ROOT, "SOURCES.tsv"), encoding="utf-8").read().split("\n")[1:]:
    c = line.split("\t")
    rel = c[0]
    if not rel.endswith(".txt"):
        continue
    f = os.path.join(ROOT, rel.replace("/", os.sep))
    if not os.path.exists(f):
        continue
    if rel in LEFT_OUT:
        out.append((rel, LEFT_OUT[rel])); continue
    lang, score, verdict = quality(f, kb=kb)
    if not (verdict == "readable" or (verdict.startswith("not checked") and score >= 25)):
        out.append((rel, "%s (%s, %s)" % (verdict, lang, score))); continue
    title, author, year, licence = c[2], c[3], c[4], c[6].lower()
    key = re.sub(r"[^a-z0-9-]", "", os.path.basename(rel)[:-4])[:78]
    while key in parts:
        key += "-2"
    private = "/news/" in rel or "copyright" in licence or "private research copy" in licence or "not stated" in licence
    fam = kb.families[1] if private and len(kb.families) > 1 else kb.families[0]
    who = author if author and author != "Wikipedia contributors" else ""
    full = ", ".join(x for x in (who, title, year[:4] if year else "") if x)
    parts[key] = {"title": full[:240], "kind": "book", "refs": "pages-or-section", "file": rel.replace("/", "\\"), "family": fam}
    groups.setdefault(group_of(rel), []).append(key)          # folders not in ORDER come after it
    chars[fam] += os.path.getsize(f)
doc = {"_note": "Made by tools\\make_parts.py from SOURCES.tsv and the readability lock. file = relative to this KB's folder. "
                "the second family = copyrighted pages kept as private research copies. Do not edit by hand: change the rules and run the tool.",
       "groups": {g: v for g, v in groups.items() if v}, "parts": parts}
io.open(os.path.join(ROOT, "parts.json"), "w", encoding="utf-8", newline="\n").write(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
print("%d texts in parts.json; %d left out" % (len(parts), len(out)))
for g, v in doc["groups"].items():
    print("  %-30s %4d" % (g, len(v)))
for fam, n in chars.items():
    print("  %-16s about %d MB of text -> about %d database file(s)" % (fam, n / 1e6, max(1, -(-n * 1.6 // 90e6))))
for rel, why in out:
    print("  LEFT OUT %s: %s" % (rel, why))
