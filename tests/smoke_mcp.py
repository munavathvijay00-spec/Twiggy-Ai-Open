"""Run with a live server: python tests/smoke_mcp.py."""

import asyncio, os, httpx, json
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE = os.getenv("BASE_URL", "http://localhost:8031")


async def main():
    async with httpx.AsyncClient() as client:
        r = await client.post(
            BASE + "/api/eval/token",
            json={
                "diet": "veg",
                "allergens": ["peanut"],
                "city": "Bengaluru",
                "budget": 500,
            },
        )
        r.raise_for_status()
        token = r.json()["token"]
        r2 = await client.post(
            BASE + "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        )
        r2.raise_for_status()
        token2 = r2.json()["token"]
        unauth = await client.post(BASE + "/mcp", json={})
        assert unauth.status_code == 401, unauth.status_code
    async with streamablehttp_client(
        BASE + "/mcp", headers={"Authorization": "Bearer " + token}
    ) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            assert all(
                t.outputSchema and t.inputSchema for t in (await s.list_tools()).tools
            )
            names = {t.name for t in (await s.list_tools()).tools}
            assert names == {
                "search_restaurants",
                "get_menu",
                "add_to_cart",
                "view_cart",
                "preview_order",
                "place_order",
                "track_order",
                "cancel_order",
            }, names

            async def call(n, **args):
                result = await s.call_tool(n, args)
                if result.isError:
                    print(n, result.content)
                    return None
                o = result.structuredContent
                return (
                    o.get("result", o)
                    if o is not None
                    else json.loads(result.content[0].text)
                )

            assert await call("place_order", confirmation_id="invalid") is None
            assert await call("add_to_cart", dish_id="D0002", quantity=1) is None
            assert await call("add_to_cart", dish_id="D0010") is None
            assert await call("add_to_cart", dish_id="D0305") is None
            assert await call("get_menu", restaurant_id="R013") == []
            found = await call(
                "search_restaurants",
                veg_only=True,
                max_price=350,
                min_rating=4,
                max_eta=60,
            )
            assert found and all(
                "description" not in r
                and r["rating"] >= 4
                and all(
                    d["price"] <= 350
                    and d["eta_minutes"] <= 60
                    and d["veg_type"] == "veg"
                    for d in r["matches"]
                )
                for r in found
            )
            menu = await call("get_menu", restaurant_id="R001")
            assert menu, menu
            added = await call("add_to_cart", dish_id="D0001", quantity=1)
            assert added["total"] == 343, added
            pre = await call("preview_order")
            assert pre["confirmation_id"]
            async with streamablehttp_client(
                BASE + "/mcp", headers={"Authorization": "Bearer " + token2}
            ) as (r2, w2, _):
                async with ClientSession(r2, w2) as s2:
                    await s2.initialize()
                    cross = await s2.call_tool(
                        "place_order", {"confirmation_id": pre["confirmation_id"]}
                    )
                    assert cross.isError
                    empty = await s2.call_tool("view_cart", {})
                    assert (
                        empty.structuredContent or json.loads(empty.content[0].text)
                    )["total"] == 0
            order = await call("place_order", confirmation_id=pre["confirmation_id"])
            assert order["status"] == "PLACED"
            assert (
                await call("place_order", confirmation_id=pre["confirmation_id"])
                is None
            )
            assert (await call("track_order", order_id=order["order_id"]))[
                "status"
            ] == "PLACED"
            assert (await call("cancel_order", order_id=order["order_id"]))[
                "status"
            ] == "CANCELLED"
            print(
                "PASS: eight tools, auth, diet, isolation, payment confirmation, replay, tracking, cancellation"
            )


asyncio.run(main())
