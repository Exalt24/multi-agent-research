"""python -m app.video_pipeline "a 30 second explainer on ..." --seconds 30 --out out/demo"""

import argparse

from ddgs import DDGS

from ..core.llm import get_groq_llm
from .graph import build_graph


def web_search(query: str) -> list:
    with DDGS() as ddgs:
        return [{"title": r.get("title", ""), "url": r.get("href", ""), "snippet": r.get("body", "")}
                for r in ddgs.text(query, max_results=6)]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("brief")
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--out", default="out/video")
    args = parser.parse_args()
    model = get_groq_llm(0.4)
    graph = build_graph(lambda prompt: model.invoke(prompt).content, web_search)
    result = graph.invoke({"brief": args.brief, "seconds": args.seconds, "out_dir": args.out})
    print("\n".join(result["log"]))
    print(result["status"])
    return 0 if result["status"] == "ready" else 1


if __name__ == "__main__":
    raise SystemExit(main())
