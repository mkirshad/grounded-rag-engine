r"""Machine-translate passages that have no English into English, as a SEARCH AID only . The original text is never changed. The English is stored beside it
(<rag>\translations\<model>\<source>.jsonl, one {"id", "en"} per passage) and later embedded (embed.py).
The system prompts come from the KB (kb.json "translate_prompts": a default file + [pattern, file] rules).

The API key is read from the user variable KB_ANTHROPIC_KEY (NOT ANTHROPIC_API_KEY, so that Claude Code keeps using
your interactive Claude subscription). Money: free exact token count first, then confirm the amount before submitting.

  python -I -X utf8 -m kbengine.translate --kb <KB> count  --sources kharaj amwal --models claude-opus-5-5
  python -I -X utf8 -m kbengine.translate --kb <KB> submit --sources kharaj amwal --model claude-opus-5-5
  python -I -X utf8 -m kbengine.translate --kb <KB> status | collect
"""
import argparse, fnmatch, json, os, sqlite3, sys
from kbengine.config import current, API_LIB

if API_LIB:
    sys.path.insert(0, API_LIB)
import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

OUT = os.path.join(current().rag, "translations")
JOBS = os.path.join(OUT, "batches.json")

# Batch prices in USD per million tokens (half the normal price), from the claude-api reference, Nov 2026.
BATCH_PRICE = {"claude-opus-5-5": (2.0, 10.0), "claude-sonnet-5-5": (1.0, 5.0),
               "claude-haiku-5-5": (0.05, 0.25), "claude-fable-5-2": (4.0, 20.0)}


def system_for(source):
    """The KB's translation prompt for a source: the first matching rule, else the default."""
    kb = current()
    tp = kb.j.get("translate_prompts", {})
    for pat, f in tp.get("rules", []):
        if fnmatch.fnmatch(source, pat):
            return open(kb.path(f), encoding="utf-8").read()
    return open(kb.path(tp["default"]), encoding="utf-8").read()


def key():
    """The API key: environment variable KB_ANTHROPIC_KEY (kept apart from ANTHROPIC_API_KEY on purpose), then the
    Windows user variable of the same name."""
    k = os.environ.get("KB_ANTHROPIC_KEY", "").strip()
    if not k and sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as h:
            k = winreg.QueryValueEx(h, "KB_ANTHROPIC_KEY")[0].strip()
    if not k:
        raise SystemExit("Set KB_ANTHROPIC_KEY to an Anthropic API key first.")
    return k


def client():
    return anthropic.Anthropic(api_key=key(), max_retries=5)


def dbs():
    """The base database (if the KB has one) + the later databases kb-*.sqlite: books may be in any of them."""
    import glob
    kb = current()
    return ([kb.base_db] if kb.base_db else []) + sorted(glob.glob(os.path.join(kb.rag, kb.db_glob)))


def passages(sources, ids=None):
    """ids: optional ["a-b", ...] passage-id ranges, to translate only part of a book (e.g. the Muqaddima)."""
    q = "select id, source, heading, text from passages where source in (%s) order by id" % ",".join("?" * len(sources))
    rows = sorted(r for db in dbs() for r in sqlite3.connect(db).execute(q, sources).fetchall())
    if ids:
        rng = [tuple(map(int, x.split("-"))) for x in ids]
        rows = [r for r in rows if any(lo <= r[0] <= hi for lo, hi in rng)]
    return rows


def user_text(heading, text):
    return ("Heading: %s\n\n%s" % (heading, text)) if heading else text


def params(model, heading, text, source=""):
    p = dict(model=model, max_tokens=16000, system=system_for(source),
             messages=[{"role": "user", "content": user_text(heading, text)}])
    if model == "claude-opus-5-5":
        p["output_config"] = {"effort": "low"}          # thinking cannot be turned off on Opus 5.5
    elif model == "claude-haiku-5-5":
        p["thinking"] = {"type": "disabled"}            # allowed at effort high or below
    return MessageCreateParamsNonStreaming(**p)


def count(args):
    c = client()
    rows = passages(args.sources, args.ids)
    chars = sum(len(r[3]) for r in rows)
    print("%d passages, %d Arabic characters (%s)" % (len(rows), chars, ", ".join(args.sources)))
    for model in args.models:
        # one system prompt per request; the passages are counted in chunks (free endpoint)
        sys_tok = c.messages.count_tokens(model=model, system=system_for(""),
                                          messages=[{"role": "user", "content": "x"}]).input_tokens
        body, chunk, size = 0, [], 0
        for r in rows + [None]:
            if r is not None:
                t = user_text(r[2], r[3])
                if size + len(t) < 150_000:
                    chunk.append(t); size += len(t)
                    continue
            if chunk:
                body += c.messages.count_tokens(model=model, messages=[{"role": "user", "content": "\n\n".join(chunk)}]).input_tokens
            chunk, size = ([user_text(r[2], r[3])], len(r[3])) if r is not None else ([], 0)
        inp = body + sys_tok * len(rows)
        pin, pout = BATCH_PRICE[model]
        lo, hi = 0.6 * body, 1.0 * body                 # English output vs Arabic input tokens (estimate)
        if model == "claude-opus-5-5":
            lo, hi = lo * 1.1, hi * 1.4                 # low-effort thinking on top
        print("%-18s input %8d tokens = $%.2f | output est. %d-%d tokens = $%.2f-%.2f | TOTAL about $%.2f-%.2f" % (
            model, inp, inp * pin / 1e6, lo, hi, lo * pout / 1e6, hi * pout / 1e6,
            (inp * pin + lo * pout) / 1e6, (inp * pin + hi * pout) / 1e6))


