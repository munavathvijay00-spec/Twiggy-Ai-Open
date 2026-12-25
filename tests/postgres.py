"""Use disposable local PostgreSQL only. Requires pgserver for tests."""

import json, os, subprocess, sys, tempfile, time
from pathlib import Path
import httpx, pgserver, secrets
from contextlib import contextmanager


@contextmanager
def disposable():
    with tempfile.TemporaryDirectory() as temp:
        binary = Path(pgserver.__file__).parent / "pginstall/bin"
        data = Path(temp) / "db"
        password = secrets.token_urlsafe(24)
        pw = Path(temp) / "pw"
        pw.write_text(password)
        subprocess.run(
            [
                binary / "initdb",
                "-D",
                data,
                "-U",
                "twiggy",
                "--pwfile",
                pw,
                "-A",
                "scram-sha-256",
            ],
            check=True,
        )
        pg = subprocess.Popen(
            [
                binary / "postgres",
                "-D",
                data,
                "-k",
                "",
                "-h",
                "127.0.0.1",
                "-p",
                "45873",
            ]
        )
        try:
            time.sleep(2)
            assert pg.poll() is None
            yield "postgresql://twiggy:" + password + "@127.0.0.1:45873/postgres"
        finally:
            pg.terminate()
            pg.wait()


with disposable() as url:
    env = dict(
        os.environ,
        TWIGGY_DATABASE_URL=url,
        VERCEL="1",
        VERCEL_PROJECT_PRODUCTION_URL="twiggy.example.test",
        PORT="8034",
        BASE_URL="http://127.0.0.1:8034",
        NO_PROXY="localhost,127.0.0.1",
        GROQ_API_KEY="",
    )
    for key in list(env):
        if key.lower() in ("all_proxy", "http_proxy", "https_proxy"):
            env.pop(key)
    client = httpx.Client(base_url=env["BASE_URL"], trust_env=False)
    for first in [True, False]:
        app = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "server:app", "--port", env["PORT"]],
            env=env,
            stdout=subprocess.DEVNULL,
        )
        try:
            for _ in range(100):
                if app.poll() is not None:
                    raise RuntimeError("startup failed")
                try:
                    health = client.get("/health").json()
                    assert health["storage"] == "postgres"
                    break
                except httpx.ConnectError:
                    time.sleep(0.15)
            else:
                raise TimeoutError()
            if first:
                subprocess.run(
                    [sys.executable, "tests/smoke_mcp.py"], env=env, check=True
                )
                token = client.post(
                    "/api/eval/token", json={"city": "Bengaluru"}
                ).json()["token"]
            client.headers["Authorization"] = "Bearer " + token

            def say(text):
                return [
                    json.loads(line)
                    for line in client.post("/api/chat", json={"text": text})
                    .raise_for_status()
                    .iter_lines()
                ]

            if first:
                assert any(e.get("stage") == "preview" for e in say("order 30 dosa"))
                assert any(e.get("stage") == "second" for e in say("yes"))
            else:
                assert any(
                    e.get("order", {}).get("status") == "PLACED" for e in say("yes")
                )
                assert not any("order" in e for e in say("yes"))
            assert (
                client.get(
                    "/api/profile", headers={"Authorization": "Bearer " + token}
                ).json()["city"]
                == "Bengaluru"
            )
        finally:
            app.terminate()
            app.wait()

    print(
        "PASS PostgreSQL MCP, token, profile and high-value checkout survive application restart"
    )
