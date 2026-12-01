"""Part 6 — GraphRAG: answer by walking the knowledge graph, not by ranking chunks.

    seeds     entities/symbols named in the question  +  pages BM25 likes best
    expand    breadth-first walk up to `hops`, skipping structural edges and hub nodes
    textualize  typed facts  "head -[REL]-> tail  (source; evidence)"  + best chunk per reached page

Global/community summaries (Edge et al., 2024) are a stretch goal; this is the *local* variant.

    python -m kb.graph_rag "Can I use the 3D view together with map mode?"
    python -m kb.graph_rag --related "map mode"
"""
from __future__ import annotations

import argparse
import re
from collections import deque
from functools import lru_cache

from . import llm
from .flat_rag import generate
from .graph_build import canon, load
from .retriever import get_retriever, tokenize

SKIP_RELATIONS = {"IN_SECTION", "NEXT", "MEMBER_OF"}   # structural: they connect everything to everything
HUB_DEGREE = 40                                        # do not expand *through* nodes busier than this
MAX_FACTS = 40
MAX_PAGES = 6


@lru_cache(maxsize=1)
def graph():
    return load()


def _label(g, n: str) -> str:
    return g.nodes[n].get("label", n)


# --------------------------------------------------------------------------- seeds
def seeds(question: str, g=None, k_pages: int = 3) -> list[str]:
    """Return seed node ids for the question, most specific first, no duplicates:
      1. every Symbol / Entity node whose canonical label occurs in the question
         (match whole words; for single-word labels require length >= 4 to avoid noise),
      2. the pages of the top-`k_pages` BM25 chunks for the question ("page:<slug>").
    """
    g = g or graph()
    q_canon = canon(question)
    candidates = []
    for n, d in g.nodes(data=True):
        if d.get("type") in ("Page", "Section", None):
            continue
        lbl = canon(d.get("label", ""))
        if not lbl or (" " not in lbl and "." not in lbl and len(lbl) < 4):
            continue
        candidates.append((len(lbl), n, lbl))
    out: list[str] = []
    for _, n, lbl in sorted(candidates, reverse=True):
        if re.search(r"(?<![a-z0-9_.])" + re.escape(lbl) + r"(?![a-z0-9_.])", q_canon):
            out.append(n)
    for c in get_retriever().search(question, k_pages):
        pid = f"page:{c['slug']}"
        if pid in g:
            out.append(pid)
    return list(dict.fromkeys(out))


# --------------------------------------------------------------------------- expand
def expand(g, start: list[str], hops: int = 2) -> tuple[set[str], list[tuple]]:
    """Breadth-first walk from the seeds over edges in BOTH directions (g.out_edges and
    g.in_edges), up to `hops` steps. Ignore edges whose relation is in SKIP_RELATIONS.
    A node with total degree > HUB_DEGREE may be reached but is not expanded further
    (seeds are always expanded). Returns (visited nodes, list of traversed edges as
    (u, v, data) tuples, each edge once)."""
    seed_set = set(start)
    visited = {n for n in start if n in g}
    q = deque((n, 0) for n in start if n in g)
    seen_edges: set[tuple] = set()
    edges: list[tuple] = []
    while q:
        n, depth = q.popleft()
        if depth >= hops:
            continue
        if n not in seed_set and g.degree(n) > HUB_DEGREE:
            continue
        for u, v, k, d in list(g.out_edges(n, keys=True, data=True)) + list(g.in_edges(n, keys=True, data=True)):
            if d.get("relation") in SKIP_RELATIONS:
                continue
            ekey = (u, v, k)
            if ekey not in seen_edges:
                seen_edges.add(ekey)
                edges.append((u, v, d))
            nbr = v if u == n else u
            if nbr not in visited:
                visited.add(nbr)
                q.append((nbr, depth + 1))
    return visited, edges


# --------------------------------------------------------------------------- textualize
def _edge_score(d: dict, question_tokens: set[str], g, u, v) -> float:
    """Prefer semantic (llm) edges and edges whose endpoints share words with the question."""
    words = set(tokenize(_label(g, u) + " " + _label(g, v)))
    return {"llm": 3.0, "derived": 1.0}.get(d.get("layer"), 0.5) + len(words & question_tokens)


