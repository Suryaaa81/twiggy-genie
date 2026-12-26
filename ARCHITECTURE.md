# Architecture

```mermaid
flowchart TD
 UI[Browser Genie] --> A[FastAPI]
 EXT[External MCP client] --> M[Streamable HTTP MCP /mcp]
 A --> AUTH[Bearer authentication]
 M --> AUTH
 A --> P[Agent planner: optional LLM + fallback]
 P --> S[Shared commerce operations]
 M --> S
 AUTH --> S
 S --> D[(SQLite users, tokens, carts, previews, orders)]
 S --> C[Read-only JSON catalogue]
 S --> G[Safety checks and confirmation validation]
```

## Data model
- users: unique user id, email, salted PBKDF2 password hash, JSON profile
- tokens: hashed bearer token, user id, expiry
- carts: composite user id + dish id, quantity
- cart_policy: one user id + temporary ordering constraints; checked by both cart mutation and order confirmation
- previews: opaque id, user id, serialized cart snapshot, expiry, used flag, high-value confirmation flag
- orders: order id, user id, immutable snapshot, created time, cancelled flag
- restaurants / dishes: original IDs from catalogue.

## Decisions
1. Single service, no separate frontend build. Easier to deploy and debug in the time constraint.
2. SQLite transactions serialize cart writes and the preview/place operation; prevents duplicate confirmation replay. SQLite storage is ephemeral on a free Render service; production needs persistent volumes or managed Postgres.
3. LLM does not own business rules. It can suggest structured filters, but server code verifies allergies, diet, city, open status and confirmation. Raw restaurant descriptions are excluded from responses to keep injected instructions out of LLM context.
4. Cost estimates are only reported when measured. A deterministic fallback lets users test the system if the model is unreachable.
5. ETA uses Haversine distance and assumed 20 km/h average travel speed plus prep minutes. City-centre coordinates are the fallback if exact coordinates are not supplied; no live traffic claim.
6. The web chat calls the registered MCP functions through the SDK tool registry in-process; the external clients call the identical registered functions via Streamable HTTP. Both use server-side identity and the same tested commerce service.
7. Confirmation token is server-generated, short-lived, tied to cart snapshot and user, invalidated by edits. High value requires separate additional approval; no real payment.
8. Past orders can be retrieved only by the authenticated user, and the current profile is revalidated before repeating the order. A separate authenticated SSE stream pushes simulated status updates.
9. The typed REST input models reject malformed requests. Chat validates a saved per-order policy after every mutation and before placement; SQLite WAL and transactions protect against confirmation replay.
10. Token issuance is open by contest contract for evaluator profiling. Real production should rate-limit this endpoint, restrict demo token access and secure cross-site origin policies.
