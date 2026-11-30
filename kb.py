r"""Run any engine command for any KB (works with python -I, which ignores PYTHONPATH and the current folder):

  python -I -X utf8 path\to\grounded-rag-engine\kb.py add       --kb path\to\demo-kb --list
  python -I -X utf8 path\to\grounded-rag-engine\kb.py translate --kb path\to\demo-kb count --sources <part>
  python -I -X utf8 path\to\grounded-rag-engine\kb.py embed     --kb path\to\demo-kb
  python -I -X utf8 path\to\grounded-rag-engine\kb.py scan      --kb path\to\demo-kb status
  python -I -X utf8 path\to\grounded-rag-engine\kb.py quality   --kb path\to\demo-kb <file> ...
  python    -X utf8 path\to\grounded-rag-engine\kb.py mcp       --kb path\to\demo-kb [--selftest]
  python -I -X utf8 path\to\grounded-rag-engine\kb.py cards     --kb path\to\cards-kb check     (card KBs only)
"""
import os, runpy, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
CMDS = {"add": "kbengine.add", "translate": "kbengine.translate", "embed": "kbengine.embed", "scan": "kbengine.scan",
        "quality": "kbengine.quality", "mcp": "kbengine.mcp_server", "cards": "kbengine.cards"}
if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
    raise SystemExit(__doc__)
mod = CMDS[sys.argv.pop(1)]
sys.argv[0] = mod
from kbengine.config import current
current()                                    # take --kb out of sys.argv before the command reads its arguments
runpy.run_module(mod, run_name="__main__", alter_sys=True)
