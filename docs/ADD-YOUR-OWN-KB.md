# Add your own knowledge base

One engine serves any number of knowledge bases (KBs). A KB is just a folder with its texts and three small files;
the engine is never copied into it.

```
my-kb/
  kb.json          settings: name, connector name, database families, id ranges, models, prompts
  parts.json       the texts ("parts") that go into the RAG, and the groups they belong to
  CONNECTOR.md     the rules the connector gives Claude (for example "grounded or silent")
  SOURCES.tsv      one line per collected file: path, URL, title, author, year, date, licence, sha256
  texts/ ...       the texts themselves (.txt; the original PDF/HTML beside each)
  rag/             the built databases (*.sqlite), vectors (parts/*.npy) and translations
```

## 1. kb.json

| Key | Meaning | Demo value |
|---|---|---|
| `name`, `title`, `connector` | the KB's name; the MCP connector's name and title | `demo-kb` |
| `texts_dir`, `rag_dir` | where the texts are; where the databases go | `.`, `rag` |
| `base_db` | a first, frozen database (or `null`) | `null` |
| `families` | database families: the first for open texts, the second for private copies | `kb-demo`, `kb-demo-private` |
| `first_id`, `id_step` | passage-id ranges: file *k* of family *j* starts at `first_id + ((k-1)·families + j)·id_step` | 1,000,000 / 1,000,000 |
| `max_db_mb` | no database file grows past this (GitHub refuses files over 100 MB) | 90 |
| `embedding_model` | the sentence-embedding model | `BAAI/bge-m3` |
| `translation_model` | the Claude model for search-aid translations | `claude-opus-5-5` |
| `quality.word_lists` | correctly typed texts per language, from which the readability lock learns real words | the demo's own texts |
| `wording`, `verses`, `search_description` | the connector's own words and tools | see `demo-kb/kb.json` |

## 2. Collect the texts, each with its reference

Write a batch file, one JSON object per line, and run the collector:

```jsonl
{"kind": "archive", "id": "secondtreatiseof07370gut", "folder": "texts/founding", "name": "locke-1690-second-treatise", "title": "Second Treatise of Government", "author": "John Locke", "year": "1690", "why": "justice by law and consent"}
{"kind": "url", "folder": "texts/un", "name": "udhr-1948", "url": "https://www.un.org/sites/un2.un.org/files/2021/03/udhr.pdf", "title": "Universal Declaration of Human Rights", "author": "UN General Assembly", "year": "1948", "licence": "UN, free to reproduce", "why": "Art. 25", "must_contain": "standard of living"}
{"kind": "wiki", "folder": "texts/background", "name": "wikipedia-laicite", "title": "Secularism in France", "why": "finding aid"}
{"kind": "data", "ext": "csv", "folder": "data", "name": "world-bank-poverty", "url": "https://api.worldbank.org/pip/v1/pip?country=all&year=all&povline=3&format=csv", "title": "World Bank PIP", "author": "World Bank", "year": "2026", "licence": "CC BY 4.0", "why": "poverty record"}
```

```
set KB_ROOT=path\to\my-kb
python -I -X utf8 collector\collect.py my-batch.jsonl            add --quick for news batches
```

Kinds: `url` (PDF or web page; several copies may be given in `urls`), `archive` (a public-domain book from the
Internet Archive, Project Gutenberg's typed text first), `wiki` (a Wikipedia or Wikisource page, with the links it
cites saved beside it), `news` (title, date and author read from the page itself), `data` (CSV / Excel / JSON, kept
as data and never put into the RAG). Helpers find what to collect: `openalex_find.py` + `pick_papers.py` (open-access
papers), `archive_find.py` (public-domain books), `make_wiki_batch.py`, `make_news_batch.py` (reports the background
pages cite), `retry_papers.py` (other open-access copies of refused papers). `update_manual_list.py` lists everything
that could not be fetched, so nothing is dropped silently.

## 3. Check readability, list the parts, build

```
python -I -X utf8 collector\readability_report.py                 writes READABILITY.md
python -I -X utf8 collector\make_parts.py                         writes parts.json (readable texts only)
python -I -X utf8 kb.py add --kb path\to\my-kb --list
python -I -X utf8 kb.py add --kb path\to\my-kb --group <group>    one group at a time; resumable
```

Part kinds in `parts.json`: `book` (cut at headings and about 1,200 letters; page marks `[p N]` / `[vol V p N]`
become the reference), `hadith` (numbered reports with an Arabic and an English file), `custom` (your own builder
module) and `cards` (structured Markdown cards you write yourself, checked by `kb.py cards check`).

## 4. Connect it to Claude

```
claude mcp add --scope user my-kb -- python -X utf8 path\to\grounded-rag-engine\kbengine\mcp_server.py --kb path\to\my-kb
```

Each KB gets its own connector; two KBs are never mixed in one search.
