"""Wiring tests for the CrewAI and AutoGen versions of the research task. Offline: both run on a scripted stand-in model.

Run from backend/ with the frameworks environment:  python -m pytest frameworks -q
"""
import pytest
from crewai import Process

from .autogen_pipeline import APPROVAL_WORD, run_autogen
from .crew_pipeline import ROLES, ScriptedCrewLLM, build_crew, run_crew
from .fixtures import COMPANIES, pricing_lines, search_company

EXPECTED_PRICES = ["Shopify: Basic plan from 29 dollars a month", "BigCommerce: Standard plan from 39 dollars a month"]


# ---------------------------------------------------------------- CrewAI

def test_crew_runs_the_three_tasks_in_order():
    run = run_crew()
    assert run.task_order == list(ROLES)
    # researcher: ask for company 1, ask for company 2, answer; then one call each for the analyst and the writer
    assert [c["role"] for c in run.llm_calls] == ["Market Researcher"] * 3 + ["Data Analyst", "Report Writer"]


def test_crew_is_sequential_and_context_chains_each_task_to_the_one_before():
    crew, tasks = build_crew(ScriptedCrewLLM(model="m", calls=[]), [])
    assert crew.process == Process.sequential
    research, analyse, write = tasks
    assert analyse.context == [research] and write.context == [analyse]


def test_only_the_researcher_holds_the_tool_and_it_is_called_once_per_company():
    crew, _ = build_crew(ScriptedCrewLLM(model="m", calls=[]), [])
    tools_by_role = {a.role: [t.name for t in a.tools] for a in crew.agents}
    assert tools_by_role == {"Market Researcher": ["search_company"], "Data Analyst": [], "Report Writer": []}
    run = run_crew()
    assert run.tool_calls == COMPANIES


def test_tool_output_flows_through_to_the_final_report():
    run = run_crew()
    assert pricing_lines(run.task_outputs["Market Researcher"]) == EXPECTED_PRICES
    assert "PRICING COMPARISON" in run.task_outputs["Data Analyst"]
    assert run.output.startswith("REPORT")
    for line in EXPECTED_PRICES:
        assert line in run.output


def test_a_company_with_no_results_is_reported_as_a_gap_not_dropped():
    run = run_crew(["Shopify", "Acme"])
    assert run.tool_calls == ["Shopify", "Acme"]
    assert "DATA GAPS: Acme" in run.output and "Shopify: Basic plan" in run.output


def test_a_model_failure_in_the_analyst_stops_the_crew_before_the_writer():
    llm = ScriptedCrewLLM(model="m", fail_on="Data Analyst", calls=[])
    crew, _ = build_crew(llm, [])
    with pytest.raises(RuntimeError, match="stand-in model failure for Data Analyst"):
        crew.kickoff()
    assert "Report Writer" not in {c["role"] for c in llm.calls}
    assert {"Market Researcher", "Data Analyst"} <= {c["role"] for c in llm.calls}


# ---------------------------------------------------------------- AutoGen

def test_autogen_turn_order_is_researcher_then_reviewer_until_approval():
    run = run_autogen()
    kinds = [(source, kind) for source, kind, _ in run.transcript]
    assert kinds == [
        ("user", "TextMessage"),
        ("researcher", "ToolCallRequestEvent"),
        ("researcher", "ToolCallExecutionEvent"),
        ("researcher", "TextMessage"),
        ("reviewer", "TextMessage"),
        ("researcher", "TextMessage"),
        ("reviewer", "TextMessage"),
    ]


def test_autogen_dispatches_the_tool_once_per_company_without_error():
    run = run_autogen()
    request = next(text for s, k, text in run.transcript if k == "ToolCallRequestEvent")
    execution = next(text for s, k, text in run.transcript if k == "ToolCallExecutionEvent")
    assert request.count("search_company_tool") == len(COMPANIES)
    assert "is_error=False" in execution and "is_error=True" not in execution
    for company in COMPANIES:
        assert search_company(company).splitlines()[0] in execution.replace("\\n", "\n")


def test_autogen_reviewer_sends_the_first_draft_back_and_the_second_carries_the_prices():
    run = run_autogen()
    reviewer = [text for s, k, text in run.transcript if s == "reviewer"]
    researcher = [text for s, k, text in run.transcript if s == "researcher" and k == "TextMessage"]
    assert reviewer[0].startswith("REVISE") and reviewer[1].startswith(APPROVAL_WORD)
    assert "PRICING COMPARISON" not in researcher[0] and "pricing:" not in researcher[0]
    for line in EXPECTED_PRICES:
        assert line in researcher[1]


def test_autogen_stops_on_the_approval_word_not_on_the_message_cap():
    run = run_autogen()
    assert APPROVAL_WORD in run.stop_reason and "Maximum" not in run.stop_reason
    assert run.transcript[-1][0] == "reviewer"
    assert run.model_calls == {"researcher": 3, "reviewer": 2}


def test_autogen_message_cap_stops_a_conversation_that_never_gets_approved():
    run = run_autogen(max_messages=3)
    assert "Maximum number of messages" in run.stop_reason
    assert not any(text.startswith(APPROVAL_WORD) for s, k, text in run.transcript if s == "reviewer")


def test_autogen_a_model_failure_in_the_reviewer_surfaces_as_an_error():
    with pytest.raises(RuntimeError, match="stand-in model failure for reviewer"):
        run_autogen(reviewer_fail_after=0)


def test_autogen_a_company_with_no_results_is_reported_as_a_gap():
    run = run_autogen(["Shopify", "Acme"])
    final_draft = [text for s, k, text in run.transcript if s == "researcher" and k == "TextMessage"][-1]
    assert "DATA GAPS: Acme" in final_draft


# ---------------------------------------------------------------- both

def test_both_frameworks_reach_the_same_pricing_answer_for_the_same_task():
    crew_prices = [ln for ln in run_crew().output.splitlines() if ln in EXPECTED_PRICES]
    autogen_final = [text for s, k, text in run_autogen().transcript if s == "researcher" and k == "TextMessage"][-1]
    autogen_prices = [ln for ln in autogen_final.splitlines() if ln in EXPECTED_PRICES]
    assert crew_prices == autogen_prices == EXPECTED_PRICES
