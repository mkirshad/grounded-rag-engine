r"""Find OPEN-ACCESS papers on OpenAlex for the prior-art and critique folders, as a candidate list to review by eye.

    python -I -X utf8 tools\openalex_find.py tools\batches\_openalex_candidates.tsv "query one" "query two" ...
Writes one line per paper (query, year, cited-by, title, authors, journal, doi, licence, pdf url). Nothing is
downloaded: the chosen lines are turned into a batch for collect.py. Only works OpenAlex marks open access WITH a
direct PDF are listed; paywalled works are found by a normal search and go to SOURCE-LIST.md as "cite".
No API key and no e-mail are sent (the free shared budget is small: keep the number of queries low)."""
import io, site, sys, time
sys.path.append(site.getusersitepackages())
import requests

UA = {"User-Agent": "kb-collector/1.0 (research library builder; one request at a time)"}
out, queries = sys.argv[1], sys.argv[2:]
seen, rows = set(), []
for q in queries:
    r = requests.get("https://api.openalex.org/works", headers=UA, timeout=60, params={
        "search": q, "filter": "is_oa:true,type:article|book-chapter|preprint|review", "per-page": 25,
        "select": "id,title,publication_year,cited_by_count,doi,authorships,primary_location,best_oa_location,open_access"})
    if r.status_code != 200:
        print("FAIL", q, r.status_code, r.text[:200]); time.sleep(5); continue
    n = 0
    for w in r.json().get("results", []):
        loc = w.get("best_oa_location") or {}
        pdf = loc.get("pdf_url")
        if not pdf or w["id"] in seen or not w.get("title"):
            continue
        seen.add(w["id"]); n += 1
        src = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
        au = "; ".join(a["author"]["display_name"] for a in w.get("authorships", [])[:4]) + (" et al." if len(w.get("authorships", [])) > 4 else "")
        rows.append([q, w.get("publication_year"), w.get("cited_by_count"), " ".join(w["title"].split()), au, src, w.get("doi") or "",
                     loc.get("license") or "open access (licence not stated)", pdf])
    print("%-55s %d open-access papers with a PDF" % (q, n), flush=True)
    time.sleep(2)
with io.open(out, "w", encoding="utf-8", newline="\n") as h:
    h.write("query\tyear\tcited\ttitle\tauthors\tjournal\tdoi\tlicence\tpdf\n")
    for r in rows:
        h.write("\t".join(str(x if x is not None else "").replace("\t", " ") for x in r) + "\n")
print(len(rows), "candidates ->", out)
