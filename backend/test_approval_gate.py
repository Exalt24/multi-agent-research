"""The human approval gate must really stop the run (no model, key or network needed).

Run from backend/:  python -m pytest test_approval_gate.py -q

The fact checker is the real agent, fed by a stand-in model; the other six agents are replaced so the test reads only the routing. A "Stop
Workflow" answer used to leave the edges unchanged, so the report and the charts were still written and the run still ended as completed.
"""
import asyncio

import pytest

from app.agents import graph as graph_module
from app.agents.content_synthesizer import ContentSynthesizerAgent
from app.agents.coordinator import CoordinatorAgent
from app.agents.data_analyst import DataAnalystAgent
from app.agents.data_viz import DataVisualizationAgent
from app.agents.fact_checker import FactCheckerAgent
from app.agents.financial_intel import FinancialIntelligenceAgent
from app.agents.web_research import WebResearchAgent


class StandInModel:
    model_name = "openai/gpt-oss-120b"

    def __init__(self, reply):
        self.reply = reply

    async def ainvoke(self, messages):
        return self.reply


def run(monkeypatch, report, decision):
    ran, asked = [], []

    def stub(name, update):
        async def _process(self, state):
            ran.append(name)
            return update

        return _process

    for agent, name, update in [
        (CoordinatorAgent, "coordinator", {}),
        (WebResearchAgent, "web", {}),
        (FinancialIntelligenceAgent, "financial", {}),
        (DataAnalystAgent, "analyst", {"comparative_analysis": {"analysis_text": "A costs less than B."}}),
        (ContentSynthesizerAgent, "report", {"final_report": "REPORT"}),
        (DataVisualizationAgent, "charts", {"visualizations": [{"type": "bar"}]}),
    ]:
        monkeypatch.setattr(agent, "_process", stub(name, update))

    async def approval(self, **kwargs):
        asked.append(kwargs["options"])
        if decision is TimeoutError:
            raise TimeoutError("nobody answered")
        return {"decision": decision}

    monkeypatch.setattr(FactCheckerAgent, "_request_approval", approval)
    monkeypatch.setattr(graph_module, "get_llm", lambda temperature=0.7: StandInModel(report))
    final = asyncio.run(graph_module.run_research("compare A and B", ["A", "B"]))
    return final, ran, asked


@pytest.mark.parametrize("decision", ["reject", "Stop Workflow"])  # the web app sends "reject"
def test_stop_ends_the_run_before_the_report_and_the_charts(monkeypatch, decision):
    final, ran, asked = run(monkeypatch, "One claim is unverified.", decision)
    assert len(asked) == 1
    assert "report" not in ran and "charts" not in ran
    assert final["workflow_status"] == "failed"
    assert not final["final_report"] and not final["visualizations"]
    assert "stopped by user" in final["errors"][-1]["error"]


@pytest.mark.parametrize("decision", ["Continue Anyway", TimeoutError])
def test_continue_or_no_answer_writes_the_report_and_the_charts(monkeypatch, decision):
    final, ran, asked = run(monkeypatch, "One claim is unverified.", decision)
    assert len(asked) == 1
    assert "report" in ran and "charts" in ran
    assert final["workflow_status"] == "completed"
    assert final["final_report"] == "REPORT"


def test_a_clean_report_asks_nobody(monkeypatch):
    final, ran, asked = run(monkeypatch, "Every claim is well supported.", "Stop Workflow")
    assert asked == []
    assert final["workflow_status"] == "completed" and "report" in ran
