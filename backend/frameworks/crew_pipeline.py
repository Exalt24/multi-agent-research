"""The research task as a CrewAI crew: researcher (with one search tool), analyst, writer, run in sequence.

The model is a stand-in (ScriptedCrewLLM) that answers in CrewAI's ReAct text format from rules, so the crew, its task order and its tool
dispatch are the real CrewAI code paths and the run needs no key and no network.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from typing import Any

# CrewAI phones home and may ask to view traces on first use; both are switched off before it is imported.
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("CREWAI_STORAGE_DIR", os.path.join(tempfile.gettempdir(), "crewai_store"))

from crewai import Agent, BaseLLM, Crew, Process, Task  # noqa: E402
from crewai.tools import tool  # noqa: E402

from .fixtures import COMPANIES, QUERY, NoResults, gap_companies, pricing_lines, search_company  # noqa: E402

ROLES = ("Market Researcher", "Data Analyst", "Report Writer")


class ScriptedCrewLLM(BaseLLM):
    """Deterministic chat model for CrewAI. Pass `fail_on` (a role name) to make that role's call raise."""

    llm_type: str = "scripted"
    model: str = "scripted-crew-llm"
    fail_on: str | None = None
    calls: list[dict[str, str]] = []

    def supports_function_calling(self) -> bool:
        return False  # keeps CrewAI on its text (ReAct) tool loop

    def supports_stop_words(self) -> bool:
        return False

    def get_context_window_size(self) -> int:
        return 8192

    def call(self, messages, tools=None, callbacks=None, available_functions=None, from_task=None, from_agent=None, response_model=None):
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]
        system = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "system")
        text = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") != "system")
        role = next((r for r in ROLES if f"You are {r}." in system), "unknown")
        has_observation = "Observation:" in text  # the system prompt names the word too, so only the conversation counts
        self.calls.append({"role": role, "after_tool": str(has_observation)})
        if self.fail_on == role:
            raise RuntimeError(f"stand-in model failure for {role}")
        return self._answer(role, text, has_observation)

    def _answer(self, role: str, text: str, has_observation: bool) -> str:
        if role == "Market Researcher":
            if not has_observation:
                companies = _companies_in(text)
                return (
                    "Thought: I need the findings for the first company.\n"
                    "Action: search_company\n"
                    f"Action Input: {json.dumps({'company': companies[0]})}"
                )
            observed = _observations(text)
            remaining = [c for c in _companies_in(text) if f"{c} |" not in observed and f"No results for {c}" not in observed]
            if remaining:
                return (
                    "Thought: One company still has no findings.\n"
                    "Action: search_company\n"
                    f"Action Input: {json.dumps({'company': remaining[0]})}"
                )
            return "Thought: I have what I need.\nFinal Answer: " + _research_summary(observed, _companies_in(text))
        if role == "Data Analyst":
            findings = _context(text)
            gaps = gap_companies(findings)
            lines = ["PRICING COMPARISON"] + pricing_lines(findings)
            if gaps:
                lines.append("DATA GAPS: " + ", ".join(gaps))
            return "Thought: The findings are enough to compare.\nFinal Answer: " + "\n".join(lines)
        analysis = _context(text)
        return "Thought: I can write the report now.\nFinal Answer: " + "\n".join(["REPORT", f"Question: {QUERY}", analysis])


def _companies_in(text: str) -> list[str]:
    m = re.search(r"Companies:\s*([^\n]+)", text)
    return [c.strip() for c in m.group(1).split(",")] if m else list(COMPANIES)


def _observations(text: str) -> str:
    return "\n".join(re.findall(r"Observation:\s*(.*?)(?=\nThought:|\Z)", text, flags=re.S))


def _research_summary(observed: str, companies: list[str]) -> str:
    out = []
    for company in companies:
        got = [ln for ln in observed.splitlines() if ln.startswith(f"{company} |")]
        out.extend(got or [f"{company} | gap: no results found"])
    return "\n".join(out)


def _context(text: str) -> str:
    """The previous task's output, which CrewAI places under 'This is the context you're working with:'."""
    m = re.search(r"This is the context you're working with:\s*(.*?)(?:\n\nProvide your complete response|\n\nBegin!|\Z)", text, flags=re.S)
    return m.group(1).strip() if m else ""


@dataclass
class CrewRun:
    output: str
    task_order: list[str]
    llm_calls: list[dict[str, str]]
    tool_calls: list[str]
    seconds: float
    task_outputs: dict[str, str] = field(default_factory=dict)


def build_crew(llm: BaseLLM, tool_log: list[str], companies: list[str] | None = None) -> tuple[Crew, list[Task]]:
    """A sequential crew of three agents; only the researcher holds the search tool."""
    companies = companies or COMPANIES

    @tool("search_company")
    def search_tool(company: str) -> str:
        """Look up the canned findings for one company by name."""
        tool_log.append(company)
        try:
            return search_company(company)
        except NoResults as exc:
            return str(exc)

    researcher = Agent(role="Market Researcher", goal="Collect the facts for each company", backstory="Reads search results and keeps only labelled facts.", tools=[search_tool], llm=llm, allow_delegation=False, verbose=False)
    analyst = Agent(role="Data Analyst", goal="Compare the companies on price", backstory="Turns findings into a comparison.", llm=llm, allow_delegation=False, verbose=False)
    writer = Agent(role="Report Writer", goal="Write the final report", backstory="Writes short plain reports.", llm=llm, allow_delegation=False, verbose=False)

    research = Task(description=f"{QUERY}.\nCompanies: {', '.join(companies)}\nSearch each company once.", expected_output="One labelled line per fact", agent=researcher)
    analyse = Task(description="Compare the companies on price from the findings.", expected_output="A pricing comparison", agent=analyst, context=[research])
    write = Task(description="Write the report from the analysis.", expected_output="A short report", agent=writer, context=[analyse])
    crew = Crew(agents=[researcher, analyst, writer], tasks=[research, analyse, write], process=Process.sequential, verbose=False)
    return crew, [research, analyse, write]


def run_crew(companies: list[str] | None = None, fail_on: str | None = None) -> CrewRun:
    """Run the crew once with a fresh stand-in model and report what happened."""
    llm = ScriptedCrewLLM(model="scripted-crew-llm", fail_on=fail_on, calls=[])
    tool_log: list[str] = []
    crew, tasks = build_crew(llm, tool_log, companies)
    started = time.perf_counter()
    result: Any = crew.kickoff()
    seconds = time.perf_counter() - started
    outputs = {t.agent.role: (t.output.raw if t.output else "") for t in tasks}
    return CrewRun(output=str(result.raw), task_order=_task_order(llm.calls), llm_calls=llm.calls, tool_calls=tool_log, seconds=seconds, task_outputs=outputs)


def _task_order(calls: list[dict[str, str]]) -> list[str]:
    """Roles in the order each first spoke."""
    seen: list[str] = []
    for c in calls:
        if c["role"] not in seen:
            seen.append(c["role"])
    return seen
