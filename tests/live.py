"""Exercise a clean HTTP client using only synthetic data on an authorized deployment."""

import json, os, secrets
import httpx

base = os.environ["BASE_URL"].rstrip("/")
assert base.startswith(("https://", "http://127.0.0.1:", "http://localhost:"))
client = httpx.Client(base_url=base, timeout=120, trust_env=base.startswith("https://"))
assert "Twiggy Genie" in client.get("/").raise_for_status().text
health = client.get("/health").raise_for_status().json()
assert health["restaurants"] == 120 and health["dishes"] == 3000
print("Anonymous homepage and health", health)
assert client.post("/mcp", json={}).status_code == 401
profile = dict(diet="veg", city="Bengaluru", allergens=["peanut"], budget=500)
credentials = dict(
    email=secrets.token_hex(10) + "@example.test", password=secrets.token_urlsafe(24)
)
client.post("/api/signup", json=dict(**credentials, profile=profile)).raise_for_status()
token = client.post("/api/login", json=credentials).raise_for_status().json()["token"]
client.headers["Authorization"] = "Bearer " + token


def say(message):
    response = client.post("/api/chat", json={"text": message}).raise_for_status()
    events = [json.loads(line) for line in response.iter_lines()]
    assert not any("error" in event for event in events)
    return events


assert not any("order" in e for e in say("yes"))
events = say("Dosa")
assert any(e.get("stage") == "preview" for e in events)
assert not any(e.get("tool") == "place_order" for e in events)
items = [e["cart"]["items"] for e in events if "cart" in e][-1]
assert items and all(
    "Dosa" in i["name"] and i["veg_type"] == "veg" and "peanut" not in i["allergens"]
    for i in items
)
modes = [e["mode"] for e in events if "mode" in e]
print("Observed planner", modes)
assert any(e.get("order", {}).get("status") == "PLACED" for e in say("yes"))
assert not any("order" in e for e in say("yes"))
assert any(e.get("order", {}).get("status") == "CANCELLED" for e in say("cancel"))
print("PASS signup, login, safe preview, placement, replay, cancellation")
if os.getenv("REQUIRE_MODEL") == "1":
    assert "Groq search planner" in modes, "No verified provider tool call"
