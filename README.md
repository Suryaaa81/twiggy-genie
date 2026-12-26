# Twiggy Genie

Twiggy Genie is a conversational food-ordering assistant developed for the AccioJob India AI Open 2026, AI Engineer Build track.

The idea is simple: let people find food using natural language instead of scrolling through a long menu. Genie understands preferences like budget, diet, allergies and delivery time, finds suitable dishes from the given catalogue, and asks for confirmation before placing a simulated order.

**Participant:** Surya Kiran Kandukuri  
**Live demo:** https://twiggy-genie-cv89.onrender.com

## What it can do

- Search 120 restaurants and 3,000 dishes using natural-language requests.
- Filter results by city, diet, allergies, price, rating and estimated delivery time.
- Create accounts, save preferences and keep each user's cart and orders separate.
- Add dishes, change quantities, make substitutions and show the total before ordering.
- Require explicit confirmation before placing an order, with an additional confirmation for high-value orders.
- Track and cancel simulated orders, and repeat a previous order after validating current preferences.
- Support basic Hinglish queries, browser-based voice input and visible tool activity.

Try a query like **"Find spicy vegetarian food under ₹300 without peanuts"** or **"300 ke andar teekha veg khana bina moongfali."**

This is a sandbox using the supplied catalogue, not a real food-delivery service.

## Tech stack

| Component | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python, FastAPI |
| AI | Gemini via an OpenAI-compatible endpoint |
| Tool integration | Official MCP SDK (Streamable HTTP) |
| Database | SQLite |
| Deployment | Render |

The LLM suggests structured search parameters. The application validates those parameters and dispatches MCP tools. Dietary restrictions, allergy checks and order confirmation are enforced in the backend, not left to the model. A deterministic planner provides a fallback if the LLM is unavailable.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full design.

## Getting started

Python 3.12 is recommended.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Open http://localhost:8000. Guest mode works without signing up. To enable Gemini locally, copy `.env.example` to `.env`, set `LLM_API_KEY` and use environment variables or `uvicorn main:app --env-file .env` (install python-dotenv if needed). Never commit an API key.

### Demo account

- Email: `demo@twiggy.example`
- Password: `TwiggyDemo2026!`

This is a shared public test account. Use guest mode or sign up for an isolated session. Do not enter personal information in the shared account.

## MCP integration

The official MCP SDK exposes eight tools over Streamable HTTP:

| Tool | Purpose |
|---|---|
| `search_restaurants` | Find matching restaurants and dishes |
| `get_menu` | Fetch restaurant menu |
| `add_to_cart` | Add or update a dish |
| `view_cart` | View current cart |
| `preview_order` | Preview before confirming |
| `place_order` | Submit a confirmed order |
| `track_order` | Check simulated order status |
| `cancel_order` | Cancel an order |

Create an isolated evaluator token:

```bash
curl -X POST http://localhost:8000/api/eval/token -H "Content-Type: application/json" -d '{"diet":"veg","allergens":["peanut"],"city":"Hyderabad","budget":500}'
```

Connect MCP Inspector using Streamable HTTP at `http://localhost:8000/mcp` and provide the returned token in the `Authorization: Bearer <token>` header. The deployed endpoint is https://twiggy-genie-cv89.onrender.com/mcp.

The web agent uses the same registered MCP handlers as external clients. Order preview tokens expire after 10 minutes, are single-use and are bound to the authenticated user and exact cart. Cart edits preserve temporary diet, allergen, budget, spice and ETA constraints.

## Evaluation and testing

```bash
python -m unittest discover -s tests
python evals.py
python evals.py --base-url https://twiggy-genie-cv89.onrender.com
```

### Final results

| Metric | Local fallback | Live deployment |
|---|---:|---:|
| Supplied intent scenarios | 40 | 40 |
| Direct fulfillments | 38 | 38 |
| Justified refusals | 2 | 2 |
| Appropriate outcomes | 40/40 | 40/40 |
| Constraint violations | 0 | 0 |
| Mean API/chat latency | 5.34 ms | 5,490.22 ms |
| Mean tool calls | 1.98 | 2.00 |
| Reported LLM tokens | 0 | 7,886 |

All 21 automated contract tests passed. The two refusals were requests for desserts that could not be satisfied safely under the specified conditions in the supplied catalogue. Direct fulfillment was 95%; appropriate outcomes including those verified refusals were 100%. These are project self-test results, not official competition marks.

- [Local evaluation results](eval_results.json)
- [Final production evaluation results](final_live_eval_results.json)
- [Evaluation and guardrail audit](AUDIT.md)
- [Walkthrough guide](WALKTHROUGH.md)

The initial production run is preserved in `live_eval_results.json` for comparison. Model costs are configurable estimates, not verified billing amounts.

## Project structure

```text
main.py              API routes, authentication and MCP registration
agent.py             Conversation, model planner and fallback
commerce.py          Catalogue, cart, safety rules and order lifecycle
static/index.html    Web interface
data/                Supplied restaurants, dishes and sample intents
tests/               Automated contract tests
evals.py             Evaluation runner
render.yaml          Deployment configuration
```

## Deployment and limitations

The project is deployed as a single Python web service using Render. Environment configuration is in `render.yaml` and `.env.example`. The free hosting plan can cold-start and reset local SQLite data, so persistent database storage would be needed for a long-running production service.

Delivery time is an estimate, using optional coordinates or city-centre coordinates rather than live traffic. Order status updates use authenticated SSE. The application streams completed messages in chunks, not provider token-level streaming. Voice input depends on browser support. Shared group orders, weather integration and real payments are outside the current scope.

## Development notes

This is my AccioJob competition project. I selected the deployment approach, configured the Gemini API access and directed the evaluation and improvement process. I used ChatGPT extensively as a development assistant for understanding the requirements, designing the architecture, implementing the application, writing tests, debugging and preparing documentation. The repository includes the actual test reports and design decisions so the implementation can be reviewed and reproduced.

The restaurant catalogue and sample intents were supplied by AccioJob for the challenge. Their original identifiers and data are preserved.
