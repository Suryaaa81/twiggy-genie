# Twiggy Genie

An AI-assisted food-ordering sandbox for India AI Open 2026 (AI Engineer, Build). Genie searches the supplied catalogue, respects user profiles, shows a cart preview and places simulated orders only after confirmation.

## Run locally
Python 3.12 recommended.
```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload
```
Open http://localhost:8000. A guest token is created automatically; sign up or log in from the profile dialog. No real payment or food delivery is triggered.

### Optional LLM
Copy `.env.example` to `.env`, export the variables (or use `uvicorn main:app --env-file .env`, installing python-dotenv if needed). An OpenAI-compatible Gemini endpoint is supported. Configure the key as an environment secret, never commit it. Without a key or if the provider fails, Genie explicitly uses a deterministic search planner. The safety rules run independently of the LLM. The LLM proposes structured search parameters; application code validates them and dispatches the registered tools. Unsupported model guesses cannot silently add arbitrary filters.

### Test user / MCP
For a clean, isolated evaluation session, use guest mode or the token API below. A deliberately public sandbox account is seeded on startup: `demo@twiggy.example` / `TwiggyDemo2026!` (shared demo only, never use personal information in it). Users can also sign up with their own credentials.

Create a fresh test user:
```bash
curl -X POST http://localhost:8000/api/eval/token -H "Content-Type: application/json" -d '{"diet":"veg","allergens":["peanut"],"city":"Hyderabad","budget":500}'
```
Use the returned `token` as `Authorization: Bearer <token>` with the Streamable HTTP MCP endpoint `http://localhost:8000/mcp`. In MCP Inspector choose Streamable HTTP and add the Authorization header. The SDK exposes exactly eight tools:
- search_restaurants
- get_menu
- add_to_cart
- view_cart
- preview_order
- place_order
- track_order
- cancel_order

An order preview token is bound to the user and exact cart, expires after 10 minutes, and is single-use. High-value orders require a second confirmation. The Genie web agent dispatches the identical registered MCP tool handlers via the official SDK. External MCP clients access those tools over Streamable HTTP. Temporary per-order diet, allergen, budget, spice and ETA constraints persist across quantity changes. 

## Evaluation
```bash
python -m unittest discover -s tests
python evals.py
# Against deployment: python evals.py --base-url https://YOUR-RENDER-SERVICE.onrender.com
```
Local fallback-mode run, 40 supplied intents: **38 successes (95%)**, **0 constraint violations**, mean **1.98 tool calls**, mean **5.34 ms** API latency, **0 LLM tokens / $0 model cost** (no external model called). Two dessert cases returned a safe refusal because no suitable dessert was available locally. Strict fulfilment is 38/40; the independent catalogue feasibility check verifies two justified refusals, so appropriate outcomes are 40/40 in fallback mode. These are distinct metrics, not official scores. All 21 contract tests passed, including every dataset allergen, malformed inputs, authentication, exact ETA filters, confirmation expiry/replay/concurrency, multi-turn constraints and lifecycle. See AUDIT.md. A real MCP Python SDK client initialized and listed all 8 tools and successfully searched the catalogue over HTTP. Raw per-case results in `eval_results.json`. Production LLM tool planning was verified with non-zero Gemini token usage. Initial live run: 35/40 passes, 0 constraint violations, 1.82 mean tool calls, 5302.32 ms mean chat latency, 7,342 reported model tokens. Actual billed cost was not available. The evaluation script now reports an explicit tariff estimate using --input-rate and --output-rate (zero for a free-tier assumption). The planner was then tightened to reject unsupported inferred constraints. See `live_eval_results.json` for the initial production run; network latency and provider rate limits differ from local fallback mode.

## Feature status
- M1: sign-up, login, per-user token, editable profile and cart isolation.
- M2: dataset, search, menus, city/diet/allergen/price/rating/ETA filters, carts and simulated status progression.
- M3: official SDK streamable HTTP, bearer authentication, typed tool schemas, confirmation token.
- M4: conversational search, cart preview, explicit yes, quantity changes, basic substitution, clarification. Optional LLM structured search, deterministic fallback.
- M5: server-side diet and allergen enforcement, closed restaurant restrictions, high-value second confirmation, prompt injection defence (raw descriptions are never exposed to the LLM), one-use preview.
- M6: reproducible evaluation on all 40 examples.
- G1: streamed application messages and visible tool trace (tokens are chunked from completed reply, not provider token streaming).
- G2: prior-order memory (say "my usual", revalidates the saved order and previews it before confirmation).
- G3: authenticated order-status SSE stream updates the order panel and chat.
- Bonus: basic Hinglish keyword mapping; full Hinglish comprehension depends on LLM. Browser-based voice input and optional spoken responses on compatible browsers; time-of-day meal suggestions. Microphone permission is user initiated.
- No shared group orders, weather integration or actual payments.

## Deployment
Public demonstration: https://twiggy-genie-cv89.onrender.com.

Render: create a Python web service from this GitHub repository, using the build/start commands in `render.yaml`; set LLM_API_KEY in the service environment. Free service may cold-start or lose local SQLite writes on restarts; use persistent storage or a managed database for durable accounts/cart history. The catalogue is always seeded from the included files. Live link must be tested in incognito and remain available through Jan 31.

## AI usage log
ChatGPT assisted in interpreting the requirements, designing the architecture, writing the initial modules, tests, UI and documentation, and fixing errors found in local testing. The participant selected the deployment approach, configured the model secret, and requested an evaluator-style audit and must personally review, run, modify or verify the project, understand these choices and accurately disclose the assistance in the walkthrough. No fabricated manual contributions, hidden-test scores, or LLM usage numbers are recorded.

## Dataset
AccioJob supplied the catalogue and sample intents for this competition. Original IDs and input data are preserved.
