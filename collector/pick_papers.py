r"""Turn the reviewed OpenAlex candidates into a batch for collect.py.
    python -I -X utf8 tools\pick_papers.py tools\batches\_openalex_candidates.tsv tools\batches\_paper_picks.txt tools\batches\batch-03-open-access-papers.jsonl
_paper_picks.txt: one line per chosen paper, "folder | words from the title | why" (the words must match ONE candidate)."""
import io, json, re, sys, unicodedata
cands = [l.rstrip("\n").split("\t") for l in io.open(sys.argv[1], encoding="utf-8")][1:]
out, bad, used = [], 0, set()
for line in io.open(sys.argv[2], encoding="utf-8"):
    if not line.strip() or line.startswith("#"):
        continue
    folder, words, why = [x.strip() for x in line.split("|")]
    hits = [c for c in cands if words.lower() in c[3].lower()]
    hits = [h for n, h in enumerate(hits) if h[3].lower() not in {x[3].lower() for x in hits[:n]}]   # same paper found twice
    if len(hits) != 1:
        print("PICK matches %d candidates: %s" % (len(hits), words)); bad += 1; continue
    q, year, cited, title, authors, journal, doi, lic, pdf = hits[0]
    first = unicodedata.normalize("NFKD", (authors.split(";")[0].split() or ["anon"])[-1]).encode("ascii", "ignore").decode().lower()
    slug = "%s-%s-%s" % (re.sub(r"[^a-z]", "", first) or "anon", year, re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()).strip("-")[:60].strip("-"))
    if slug in used:
        continue
    used.add(slug)
    out.append({"kind": "url", "expect": "pdf", "folder": folder, "name": slug, "url": pdf, "title": title, "author": authors, "year": year,
                "publisher": journal, "doi": doi, "licence": "open access: " + lic, "why": why})
with io.open(sys.argv[3], "w", encoding="utf-8", newline="\n") as h:
    for o in out:
        h.write(json.dumps(o, ensure_ascii=False) + "\n")
print(len(out), "papers in the batch;", bad, "picks not matched")