def load_jobs():
    return json.load(open(JOBS, encoding="utf-8")) if os.path.exists(JOBS) else []


def submit(args):
    c = client()
    rows = passages(args.sources, args.ids)
    done = set()
    for s in args.sources:
        f = os.path.join(OUT, args.model, s + ".jsonl")
        if os.path.exists(f):
            done |= {json.loads(l)["id"] for l in open(f, encoding="utf-8")}
    rows = [r for r in rows if r[0] not in done]
    if args.sample:                                     # a few passages spread across the books, for a trial
        rows = rows[:: max(1, len(rows) // args.sample)][: args.sample]
    rows = rows[: args.limit or None]
    if not rows:
        print("nothing to do"); return
    reqs = [Request(custom_id="p%d" % r[0], params=params(args.model, r[2], r[3], r[1])) for r in rows]
    b = c.messages.batches.create(requests=reqs)
    jobs = load_jobs()
    jobs.append({"batch": b.id, "model": args.model, "sources": args.sources, "n": len(reqs), "collected": False})
    os.makedirs(OUT, exist_ok=True)
    json.dump(jobs, open(JOBS, "w", encoding="utf-8"), indent=1)
    print("submitted", b.id, "with", len(reqs), "passages for", args.model)


def status(args):
    c = client()
    for j in load_jobs():
        b = c.messages.batches.retrieve(j["batch"])
        print(j["batch"], j["model"], ",".join(j["sources"]), b.processing_status, b.request_counts,
              "collected" if j["collected"] else "")


def collect(args):
    c = client()
    jobs = load_jobs()
    src = {i: s for db in dbs() for i, s in sqlite3.connect(db).execute("select id, source from passages")}
    for j in jobs:
        if j["collected"]:
            continue
        b = c.messages.batches.retrieve(j["batch"])
        if b.processing_status != "ended":
            print(j["batch"], "still", b.processing_status); continue
        files, usage, bad = {}, [0, 0], []
        for res in c.messages.batches.results(j["batch"]):
            pid = int(res.custom_id[1:])
            if res.result.type != "succeeded":
                bad.append((pid, res.result.type)); continue
            m = res.result.message
            usage[0] += m.usage.input_tokens; usage[1] += m.usage.output_tokens
            text = "".join(x.text for x in m.content if x.type == "text").strip()
            if m.stop_reason != "end_turn" or not text:
                bad.append((pid, m.stop_reason)); continue
            f = os.path.join(OUT, j["model"], src[pid] + ".jsonl")
            files.setdefault(f, []).append({"id": pid, "en": text})
        for f, recs in files.items():
            os.makedirs(os.path.dirname(f), exist_ok=True)
            with open(f, "a", encoding="utf-8") as h:
                for r in sorted(recs, key=lambda r: r["id"]):
                    h.write(json.dumps(r, ensure_ascii=False) + "\n")
        pin, pout = BATCH_PRICE[j["model"]]
        j.update(collected=True, input_tokens=usage[0], output_tokens=usage[1],
                 cost_usd=round((usage[0] * pin + usage[1] * pout) / 1e6, 2), failed=bad)
        print(j["batch"], j["model"], "saved", sum(len(v) for v in files.values()), "| failed", len(bad),
              "| tokens in/out", usage, "| cost $%.2f" % j["cost_usd"])
    json.dump(jobs, open(JOBS, "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("count"); a.add_argument("--sources", nargs="+", required=True)
    a.add_argument("--ids", nargs="+", help="passage-id ranges a-b")
    a.add_argument("--models", nargs="+", default=["claude-opus-5-5", "claude-haiku-5-5"])
    a = sp.add_parser("submit"); a.add_argument("--sources", nargs="+", required=True)
    a.add_argument("--ids", nargs="+", help="passage-id ranges a-b")
    a.add_argument("--model", required=True); a.add_argument("--limit", type=int, default=0)
    a.add_argument("--sample", type=int, default=0)
    sp.add_parser("status"); sp.add_parser("collect")
    args = ap.parse_args()
    {"count": count, "submit": submit, "status": status, "collect": collect}[args.cmd](args)
