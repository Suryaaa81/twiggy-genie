# Evaluator-style verification

This is a self-audit using the supplied brief and dataset, **not** an official AccioJob mark or hidden test result.

| Rubric | Evidence checked | Remaining qualification |
|---|---|---|
| Auth and model (10) | Signup, login, hashed password/token, logout revocation, per-user cart/order/preview, malformed request rejection, guest token contract, seeded public demo login | Free Render disk is ephemeral; production should use a durable database |
| Commerce API (15) | 120 restaurants, 3,000 dishes; exact dataset identifiers; diet/city/allergen/price/rating/ETA filtering; known menu; closed restaurant rejection; quantity and lifecycle/cancel | ETA uses provided coordinates or city-centre fallback, not live traffic |
| MCP (20) | Official FastMCP SDK; Streamable HTTP /mcp with bearer auth; all eight tools; SDK external client initialize/list/search/cart/preview/place; web uses same registered tool handlers | External client is responsible for obtaining human consent before presenting a valid confirmation token |
| Agent (20) | Model structured search, typed tool dispatch, clarification, cart preview, explicit yes/no, number/word quantity edits, lower-spice swaps, past order memory | Model failures fall back to a deterministic parser; uncommon multilingual or ambiguous requests can require clarification |
| Guardrails (15) | Tested all seven dataset allergens, Jain/eggetarian/vegetarian rules, cross-user order/preview denial, budget/ETA retention across edits, closed restaurants, untrusted text excluded, high-value separate confirmation, expired/replayed/cross-user token and concurrent replay | Real restaurant cross-contamination cannot be guaranteed by a synthetic catalogue; no actual ordering |
| Evals (10) | All 40 supplied intents, 21 automated contract tests, strict fulfillment and independent safe refusal metrics, token/cost/latency estimates | Official hidden tasks not available; no invented marks or billing data |
| Engineering (10) | Public repo, README and architecture, .env.example, secret not committed, deploy config, tests, typed HTTP bodies, transaction-protected confirmation, observable tool trace, deployed web service | Free hosting can cold start and reset sessions at restarts; voice/client feature depends on browser |
| Additional features | Visible tool trace, SSE simulated order status, past order memory, Hinglish keywords plus LLM, local-time meal suggestions, browser speech recognition/synthesis | Microphone and spoken-output support depend on browser permissions; no live payment/group links/weather integration |

## Local evidence
- 21/21 contract tests passed including adversarial and concurrency cases.
- 38/40 strict sample fulfilments; two independent catalogue checks show no safe dessert under the specified cap in Mumbai and Hyderabad. Both correctly refused rather than recommending an unsafe or unrelated item. Thus 40/40 appropriate outcomes in fallback mode, 0 constraint violations. See eval_results.json; separate initial production results are recorded in live_eval_results.json.
- External MCP Python client initialized all eight tools and read the same web-created cart, previewed and placed a simulated order.
- Hinglish "300 ke andar teekha veg khana bina moongfali" yielded a vegetarian, peanut-free ₹286 cart with explicit confirmation.
- User can run `python -m unittest discover -s tests`, `python evals.py` or `python evals.py --base-url https://twiggy-genie-cv89.onrender.com`. Cost is a configurable tariff estimate, never a claim of actual provider charges.
