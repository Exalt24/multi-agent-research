"""The same research task as an AutoGen two-agent conversation: a researcher (with one search tool) and a reviewer, stopped by a termination rule.

The model is a stand-in (ScriptedChatClient, a rule-based subclass of AutoGen's own replay client), so the team, the tool dispatch and the
termination condition are the real AutoGen code paths and the run needs no key and no network.
"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass

from autogen_agentchat.agents import AssistantAgent
from autogen_agentchat.base import TaskResult
from autogen_agentchat.conditions import MaxMessageTermination, TextMentionTermination
from autogen_agentchat.teams import RoundRobinGroupChat
from autogen_core.models import CreateResult, FunctionExecutionResultMessage, ModelInfo, RequestUsage
from autogen_core import FunctionCall
from autogen_ext.models.replay import ReplayChatCompletionClient

from .fixtures import COMPANIES, QUERY, NoResults, findings_block, gap_companies, pricing_lines, search_company

APPROVAL_WORD = "APPROVED"
MAX_MESSAGES = 10
_INFO = ModelInfo(vision=False, function_calling=True, json_output=False, family="unknown", structured_output=False)


def search_company_tool(company: str) -> str:
    """Look up the canned findings for one company by name."""
    try:
        return search_company(company)
    except NoResults as exc:
        return str(exc)


class ScriptedChatClient(ReplayChatCompletionClient):
    """Deterministic chat model for AutoGen. `role` is 'researcher' or 'reviewer'; `calls` records each request's role and kind."""

    def __init__(self, role: str, companies: list[str], fail_after: int | None = None):
        super().__init__([], model_info=_INFO)
        self.role = role
        self.companies = companies
        self.fail_after = fail_after
        self.calls: list[str] = []

    async def create(self, messages, **kwargs) -> CreateResult:
        if self.fail_after is not None and len(self.calls) >= self.fail_after:
            raise RuntimeError(f"stand-in model failure for {self.role}")
        result = self._reply(messages)
        self.calls.append("tool_request" if isinstance(result.content, list) else "text")
        return result

    def _reply(self, messages) -> CreateResult:
        usage = RequestUsage(prompt_tokens=0, completion_tokens=0)
        if self.role == "researcher":
            tool_results = [r for m in messages if isinstance(m, FunctionExecutionResultMessage) for r in m.content]
            asked_for_pricing = any("REVISE" in _text(m) for m in messages)
            if not tool_results and not asked_for_pricing:
                calls = [FunctionCall(id=f"call_{i}", name="search_company_tool", arguments=json.dumps({"company": c})) for i, c in enumerate(self.companies)]
                return CreateResult(finish_reason="function_calls", content=calls, usage=usage, cached=False)
            findings = findings_block(self.companies)
            if asked_for_pricing:
                text = "DRAFT 2\n" + "\n".join(["PRICING COMPARISON"] + pricing_lines(findings))
                gaps = gap_companies(findings)
                if gaps:
                    text += "\nDATA GAPS: " + ", ".join(gaps)
            else:
                text = "DRAFT 1\n" + "\n".join(line for line in findings.splitlines() if " | pricing:" not in line)
            return CreateResult(finish_reason="stop", content=text, usage=usage, cached=False)
        last = _text(messages[-1]) if messages else ""
        if "PRICING COMPARISON" in last:
            return CreateResult(finish_reason="stop", content=f"{APPROVAL_WORD}: the pricing comparison is there.", usage=usage, cached=False)
        return CreateResult(finish_reason="stop", content="REVISE: add the pricing comparison.", usage=usage, cached=False)


def _text(message) -> str:
    content = getattr(message, "content", "")
    return content if isinstance(content, str) else ""


@dataclass
class AutogenRun:
    transcript: list[tuple[str, str, str]]  # (source, message type, content)
    stop_reason: str
    model_calls: dict[str, int]
    seconds: float

    @property
    def message_count(self) -> int:
        return len(self.transcript)


def build_team(companies: list[str] | None = None, max_messages: int = MAX_MESSAGES, reviewer_fail_after: int | None = None):
    """Researcher and reviewer take turns; the run stops when the reviewer says APPROVED or after max_messages messages."""
    companies = companies or COMPANIES
    researcher_client = ScriptedChatClient("researcher", companies)
    reviewer_client = ScriptedChatClient("reviewer", companies, fail_after=reviewer_fail_after)
    researcher = AssistantAgent("researcher", researcher_client, tools=[search_company_tool], reflect_on_tool_use=True, system_message="Collect the facts for each company with the search tool and write a draft.")
    reviewer = AssistantAgent("reviewer", reviewer_client, system_message=f"Check the draft has a pricing comparison. Reply {APPROVAL_WORD} when it does, otherwise REVISE with what is missing.")
    stop = TextMentionTermination(APPROVAL_WORD) | MaxMessageTermination(max_messages)
    team = RoundRobinGroupChat([researcher, reviewer], termination_condition=stop)
    return team, researcher_client, reviewer_client


async def run_autogen_async(companies: list[str] | None = None, max_messages: int = MAX_MESSAGES, reviewer_fail_after: int | None = None) -> AutogenRun:
    team, researcher_client, reviewer_client = build_team(companies, max_messages, reviewer_fail_after)
    companies = companies or COMPANIES
    started = time.perf_counter()
    result: TaskResult = await team.run(task=f"{QUERY}.\nCompanies: {', '.join(companies)}")
    seconds = time.perf_counter() - started
    transcript = [(getattr(m, "source", "?"), type(m).__name__, str(getattr(m, "content", ""))) for m in result.messages]
    return AutogenRun(
        transcript=transcript,
        stop_reason=result.stop_reason or "",
        model_calls={"researcher": len(researcher_client.calls), "reviewer": len(reviewer_client.calls)},
        seconds=seconds,
    )


def run_autogen(companies: list[str] | None = None, max_messages: int = MAX_MESSAGES, reviewer_fail_after: int | None = None) -> AutogenRun:
    return asyncio.run(run_autogen_async(companies, max_messages, reviewer_fail_after))
