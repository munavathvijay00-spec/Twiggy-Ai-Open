# Twiggy Genie architecture

```mermaid
flowchart TD
    UI[Browser] -->|signup, login, profile| HTTP[FastAPI]
    UI -->|POST chat, streamed NDJSON| Agent[Chat controller]
    Agent -->|optional search function only| Model[Groq]
    Agent -->|authenticated ASGI transport| MCP[FastMCP Streamable HTTP]
    Remote[External MCP client] -->|bearer| MCP
    MCP --> Core[Commerce checks]
    HTTP --> Core
    Core --> DB[(SQLite)]
    Core --> Data[Versioned JSON catalog]
    UI -->|authenticated fetch SSE| Events[Status stream]
    Events --> Core
```

## Trust and data

- Users have an opaque ID, unique nullable email, salted PBKDF2 password hash and JSON profile. Demo and evaluator identities have no login. Tokens store a SHA-256 digest, user ID and expiry. Only the browser gets the raw session token, held in session storage. Sign-out drops that local copy. Tokens last one day.
- Restaurants and dishes are immutable during a process. Each dish references one restaurant. Search strips descriptions and checks city, open flag, diet and allergen tags. No catalog text goes to the model. The browser writes strings with textContent.
- Cart rows use a composite user and dish key. A preview stores a random confirmation ID, owner, canonical cart JSON, five-minute expiry and used flag. Cart or profile changes delete previews. Place rechecks ownership, freshness, safety, snapshot equality and approvals in a SQLite immediate transaction. It records an order, consumes the ID and clears the cart together. Concurrent writes serialize. Read transactions also acquire the write lock, which limits throughput.
- Orders store the owner, cart snapshot, creation timestamp and cancellation bit. The status is derived from elapsed time, advancing every 12 seconds. Cancellation closes at 36 seconds. SSE checks once per second until cancellation or delivery. The invoice contains simulated items only. The delivery address lives in the profile and is not frozen in the invoice.
- ETA is prep plus three minutes per great-circle kilometre rounded up plus three minutes. Coordinates supplied through the profile API override the city centre. Address text is not geocoded. The cart uses the slowest dish and permits multiple restaurants.

## Walkthrough checkpoints

1. Follow signup into commerce.signup, then Verifier and uid in server.py. Why can't a tool argument switch accounts?
2. Trace “Dosa” through agent.local, plan, respond and search. Explain why a restaurant named Dosa cannot justify adding Gulab Jamun. A favourite from the ten most recent orders wins among eligible matches.
3. Use “make it two”, then “swap for paneer”. A swap adds before removing, so a failed add preserves the original. These are two MCP calls and interruption can leave both items. Inspect the cart after disconnects.
4. Ask for “order 30 dosa” in an empty Bengaluru demo. Explain why the first yes produces another question. The chat controller owns approvals, including over-budget consent. Independent MCP clients must obtain user consent themselves and pass the explicit flags. The backend cannot verify a human conversation inside another client.
5. Show tests/guards.py, test expiry and explain how reusing an ID fails. The chat_previews table maps a bearer digest to a confirmation and approval step. Database transactions consume each step, allowing approval after a worker restart.
6. Review evaluation.json alongside tests/evaluate.py. Distinguish unavailable inventory, policy compliance and linguistic accuracy. Local rule coverage is finite. The optional model proposes search arguments only. It never chooses a checkout function.

## Optional external storage

TWIGGY_DATABASE_URL routes the same commerce operations to a dedicated PostgreSQL database. The adapter converts static SQL placeholders for psycopg and uses double precision timestamps. A transaction-scoped advisory lock serializes operations like SQLite's immediate transactions. This favors simple replay protection at demo scale. Each operation opens a connection, which adds latency on remote databases. Database startup failure stops the app to prevent silent data loss. The chat client uses HTTPX ASGITransport against the same authenticated MCP app without a loopback socket. Vercel deployments require external PostgreSQL. No card-backed or unrelated database should be attached.
