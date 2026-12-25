set -eu
unset ALL_PROXY HTTP_PROXY HTTPS_PROXY all_proxy http_proxy https_proxy
export PORT=8031 BASE_URL=http://127.0.0.1:8031 TWIGGY_DB=$(mktemp)
export NO_PROXY=localhost,127.0.0.1
unset GROQ_API_KEY TWIGGY_DATABASE_URL
python -m uvicorn server:app --port "$PORT" > "$TWIGGY_DB.log" 2>&1 &
pid=$!
trap 'kill "$pid" || true' EXIT
for i in {1..50}; do curl -sf "$BASE_URL/health" && break; sleep .2; done
kill -0 "$pid" || { tail "$TWIGGY_DB.log"; exit 1; }
python tests/smoke_mcp.py
for test in "$@"; do python "$test"; done
