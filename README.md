# Multi-Agent Market Research Platform

[![CI](https://github.com/Exalt24/multi-agent-research/actions/workflows/ci.yml/badge.svg)](https://github.com/Exalt24/multi-agent-research/actions/workflows/ci.yml) (CI installs the backend and runs one self-contained check, runs the framework tests in a second job, and a second workflow lints and builds the frontend)

![A research run: seven agents work through their stages, the fact checker pauses for a human decision, and the report with charts appears](docs/demo.gif)

*A full run in the app. Agents work in stages, the fact checker pauses for a human decision, then the report and charts appear. It was recorded locally with a stand-in model and canned search results, so the chart values are illustrative.*

Seven LangGraph agents that research companies, fact-check the findings and write a comparison report with charts.

**Demo:** a live copy is at https://multi-agent-research-frontend.vercel.app (no login). The API behind it sleeps on a free host, so the first load can take about half a minute, and a run takes two to four minutes. A full run on it (Shopify against BigCommerce, basic depth) finished in under four minutes with a written report and four charts. It was built for free tiers (Groq, Tavily), so a run can hit Groq's free-tier limits and slow down or fail. Everything also runs locally from the steps below.

---

## What it does

You give it a query and a list of companies. A coordinator agent plans the research. Two agents gather web and financial data in parallel. An analyst builds SWOT and feature comparisons. A fact checker reviews the claims. Two more agents write the report and generate chart specs in parallel. Progress streams to the browser over a WebSocket while it runs. The result can be downloaded as PDF, Markdown or JSON.

- **Agents:** 7, with two parallel stages (research, then output)
- **Human in the loop:** one gate, in the fact checker (see below)
- **Stack:** LangGraph, FastAPI, Next.js 16, Groq (Ollama for local development), Redis, Chart.js, tiktoken
- **Cost:** runs on free tiers (Groq, Tavily, Render, Vercel), with Redis optional

## What broke

In early September 2026 Groq retired the `llama-3.3-70b-versatile` model name. This demo and the Enterprise RAG service it calls both started failing within a day of each other. Every agent I watched died on a raw `model_not_found` error. The fix was to make the model a setting (`DEFAULT_LLM_MODEL`, default `openai/gpt-oss-120b`). The next retirement is now an environment variable change instead of a code change.

That same week I found the content synthesizer could never succeed on the free tier. Its two calls asked for roughly eleven thousand tokens against a per-minute ceiling of eight thousand. The token budgets are now named constants in `content_synthesizer.py`. A rate-limited agent now moves to the next model in `FALLBACK_LLM_MODELS`, because Groq's quotas are per model. Once that list is used up, it waits as long as Groq asks.

---

## Video pre-production agents

One sentence says what kind of video is wanted. Four LangGraph steps turn it into something a person or a generator can work from: research (numbered web sources), script (scenes that cite those numbers), check, and organize (shot list, asset list, manifest and a silent title-card animatic cut with FFmpeg).

The check is plain code, not a second model. It rejects a scene that cites a source that does not exist, has more words than a narrator can say in its length, or leaves the total far from the asked length. A rejected draft goes back to the writer with the reasons, at most three times, and after that nothing is written. In the saved run the first draft was rejected because two 6 second scenes had 17 and 18 words.

```bash
cd backend
python -m app.video_pipeline "a 30 second explainer on ..." --seconds 30 --out ../docs/my-video
python -m pytest test_video_pipeline.py -q      # stand-in model, no key, no network
```

Saved output: [shot list](docs/video-pipeline-sample/shot_list.md), [manifest](docs/video-pipeline-sample/manifest.json), [animatic](docs/video-pipeline-sample/animatic.mp4).

Limit: the check confirms that a cited source exists, not that the source supports the sentence, so the facts still need a person's read. It plans a video and does not generate the footage.

---

## The 7 agents

| Agent | Role | Tools | Execution |
|-------|------|-------|-----------|
| **Coordinator** | Plans the run: objectives, search priorities, financial priorities, comparison angles, depth per agent | LLM with JSON output | Sequential |
| **Web Research** | Gathers competitive intelligence using the coordinator's search priorities | Tavily, DuckDuckGo, search cache, page scraping, Enterprise RAG API | Parallel with Financial |
| **Financial Intelligence** | Researches funding, revenue and growth | Tavily, DuckDuckGo, search cache, page scraping | Parallel with Web |
| **Data Analyst** | SWOT and feature matrix, using the coordinator's comparison angles | LLM over web and financial data | Sequential |
| **Fact Checker** | Reviews the analysis and can pause the run for a human decision | LLM, approval gate | Sequential |
| **Content Synthesizer** | Writes the summary and the full report around the coordinator's objectives | LLM, two calls | Parallel with Data Viz |
| **Data Visualization** | Produces Chart.js specs (bar, line, pie, doughnut) for the frontend | LLM | Parallel with Synthesizer |

The coordinator's output is used, not decorative. Its priorities become the search queries. Its comparison angles go into the analyst's prompt. Its objectives frame the report. Its depth settings (light, standard, comprehensive) change how many queries, results, RAG chunks and scraped pages each agent uses.

## The human-in-the-loop gate

There is exactly one. After the fact checker writes its report, the backend looks for the words "unverified", "could not verify", "insufficient evidence" or "contradictory". If any appear, the run pauses. The browser shows an approval modal with a preview of the report and two choices, continue or stop. Stop ends the run there, with no report and no charts. If nobody answers within 300 seconds, the run continues. If the approval mechanism itself errors, the run also continues.

## Architecture

```
User query + companies
        |
        v
FastAPI (main.py): LangGraph, WebSocket updates, rate limiting
        |
        v
Coordinator
        |
        +-------------------+
        v                   v
  Web Research        Financial Intel      (parallel stage 1)
        |                   |
        +---------+---------+
                  v
            Data Analyst
                  |
                  v
            Fact Checker  <---- approval gate (continue or stop)
                  |
        +---------+---------+
        v                   v
 Content Synthesizer    Data Viz           (parallel stage 2)
        |                   |
        +---------+---------+
                  v
   Report, charts, PDF / Markdown / JSON export
```

I have not timed the stages, so the diagram carries no durations. Run time depends on the model, the depth setting and Groq's rate limits.

### State

All agents share one `MarketResearchState` (a TypedDict). Fields that parallel agents write to (`research_findings`, `current_agent`, `cost_tracking`, `errors`, `fact_check_results`, `visualizations`) are declared `Annotated[List[...], operator.add]`. LangGraph then concatenates what each branch returns instead of letting one overwrite the other. Fields that only one agent writes (`competitor_profiles`, `financial_data`, `final_report`) are plain.

---

## Quick start

Prerequisites: Python 3.11+, Node.js 20.9+ (CI runs 22), and either a Groq API key or a local Ollama.

### Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: .\venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# Add GROQ_API_KEY. Add TAVILY_API_KEY for better search (DuckDuckGo is the fallback).

python -m app.main
```

The server runs at `http://localhost:8000`. In development it uses Ollama, so start Ollama. The Groq fallback does not run if Ollama is down. With `ENVIRONMENT=production` it uses Groq only. It requires both `GROQ_API_KEY` and `TAVILY_API_KEY`.

### Frontend

```bash
cd frontend
npm install
cp .env.example .env.local      # defaults work for local development
npm run dev
```

The frontend runs at `http://localhost:3000`.

### Example request

```bash
curl -X POST http://localhost:8000/api/research \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Compare Notion vs Coda vs ClickUp",
    "companies": ["Notion", "Coda", "ClickUp"],
    "analysis_depth": "standard"
  }'
```

---

## API

| Method | Endpoint | Description | Rate limit |
|--------|----------|-------------|------------|
| GET | `/health` | Health check | None |
| GET | `/api/cache/stats` | Search cache hits, misses and backend in use | None |
| GET | `/api/llm/health` | Which LLM provider and model is active | None |
| POST | `/api/research` | Start a research run | 5 per minute per IP |
| POST | `/api/approval/respond` | Answer the approval gate | None |
| GET | `/api/approval/pending/{session_id}` | List pending approvals | None |
| GET | `/docs`, `/redoc` | Swagger and ReDoc | None |

`WS /ws/research/{session_id}` streams `workflow_started`, `agent_status`, `approval_request`, `approval_received`, `workflow_complete` and `workflow_failed`.

---

## Configuration

Backend `.env`:

```bash
GROQ_API_KEY=your_groq_key          # required in production
TAVILY_API_KEY=your_tavily_key      # required in production, optional in development
REDIS_URL=your_redis_url            # optional, an in-memory cache is used without it
ENVIRONMENT=development             # or production

# Optional: override the Groq model. Set this when Groq retires one.
# DEFAULT_LLM_MODEL=openai/gpt-oss-120b
# Optional: models to move to when the default is rate limited (comma separated).
# FALLBACK_LLM_MODELS=openai/gpt-oss-20b,qwen/qwen3.8-27b
```

Other settings (`RAG_API_URL`, `OLLAMA_BASE_URL`, `LOG_LEVEL`, `CACHE_TTL`, `MAX_PARALLEL_AGENTS`, `AGENT_TIMEOUT`) have defaults in `backend/app/core/config.py`.

Frontend `.env.local`:

```bash
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_WS_URL=ws://localhost:8000
```

## Behaviour worth knowing

- **Search cache.** Search results are cached for one hour (`CACHE_TTL`), in Redis when `REDIS_URL` is set and in memory otherwise.
- **Rate limit.** `/api/research` allows 5 requests per minute per IP, which protects the Tavily and Groq quotas.
- **Retries.** Each agent makes up to 5 attempts. When the default model is rate limited, the agent moves to the next model in `FALLBACK_LLM_MODELS`. Once that list is used up, or for any other error, it waits before retrying. The wait is as long as Groq says when it says (capped at 30 seconds). Otherwise it is 1, 2, 4 and 8 seconds.
- **Token counting.** tiktoken counts tokens for the cost tracking and for truncating prompts to fit the model's per-minute budget.
- **RAG.** The web research agent asks the [Enterprise RAG Knowledge Base](https://github.com/Exalt24/enterprise-rag-knowledge-base) for existing knowledge and carries on without it when that service is unavailable or slow.
- **Fail-fast config.** The backend refuses to start in production without its API keys.

---

## Deployment

### Backend on Render

The backend ships as a Docker image, so deploy it as a Docker web service. There is no `render.yaml`.

1. Create a new Web Service on https://dashboard.render.com and connect this repository.
2. Set the runtime to Docker, with Dockerfile path `./backend/Dockerfile` and build context `./backend`.
3. Add `GROQ_API_KEY` and `TAVILY_API_KEY`, optionally `REDIS_URL`, and set `ENVIRONMENT=production`.
4. Deploy. The container exposes port 8000 and a `/health` check.

### Frontend on Vercel

```bash
cd frontend
vercel --prod --yes
```

Set `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_WS_URL` (`wss://`) to the backend URL before building.

---

## Project structure

```
multi-agent-research/
├── backend/
│   ├── app/
│   │   ├── agents/          # one file per agent, plus base.py, state.py, graph.py
│   │   │   └── tools/       # search.py (Tavily, DuckDuckGo, scraper), rag_client.py
│   │   ├── api/             # schemas.py, websocket.py
│   │   ├── core/            # config.py, llm.py, tokens.py
│   │   ├── services/        # cache.py, hitl_manager.py
│   │   └── main.py          # FastAPI app and rate limiting
│   ├── test_api.py          # smoke test, needs a running backend
│   ├── test_output_limit.py # 3 offline asserts, run by CI
│   ├── frameworks/          # CrewAI and AutoGen versions of the task, tests, mutants
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   └── src/
│       ├── app/             # home form, live research page
│       ├── components/      # AgentCard, ChartRenderer, ApprovalModal
│       ├── hooks/           # useWebSocket.ts
│       └── utils/           # pdfExport.ts (jsPDF, html2canvas)
├── README.md
└── SYSTEM-KNOWLEDGE.md      # design notes
```

---

## Testing

Two scripts, plus the `frameworks` tests described above (CI runs those in their own job). `backend/test_output_limit.py` is 3 offline asserts. `backend/test_api.py` is a smoke test. With the backend running, it posts a research request to `http://localhost:8000` and prints the session id and status. It does not open the WebSocket, so it does not wait for or print the report. `backend/test_approval_gate.py` runs the real graph and fact checker with a stand-in model and checks that stopping at the gate writes no report, while continuing or not answering does. The other six agents have no unit tests.

```bash
cd backend
python test_api.py
```

## The same task in CrewAI and AutoGen

`backend/frameworks/` runs a three-step slice of the research task (find the facts, compare the prices, write the report) through two other agent frameworks, to see how each one wires the same job. Both run on a scripted stand-in model, so they need no key and no network, and the search results are canned (the same illustrative prices as the demo). The seven LangGraph agents above are unchanged.

- **CrewAI:** a researcher with one search tool, an analyst and a writer in a sequential crew, each task taking the one before it as context.
- **AutoGen:** a researcher with the same tool and a reviewer take turns in a round robin. The run stops when the reviewer says `APPROVED`, or after 10 messages.

A run of each, saved in `docs/test-runs/`: CrewAI made 5 model calls and 2 tool calls and ran its tasks in order. AutoGen exchanged 7 messages in one review round and stopped on the approval word.

```bash
cd backend
python -m venv .venv-frameworks && source .venv-frameworks/bin/activate   # Windows: .\.venv-frameworks\Scripts\activate
pip install -r requirements-frameworks.txt
python -m pytest frameworks -q -W ignore::DeprecationWarning   # 14 tests: task order, tool call, termination, failure paths
python -m frameworks.mutants                                    # 16 wiring changes, one at a time; all 16 caught
```

A stand-in model exercises the wiring end to end, and the wording of a report comes from whichever model is plugged in. These packages stay out of `requirements.txt`, so the API image is unchanged.

## Troubleshooting

- **Backend will not start:** check that Ollama is running (`curl http://localhost:11434/api/tags`) or set `ENVIRONMENT=production` with `GROQ_API_KEY` and `TAVILY_API_KEY` in `.env`. Python 3.11 or newer is required.
- **A run fails with a model error:** the configured Groq model may have been retired. Set `DEFAULT_LLM_MODEL` to one Groq currently serves.
- **Frontend cannot connect:** check `NEXT_PUBLIC_API_URL` and the CORS origins in `backend/app/core/config.py`.
- **WebSocket will not connect:** use `ws://` against http and `wss://` against https, and check the session id.

## Next steps

- Unit and integration tests for the agents, beyond the smoke test, the gate test and the 3 output limit asserts.
- Authentication and per-user accounts.
- Storing past research and making it searchable (search results are cached today).

## License

MIT, see [LICENSE](LICENSE).