def textualize(g, question: str, nodes: set[str], edges: list[tuple]) -> tuple[str, list[str]]:
    """Turn the subgraph into LLM context. Returns (context text, page slugs used).

    * Facts: keep llm-layer and RELATED/LINKS_TO/MENTIONS edges, rank them with _edge_score,
      keep the top MAX_FACTS, one line each:
          Chart.layout -[REQUIRES]-> chart.load   [graph-nexus-api-chart-layout] "evidence..."
      (llm edges carry an evidence quote; other edges just the source slug).
    * Passages: for the reached pages (page:<slug> nodes), rank them by how many kept facts
      cite them, keep MAX_PAGES, and add the best BM25 chunk *from that page* for the question.
      Format passages as "[slug] text" so generate() can cite them.
    """
    q_toks = set(tokenize(question))
    kept_edges = [
        (u, v, d) for u, v, d in edges
        if d.get("layer") == "llm" or d.get("relation") in ("RELATED", "LINKS_TO", "MENTIONS")
    ]
    kept_edges.sort(key=lambda e: -_edge_score(e[2], q_toks, g, e[0], e[1]))
    kept_edges = kept_edges[:MAX_FACTS]

    fact_lines = []
    page_counts: dict[str, int] = {}
    for u, v, d in kept_edges:
        src = d.get("source", "")
        ev = f' "{d["evidence"]}"' if d.get("layer") == "llm" and d.get("evidence") else ""
        fact_lines.append(f"{_label(g, u)} -[{d['relation']}]-> {_label(g, v)}   [{src}]{ev}")
        for node in (u, v):
            if node.startswith("page:") and node in nodes:
                slug = node[5:]
                page_counts[slug] = page_counts.get(slug, 0) + 1
        if src and f"page:{src}" in nodes:
            page_counts[src] = page_counts.get(src, 0) + 1

    for node in nodes:
        if node.startswith("page:"):
            page_counts.setdefault(node[5:], 0)

    top_slugs = [s for s, _ in sorted(page_counts.items(), key=lambda x: -x[1])[:MAX_PAGES]]
    ret = get_retriever()
    scores = ret.bm25.scores(tokenize(question))
    passages = []
    for slug in top_slugs:
        idxs = [i for i, c in enumerate(ret.chunks) if c["slug"] == slug]
        if idxs:
            best = max(idxs, key=lambda i: scores[i])
            passages.append(f"[{slug}] {ret.chunks[best]['text']}")

    parts = []
    if fact_lines:
        parts.append("Knowledge graph facts:\n" + "\n".join(fact_lines))
    if passages:
        parts.append("Page passages:\n" + "\n\n".join(passages))
    return "\n\n".join(parts), top_slugs


# --------------------------------------------------------------------------- answer
def answer(question: str, hops: int = 2, hybrid: bool = False) -> dict:
    """GraphRAG answer. hybrid=True also appends the flat-RAG top-4 chunks (graph + text)."""
    g = graph()
    start = seeds(question, g)
    nodes, edges = expand(g, start, hops)
    context, pages = textualize(g, question, nodes, edges)
    if hybrid:
        extra = [c for c in get_retriever().search(question, 4) if c["slug"] not in pages]
        context += "\n\n" + "\n\n".join(f"[{c['slug']}] {c['text']}" for c in extra)
        pages += list(dict.fromkeys(c["slug"] for c in extra))
    return {"answer": generate(question, context), "pages": pages, "seeds": start[:10],
            "subgraph": {"nodes": len(nodes), "edges": len(edges)},
            "context_tokens": llm.approx_tokens(context)}


def global_answer(question: str, k_comms: int = 4) -> dict:
    """Global GraphRAG search over Louvain community summaries (plus top-2 BM25 chunks)."""
    import json
    from . import config
    path = config.OUT / "communities.json"
    if not path.exists():
        raise SystemExit("out/communities.json missing: run `python -m kb.graph_build --communities` first")
    comms = json.loads(path.read_text(encoding="utf-8"))
    from .retriever import BM25
    bm = BM25([tokenize(c["summary"]) for c in comms])
    top = [comms[i] for i, _ in bm.top(tokenize(question), k_comms)] or comms[:k_comms]
    ctx_parts = [f"[community:{c['id']}] (pages: {', '.join(c['pages'][:6])})\n{c['summary']}" for c in top]
    pages = list(dict.fromkeys(p for c in top for p in c["pages"]))
    extra = get_retriever().search(question, 2)
    ctx_parts.extend(f"[{c['slug']}] {c['text']}" for c in extra)
    pages = list(dict.fromkeys(list(dict.fromkeys(c["slug"] for c in extra)) + pages))
    context = "\n\n".join(ctx_parts)
    return {"answer": generate(question, context), "pages": pages[:MAX_PAGES],
            "communities": [c["id"] for c in top], "context_tokens": llm.approx_tokens(context)}


def related(entity: str, g=None) -> list[str]:
    """Every semantic (llm-layer) edge touching an entity, for exploration in class."""
    g = g or graph()
    key = canon(entity)
    nodes = [n for n, d in g.nodes(data=True) if canon(d.get("label", "")) == key]
    out = []
    for n in nodes:
        for u, v, d in list(g.out_edges(n, data=True)) + list(g.in_edges(n, data=True)):
            if d.get("layer") == "llm":
                out.append(f"{_label(g, u)} -[{d['relation']}]-> {_label(g, v)}  [{d['source']}]")
    return sorted(set(out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--related")
    ap.add_argument("--hybrid", action="store_true")
    ap.add_argument("--global", dest="use_global", action="store_true", help="use Louvain community summaries")
    args = ap.parse_args()
    if args.related:
        print("\n".join(related(args.related)) or "(no semantic edges: did you build with the LLM layer?)")
    elif args.use_global:
        q = " ".join(args.question) or "Which centrality measures take link direction into account?"
        out = global_answer(q)
        print(out["answer"], "\n\ncommunities:", out["communities"], "| pages:", ", ".join(out["pages"]))
    else:
        q = " ".join(args.question) or "Can I use the 3D view together with map mode?"
        out = answer(q, hybrid=args.hybrid)
        print(out["answer"], "\n\npages:", ", ".join(out["pages"]))
        print("seeds:", out["seeds"], "| subgraph:", out["subgraph"])
