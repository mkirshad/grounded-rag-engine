r"""Rebuild the "open access, refused to a program" part of Manual-Downloads.md from the batches: every item in a
batch that is not in SOURCES.tsv yet. Nothing is dropped silently (README rule 3).

    python -I -X utf8 tools\update_manual_list.py"""
import glob, io, json, os

ROOT = os.environ.get("KB_ROOT") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo-kb")
have = {l.split("\t")[0] for l in io.open(os.path.join(ROOT, "SOURCES.tsv"), encoding="utf-8").read().split("\n")[1:] if l.strip()}
rows, seen = [], set()
for f in sorted(glob.glob(os.path.join(ROOT, "tools", "batches", "batch-*.jsonl"))):
    if "news" in os.path.basename(f):                        # dead news links are in the batch's .failed.tsv, not here
        continue
    for line in io.open(f, encoding="utf-8"):
        if not line.strip() or line.startswith("#"):
            continue
        it = json.loads(line)
        rel = "%s/%s.%s" % (it["folder"], it["name"], it.get("ext", "txt") if it["kind"] == "data" else "txt")
        if rel in have or rel in seen:
            continue
        seen.add(rel)
        link = it.get("doi") or it.get("url") or ("https://archive.org/details/%s" % it["id"] if it.get("id") else "")
        c = lambda s: str(s or "").replace("|", "/").replace("\n", " ")
        rows.append("| %s | %s | %s | %s | %s | %s | open the link in a browser, save the PDF as `%s\\%s.pdf`, then run its batch again with `tools\\collect.py` (it uses the saved file) | to do |" % (
            c(it.get("doc_title") or it.get("title")), c(it.get("author")), c(it.get("year")), c(it.get("publisher")), c(it.get("why")), c(link), c(it["folder"]), c(it["name"])))
p = os.path.join(ROOT, "Manual-Downloads.md")
s = io.open(p, encoding="utf-8").read()
mark = "\n## Free to read, but the site refuses programs (made by tools\\update_manual_list.py)\n"
s = s.split(mark)[0].rstrip("\n") + "\n" + mark + "\nThese are lawful free copies (open access, official texts). The site sends them to a person's browser but refused our collector.\n\n" \
    "| Source | Author | Year | Publisher / journal | Why we want it | Link | How it could be got | Status |\n|---|---|---|---|---|---|---|---|\n" + "\n".join(rows) + "\n"
io.open(p, "w", encoding="utf-8", newline="\n").write(s)
print(len(rows), "items listed in Manual-Downloads.md")
