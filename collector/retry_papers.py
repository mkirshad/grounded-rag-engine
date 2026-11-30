r"""Papers the publisher's site refused: look for OTHER open-access copies (university repositories, PubMed Central,
SSRN, RePEc) that OpenAlex lists for the same DOI, and write a new batch that tries each copy in turn.

    python -I -X utf8 tools\retry_papers.py tools\batches\batch-03-open-access-papers.jsonl tools\batches\batch-03b-papers-other-copies.jsonl
Papers with no other copy are printed: they go to Manual-Downloads.md (open-access, to be saved by hand in a browser)."""
import io, json, os, site, sys, time
sys.path.append(site.getusersitepackages())
import requests

UA = {"User-Agent": "kb-collector/1.0 (research library builder; one request at a time)"}
ROOT = os.environ.get("KB_ROOT") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo-kb")
have = {l.split("\t")[0] for l in io.open(os.path.join(ROOT, "SOURCES.tsv"), encoding="utf-8").read().split("\n")[1:] if l.strip()}
items = [json.loads(l) for l in io.open(sys.argv[1], encoding="utf-8") if l.strip() and not l.startswith("#")]
todo = [it for it in items if "%s/%s.txt" % (it["folder"], it["name"]) not in have]
out, none = [], []
for it in todo:
    doi = (it.get("doi") or "").replace("https://doi.org/", "")
    urls = []
    if doi:
        r = requests.get("https://api.openalex.org/works/doi:" + doi, headers=UA, timeout=60, params={"select": "locations"})
        if r.status_code == 200:
            for loc in r.json().get("locations", []):
                for u in (loc.get("pdf_url"), ):
                    if u and u != it["url"] and u.split("/")[2] != it["url"].split("/")[2] and u not in urls:
                        urls.append(u)
        time.sleep(1.2)
    if urls:
        out.append(dict(it, urls=urls[:4]))
    else:
        none.append(it)
with io.open(sys.argv[2], "w", encoding="utf-8", newline="\n") as h:
    for it in out:
        h.write(json.dumps(it, ensure_ascii=False) + "\n")
with io.open(sys.argv[2][:-len(".jsonl")] + ".no-other-copy.tsv", "w", encoding="utf-8", newline="\n") as h:
    h.write("folder\ttitle\tauthors\tyear\tjournal\tdoi\tpublisher_pdf\twhy\n")
    for it in none:
        h.write("\t".join(str(it.get(k, "")).replace("\t", " ") for k in ("folder", "title", "author", "year", "publisher", "doi", "url", "why")) + "\n")
print("%d not yet saved: %d have another copy to try, %d have none" % (len(todo), len(out), len(none)))
