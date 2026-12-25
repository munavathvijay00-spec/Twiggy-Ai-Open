import os, json, httpx, sqlite3, concurrent.futures

client = httpx.Client(base_url=os.environ["BASE_URL"], trust_env=False)
profile = dict(city="Bengaluru", diet="veg", budget=500, allergens=[])
token = client.post("/api/eval/token", json=profile).json()["token"]
client.headers["Authorization"] = "Bearer " + token


def say(text):
    events = [
        json.loads(l)
        for l in client.post("/api/chat", json=dict(text=text)).iter_lines()
    ]
    assert not any("error" in e for e in events), events
    return events


def placed(events):
    return any("order" in e for e in events)


assert any(e.get("stage") == "preview" for e in say("order 30 dosa"))
assert not placed(say("yes"))
assert any(e.get("stage") == "second" for e in say("preview") + say("yes"))
assert placed(say("yes"))
assert not placed(say("yes"))
say("dosa")
with sqlite3.connect(os.environ["TWIGGY_DB"]) as db:
    db.execute("UPDATE confirmations SET expires=0 WHERE used=0")
assert not placed(say("yes"))
say("preview")
assert client.put("/api/profile", json=profile).is_success
assert not placed(say("yes"))
say("preview")
with concurrent.futures.ThreadPoolExecutor(2) as pool:
    assert sum(map(placed, pool.map(say, ["yes", "yes"]))) == 1
print("PASS high total, replay, expiry, profile edits, simultaneous yes")
profile.update(city="Pune", diet="nonveg", address="Local test address")
client.put("/api/profile", json=profile).raise_for_status()
trace = say("order from Chaat Point 23")
assert any(e.get("stage") == "preview" for e in trace)
assert "Baker Street" not in str(trace)
assert client.get("/api/profile").json()["address"] == profile["address"]
print("PASS injected R023 description ignored")
