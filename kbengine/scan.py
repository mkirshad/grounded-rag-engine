r"""Type out a SCANNED book page by page with Claude reading the page images . For scans whose own text layer is junk. Each page is rendered to an image and sent to
Claude through the Batch API (half price); the typed pages are joined into <out.txt> with [p N] marks. Unclear words
are marked [?]. The typist prompt comes from the KB (kb.json "scan_prompt"). Money: estimate first, then confirm before spending.

    python -I -X utf8 -m kbengine.scan --kb <KB> submit  <book.pdf> <out.txt> [--pages 1-5] [--dpi 200]
    python -I -X utf8 -m kbengine.scan --kb <KB> status | collect
Jobs are kept in <rag>\translations\scan_jobs.json.
"""
import argparse, base64, json, os, site, sys
sys.path.append(site.getusersitepackages())
from kbengine.config import current, API_LIB
if API_LIB:
    sys.path.insert(0, API_LIB)
import anthropic
import fitz
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request
from kbengine.translate import key, BATCH_PRICE

JOBS = os.path.join(current().rag, "translations", "scan_jobs.json")
MODEL = "claude-opus-5-5"


def jobs():
    return json.load(open(JOBS, encoding="utf-8")) if os.path.exists(JOBS) else []


def page_image(doc, i, dpi):
    pix = doc[i].get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
    return base64.standard_b64encode(pix.tobytes("jpeg", jpg_quality=85)).decode()


def submit(a):
    doc = fitz.open(a.pdf)
    lo, hi = (map(int, a.pages.split("-")) if a.pages else (1, len(doc)))
    reqs = []
    for n in range(lo, hi + 1):
        img = page_image(doc, n - 1, a.dpi)
        p = dict(model=MODEL, max_tokens=8000, system=current().text("scan_prompt"), output_config={"effort": "low"},
                 messages=[{"role": "user", "content": [
                     {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": img}},
                     {"type": "text", "text": "Type out this page (page %d of the PDF)." % n}]}])
        reqs.append(Request(custom_id="page%d" % n, params=MessageCreateParamsNonStreaming(**p)))
    b = anthropic.Anthropic(api_key=key(), max_retries=5).messages.batches.create(requests=reqs)
    js = jobs()
    js.append({"batch": b.id, "pdf": os.path.abspath(a.pdf), "out": os.path.abspath(a.out), "pages": [lo, hi],
               "collected": False})
    os.makedirs(os.path.dirname(JOBS), exist_ok=True)
    json.dump(js, open(JOBS, "w", encoding="utf-8"), indent=1)
    print("submitted", b.id, "pages %d-%d" % (lo, hi))


def status(a):
    c = anthropic.Anthropic(api_key=key(), max_retries=5)
    for j in jobs():
        b = c.messages.batches.retrieve(j["batch"])
        print(j["batch"], os.path.basename(j["pdf"]), j["pages"], b.processing_status, b.request_counts,
              "collected" if j["collected"] else "")


def collect(a):
    c = anthropic.Anthropic(api_key=key(), max_retries=5)
    js = jobs()
    for j in js:
        if j["collected"]:
            continue
        b = c.messages.batches.retrieve(j["batch"])
        if b.processing_status != "ended":
            print(j["batch"], "still", b.processing_status); continue
        pages, usage, bad = {}, [0, 0], []
        for res in c.messages.batches.results(j["batch"]):
            n = int(res.custom_id[4:])
            if res.result.type != "succeeded":
                bad.append((n, res.result.type)); continue
            m = res.result.message
            usage[0] += m.usage.input_tokens; usage[1] += m.usage.output_tokens
            text = "".join(x.text for x in m.content if x.type == "text").strip()
            if m.stop_reason != "end_turn" or not text:
                bad.append((n, m.stop_reason)); continue
            pages[n] = text
        old = {}
        if os.path.exists(j["out"]):                     # pages from an earlier job on the same book are kept
            cur = None
            for line in open(j["out"], encoding="utf-8").read().split("\n"):
                if line.startswith("[p ") and line.endswith("]"):
                    cur = int(line[3:-1]); old[cur] = []
                elif cur is not None:
                    old[cur].append(line)
            old = {k: "\n".join(v).strip() for k, v in old.items()}
        old.update(pages)
        with open(j["out"], "w", encoding="utf-8") as h:
            for n in sorted(old):
                if old[n] != "[blank page]":
                    h.write("[p %d]\n%s\n\n" % (n, old[n]))
        pin, pout = BATCH_PRICE[MODEL]
        j.update(collected=True, input_tokens=usage[0], output_tokens=usage[1],
                 cost_usd=round((usage[0] * pin + usage[1] * pout) / 1e6, 2), failed=bad)
        print(j["batch"], "pages saved", len(pages), "| failed", bad, "| tokens in/out", usage,
              "| cost $%.2f" % j["cost_usd"], "->", j["out"])
    json.dump(js, open(JOBS, "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("submit"); s.add_argument("pdf"); s.add_argument("out")
    s.add_argument("--pages"); s.add_argument("--dpi", type=int, default=200)
    sp.add_parser("status"); sp.add_parser("collect")
    a = ap.parse_args()
    {"submit": submit, "status": status, "collect": collect}[a.cmd](a)
