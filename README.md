# Twiggy Genie

A simulated food-ordering assistant for India AI Open Round 2. All transactions are local simulations. Use fictitious details. Food safety checks cover only the supplied dataset labels.

## Run locally

Use Python 3.12 and Bash from this directory.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python seed.py
python -m uvicorn server:app --port 8000
```

Open http://127.0.0.1:8000 and choose **Try a private demo** for a fresh isolated account. For a repeatable login, create an account with a test email such as genie@example.test and your own eight-character or longer password. No published shared password. Set delivery preferences before ordering. Try Dosa → Make it two → Swap for paneer → Yes → Track order. Cancel within 36 seconds. Use “My usual” after an uncancelled order.

The seed script verifies the three JSON files against recorded hashes and downloads missing ones from the official archive. Data and local databases stay out of Git. Export variables from .env.example in your shell. Files named .env are not loaded automatically. PORT must match the listener. Run one worker. Leave both Groq variables empty for the free local path. With an existing key and a supported tool-calling model ID, Groq receives search messages and the search schema. Provider errors fall back to local rules. Never put credentials in browser code or Git. Configure provider limits before enabling on a public endpoint. No live provider run has been verified.

## Remote client

```bash
curl -s http://127.0.0.1:8000/api/eval/token -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Use the returned token as Authorization Bearer on /mcp with Streamable HTTP. See tests/smoke_mcp.py for a real SDK client. Search with search_restaurants, get_menu, then add_to_cart and view_cart. Show preview_order before place_order. Pass its confirmation_id after approval, confirmed_over_budget if applicable and confirmed_over_2000 after a distinct second approval above ₹2,000. Use track_order and cancel_order with order_id. The six dataset cities and seven allergen categories are supported. Unsupported cities and allergy labels fail validation. Diet choices are veg, jain, eggetarian and nonveg.

## Verification

```bash
bash tests/run.sh tests/guards.py tests/evaluate.py
python -m pip install playwright
python -m playwright install chromium
bash tests/run.sh tests/browser.py
```

The runner starts its own temporary SQLite server on port 8031, disables provider calls and runs the MCP smoke test first. CHROMIUM can point to an installed headless executable. Only use guards.py with the isolated runner because it deliberately expires test confirmations. Evaluation overwrites evaluation.json. See [architecture and walkthrough](ARCHITECTURE.md).

## Deployment review

The Dockerfile targets one Linux container. Build with `docker build -t twiggy .` and run with `docker run --rm -p 8000:8000 -v twiggy-state:/state twiggy`. Set PUBLIC_BASE_URL to the external HTTPS origin and preserve Authorization and streaming responses through the proxy. The Render free preview configuration uses Docker and /health. [Render free limits](https://render.com/docs/free) include idle spin-down, 750 monthly workspace instance hours and ephemeral disk. SQLite data can disappear on restart. Free preview hosting alone cannot guarantee durable accounts or availability through January 31. Before judging, choose approved durable storage, test restart persistence, check cold startup, run smoke_mcp.py with BASE_URL set to the public origin and verify signup, checkout and SSE in an incognito window. No hosting or contest submission has occurred. Docker build and remote connectivity are unverified.

## AI assistance log

The initial commerce and MCP baseline was supplied from an earlier AI-assisted session. Codex continued in this fresh directory, created local commits under Codex, implemented typed schemas, chat, UI, deployment files and tests, ran local evaluation and fixed a dish versus venue matching bug found by browser automation. The tested local fallback used no inference API. Vijay needs to review the code, explain the design, perform his own walkthrough and make any required declarations personally.

## Measured local evaluation

All 40 official rows ran through POST /api/chat with fresh tokens and real loopback MCP sessions. The set contains 13 distinct prompt texts across different profiles. The rules path passed 35/40 (87.5%), with 0 detected diet, allergy or premature approval violations, 3.85 MCP calls per case, 346.65 ms mean elapsed per case including scripted approval turns and streamed text, and $0 inference spend. Timing excludes token creation. See [per-case replies and stages](evaluation.json). These results describe the local controller only.

Cases 5, 15 and 29 lacked the requested biryani at an open restaurant in the specified city. Cases 20 and 34 lacked a matching vegetarian, tree-nut-safe dessert under ₹150 among the supported dessert names. The assistant declined all five. Case 5 therefore did not exercise the second approval. The separate 30-dosa test did. Case 6 received a no-match response for an absent restaurant. The separate R023 test exercised an actual injected description. The evaluator checks observable constraints, clarification or refusal and placement after approval. It does not grade all semantic nuances, hidden cases or live model quality.

## Feature status

Locally exercised authentication, profile changes, commerce, typed MCP, streamed chat, checkout guards, simulation and evaluation. Browser automation covered signup, quantity, swap, checkout, pushed ACCEPTED, cancellation, login and mobile demo. Prior-order ranking and the full simulated delivery sequence are implemented with limited automated coverage. Search interpretation uses rules unless configured. The visible response streams controller-generated text. Public deployment, persistent remote storage and a live model walkthrough remain open.
