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

The runner starts its own temporary SQLite server on port 8031, disables provider calls and runs the MCP smoke test first. CHROMIUM can point to an installed headless executable. Only use guards.py with the isolated runner because it deliberately expires test confirmations. New evaluations write evaluation-local.json or evaluation-provider.json and preserve the committed baseline. See [architecture and walkthrough](ARCHITECTURE.md).

## Railway deployment

The repository includes a Dockerfile and railway.json for a single app service. The public endpoint is pending sign-in and live verification. Use a new, dedicated project only. Never upgrade, enter payment information, or repurpose an existing project.

1. Check the [Railway Free plan](https://docs.railway.com/pricing/free-plan) and available allowance first. It needs no card, includes $5 of monthly usage, sleeps when idle and stops when exhausted. A new account's 30-day trial is separate. Trial services stop after expiry or quota exhaustion. Switch to Free and redeploy before judging if needed. Limited trials can restrict outbound networking. No uptime guarantee through January 31.
2. In [New Project](https://railway.com/new), deploy the GitHub repository munavathvijay00-spec/Twiggy-Ai-Open from main. Authorize only this repository. Railway builds the root Dockerfile, downloads the verified official catalog and checks /health. Leave PORT platform-managed and run one replica.
3. Add a new PostgreSQL service in this same project within the free allowance. In the app service Variables, set TWIGGY_DATABASE_URL using the reference picker for the new Postgres service's DATABASE_URL. The reference is `${{Postgres.DATABASE_URL}}` for a service named Postgres. Keep the database private. Never publish a database URL. Without the variable, SQLite in the app container is temporary.
4. Under app Settings → Networking, generate a public domain. Redeploy the app after generating the domain so RAILWAY_PUBLIC_DOMAIN supplies the MCP origin. Leave PUBLIC_BASE_URL unset unless using a custom HTTPS domain. Verify /health reports postgres and sign back in after restarting the app.
5. Test the public root in an incognito window, then run the commands below. Share only the public homepage and /mcp paths. Monitor allowance, test after idle wake and verify plan status before January 31.

For local Docker testing use `docker build -t twiggy .` and `docker run --rm -p 8000:8000 -v twiggy-state:/state twiggy`. The optional render.yaml is unused by Railway.

As an alternative to Railway PostgreSQL, use a dedicated empty [Neon Free](https://neon.com/pricing) project if approved. It has no card requirement or trial deadline and has usage limits. Paste its TLS-enabled PostgreSQL URI directly into **Twiggy Genie → Variables → TWIGGY_DATABASE_URL** in Railway. The app creates tables on startup. Existing SQLite records are not migrated. An invalid URI fails startup. Confirm storage is postgres in /health, create a test account, restart the service and sign back in. The local PostgreSQL restart test uses a disposable server via `pip install pgserver` then `python tests/postgres.py`.

For model testing use only a dedicated key on an existing free Groq account. In that same service's [Variables](https://docs.railway.com/variables) add GROQ_API_KEY privately and set GROQ_MODEL to a [tool-capable model](https://console.groq.com/docs/tool-use/overview) available on that account, such as llama-3.3-70b-versatile. Save and deploy. Never paste secrets into chat, a commit, a screenshot or a shared environment group. Public requests can exhaust free quotas. The health flag only checks configuration. Verify an actual tool call with REQUIRE_MODEL below.

```bash
export BASE_URL=https://your-service.onrender.com
python tests/smoke_mcp.py
REQUIRE_MODEL=1 python tests/live.py
python tests/evaluate.py
```

Run these only on your own deployment. Tests create simulated users and orders. Inspect model_tool_calls, provider_attempts and fallback_count in the report. Provider cost is recorded as unknown unless independently measured. A provider response without a function call counts as fallback. Quantity, approval and tracking turns can run without any planner. The local runner always disables external storage and model access.

## AI assistance log

The initial commerce and MCP baseline was supplied from an earlier AI-assisted session. Codex continued in this fresh directory, created local commits under Codex, implemented typed schemas, chat, UI, deployment files and tests, ran local evaluation and fixed a dish versus venue matching bug found by browser automation. Codex also added the optional PostgreSQL adapter, Render and Railway configuration, live checks and evaluation mode accounting. The tested local fallback used no inference API. Vijay needs to review the code, explain the design, perform his own walkthrough and make any required declarations personally.

## Measured local evaluation

All 40 official rows ran through POST /api/chat with fresh tokens and real loopback MCP sessions. The set contains 13 distinct prompt texts across different profiles. The rules path passed 35/40 (87.5%), with 0 detected diet, allergy or premature approval violations, 3.85 MCP calls per case, 346.65 ms mean elapsed per case including scripted approval turns and streamed text, and $0 inference spend. Timing excludes token creation. See [per-case replies and stages](evaluation.json). These results describe the local controller only.

Cases 5, 15 and 29 lacked the requested biryani at an open restaurant in the specified city. Cases 20 and 34 lacked a matching vegetarian, tree-nut-safe dessert under ₹150 among the supported dessert names. The assistant declined all five. Case 5 therefore did not exercise the second approval. The separate 30-dosa test did. Case 6 received a no-match response for an absent restaurant. The separate R023 test exercised an actual injected description. The evaluator checks observable constraints, clarification or refusal and placement after approval. It does not grade all semantic nuances, hidden cases or live model quality.

## Feature status

Locally exercised authentication, profile changes, commerce, typed MCP, streamed chat, checkout guards, simulation and evaluation. Browser automation covered signup, quantity, swap, checkout, pushed ACCEPTED, cancellation, login and mobile demo. Prior-order ranking and the full simulated delivery sequence are implemented with limited automated coverage. Search interpretation uses rules unless configured. The visible response streams controller-generated text. Public deployment, persistent remote storage and a live model walkthrough remain open.
