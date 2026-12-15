"""Run the research task once through each framework with the stand-in model and print what each one did.

Run from backend/:  python -m frameworks.measure
Wall time is the median of 20 runs of the framework call only (the stand-in answers instantly, so this is framework overhead, not model time).
"""
import statistics

from .autogen_pipeline import run_autogen
from .crew_pipeline import run_crew
from .fixtures import QUERY

REPEATS = 20


def main() -> None:
    crew = run_crew()
    crew_times = [run_crew().seconds for _ in range(REPEATS)]
    ag = run_autogen()
    ag_times = [run_autogen().seconds for _ in range(REPEATS)]
    ag_events = {}
    for _, kind, _ in ag.transcript:
        ag_events[kind] = ag_events.get(kind, 0) + 1

    print(f"task: {QUERY}")
    print("stand-in model, offline, no key")
    print()
    print("CrewAI (sequential process, 3 agents, 3 tasks, 1 tool)")
    print(f"  tasks run in order: {' -> '.join(crew.task_order)}")
    print(f"  model calls: {len(crew.llm_calls)} (researcher {sum(c['role'] == 'Market Researcher' for c in crew.llm_calls)}, analyst {sum(c['role'] == 'Data Analyst' for c in crew.llm_calls)}, writer {sum(c['role'] == 'Report Writer' for c in crew.llm_calls)})")
    print(f"  tool calls: {len(crew.tool_calls)} ({', '.join(crew.tool_calls)})")
    print(f"  final report: {len(crew.output.splitlines())} lines, {len(crew.output)} characters")
    print(f"  median wall time over {REPEATS} runs: {statistics.median(crew_times) * 1000:.0f} ms")
    print()
    print("AutoGen (round robin, researcher + reviewer, stop on APPROVED or 10 messages)")
    print(f"  messages in the transcript: {ag.message_count} ({', '.join(f'{n} {k}' for k, n in ag_events.items())})")
    print(f"  model calls: {sum(ag.model_calls.values())} (researcher {ag.model_calls['researcher']}, reviewer {ag.model_calls['reviewer']})")
    tool_requests = [t for _, k, t in ag.transcript if k == "ToolCallRequestEvent"]
    print(f"  tool calls: {sum(t.count('search_company_tool') for t in tool_requests)} in {len(tool_requests)} request")
    print(f"  review rounds before approval: {sum(1 for s, _, t in ag.transcript if s == 'reviewer' and t.startswith('REVISE'))}")
    print(f"  stop reason: {ag.stop_reason}")
    print(f"  median wall time over {REPEATS} runs: {statistics.median(ag_times) * 1000:.0f} ms")


if __name__ == "__main__":
    main()
