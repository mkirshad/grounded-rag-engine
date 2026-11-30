r"""Which KB the engine works on, and its settings (kb.json + parts.json in the KB's own folder).

The KB is chosen by  --kb <folder>  on the command line (taken out of sys.argv here), else the environment
variable KB_ROOT. Nothing KB-specific lives in the engine: paths, database families, id ranges, prompts and the
connector's name all come from the KB folder."""
import json, os, sys

ENGINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# optional extra library folders (e.g. packages installed with pip --target)
MCP_LIB = os.environ.get("KB_MCP_LIB", "")      # optional extra library folder for the mcp package
API_LIB = os.environ.get("KB_API_LIB", "")      # optional extra library folder for the anthropic package


class KB:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        j = self.j = json.load(open(os.path.join(self.root, "kb.json"), encoding="utf-8"))
        self.name = j["name"]
        self.title = j.get("title", self.name)
        self.connector = j.get("connector", self.name)
        self.texts = self.path(j.get("texts_dir", "."))
        self.rag = self.path(j.get("rag_dir", "rag"))
        self.local = self.path(j.get("local_modules_dir", j.get("rag_dir", "rag")))
        b = j.get("base_db")
        self.base_name = b["name"] if b else None
        self.base_db = os.path.join(self.rag, b["name"] + ".sqlite") if b else None
        self.base_vec = os.path.join(self.rag, b["vectors"]) if b and b.get("vectors") else None
        self.frozen = {b["name"]} if b and b.get("frozen") else set()
        self.families = list(j["families"])
        self.private_families = set(j.get("private_families", []))
        self.first_id, self.id_step = int(j["first_id"]), int(j["id_step"])
        self.max_files = int(j.get("max_files_per_family", 9))
        self.max_db = int(j.get("max_db_mb", 90) * 1_000_000)
        self.bytes_per_char = float(j.get("bytes_per_char", 3.6))
        self.model = j.get("embedding_model", "BAAI/bge-m3")
        self.translation_model = j.get("translation_model", "claude-opus-5-5")
        self.db_glob = j.get("db_glob", "kb-*.sqlite")
        pf = self.path(j.get("parts_file", "parts.json"))
        p = json.load(open(pf, encoding="utf-8")) if os.path.exists(pf) else {}
        self.parts, self.groups = p.get("parts", {}), p.get("groups", {})

    def path(self, p):
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(self.root, p))

    def text(self, key, default=""):
        """A text setting kept in its own file (prompts, the connector's instructions), read exactly."""
        f = self.j.get(key)
        return open(self.path(f), encoding="utf-8").read() if f else default   # universal newlines: git may store CRLF

    def dbs(self):
        """Every database name -> its first passage id, in the order the old add_to_rag.DBS had:
        base, then file 1 of each family, file 2 of each family, ... (kb-more 1M, kb-private 2M, kb-more-2 3M, ...)."""
        d = {self.base_name: 0} if self.base_name else {}
        n = len(self.families)
        for k in range(1, self.max_files + 1):
            for j, fam in enumerate(self.families):
                d[fam + ("" if k == 1 else "-%d" % k)] = self.first_id + ((k - 1) * n + j) * self.id_step
        return d

    def family(self, part):
        return self.parts[part]["family"]

    def first_dbs(self):
        """The databases add.py always opens (creating them if missing): the base and file 1 of each family."""
        return ([self.base_name] if self.base_name else []) + list(self.families)


_current = None


def current():
    global _current
    if _current is None:
        root = None
        if "--kb" in sys.argv:
            i = sys.argv.index("--kb")
            root = sys.argv[i + 1]
            del sys.argv[i:i + 2]
        root = root or os.environ.get("KB_ROOT")
        if not root:
            raise SystemExit("Which KB? Give --kb <folder> or set KB_ROOT (e.g. F:\\Research-Work\\KB).")
        _current = KB(root)
    return _current


def use(root):
    """Choose the KB from code (wrappers, tests)."""
    global _current
    _current = KB(root)
    return _current


def default(root):
    """The old scripts of a KB (wrappers): use this KB unless --kb / KB_ROOT already chose one."""
    global _current
    if _current is None and "--kb" not in sys.argv and not os.environ.get("KB_ROOT"):
        _current = KB(root)
    return current()
