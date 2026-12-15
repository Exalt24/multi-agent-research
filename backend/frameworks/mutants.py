"""Remove one piece of wiring at a time and check the tests notice.

Each mutant is a single text change to a copy of the frameworks package; the test suite must fail on it. A mutant whose target text is no
longer in the source counts as stale and fails the run, so the list cannot rot silently.

Run from backend/:  python -m frameworks.mutants
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parent

MUTANTS = [
    ("crew_pipeline.py", "process=Process.sequential", "process=Process.hierarchical", "crew no longer sequential"),
    ("crew_pipeline.py", "agent=analyst, context=[research]", "agent=analyst, context=[]", "analyst loses the researcher's output"),
    ("crew_pipeline.py", "tools=[search_tool], llm=llm", "tools=[], llm=llm", "researcher loses the search tool"),
    ("crew_pipeline.py", 'backstory="Turns findings into a comparison.", llm=llm', 'backstory="Turns findings into a comparison.", tools=[search_tool], llm=llm', "analyst also gets the search tool"),
    ("crew_pipeline.py", "tasks=[research, analyse, write], process", "tasks=[research, write, analyse], process", "task order changed"),
    ("crew_pipeline.py", "        tool_log.append(company)\n", "", "tool calls no longer recorded"),
    ("crew_pipeline.py", 'lines.append("DATA GAPS: "', 'lines.append("GAPS: "', "analyst stops labelling data gaps"),
    ("crew_pipeline.py", "if self.fail_on == role:", "if False and self.fail_on == role:", "stand-in failure switch dead"),
    ("autogen_pipeline.py", "TextMentionTermination(APPROVAL_WORD) | MaxMessageTermination(max_messages)", "MaxMessageTermination(max_messages)", "approval word no longer stops the run"),
    ("autogen_pipeline.py", "TextMentionTermination(APPROVAL_WORD) | MaxMessageTermination(max_messages)", "TextMentionTermination(APPROVAL_WORD)", "message cap removed"),
    ("autogen_pipeline.py", "tools=[search_company_tool], reflect_on_tool_use=True", "reflect_on_tool_use=True", "researcher loses the search tool"),
    ("autogen_pipeline.py", "tools=[search_company_tool], reflect_on_tool_use=True", "tools=[search_company_tool], reflect_on_tool_use=False", "tool result no longer reflected on"),
    ("autogen_pipeline.py", "RoundRobinGroupChat([researcher, reviewer]", "RoundRobinGroupChat([reviewer, researcher]", "speaking order swapped"),
    ("autogen_pipeline.py", 'if "PRICING COMPARISON" in last:', "if True:", "reviewer approves the first draft"),
    ("autogen_pipeline.py", 'any("REVISE" in _text(m) for m in messages)', 'any("REVISEX" in _text(m) for m in messages)', "researcher ignores the review"),
    ("fixtures.py", 'rest.startswith("pricing:")', 'rest.startswith("price:")', "pricing lines no longer found"),
]


def run_mutant(index: int, file: str, old: str, new: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "frameworks"
        shutil.copytree(PKG, work, ignore=shutil.ignore_patterns("__pycache__", "*.json", "mutants.py"))
        target = work / file
        source = target.read_text(encoding="utf-8")
        if source.count(old) != 1:
            return "STALE"
        target.write_text(source.replace(old, new), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "frameworks", "-q", "-x", "-p", "no:cacheprovider", "-W", "ignore::DeprecationWarning"],
            cwd=tmp, capture_output=True, text=True, timeout=240,
        )
        return "SURVIVED" if proc.returncode == 0 else "caught"


def main() -> int:
    results = []
    for i, (file, old, new, label) in enumerate(MUTANTS, 1):
        verdict = run_mutant(i, file, old, new)
        results.append(verdict)
        print(f"{i:2d}. {verdict:8s} {file}: {label}", flush=True)
    caught = results.count("caught")
    print(f"{caught} of {len(MUTANTS)} mutants caught")
    return 0 if caught == len(MUTANTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
