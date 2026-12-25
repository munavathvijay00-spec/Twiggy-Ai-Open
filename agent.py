"""One chat turn uses one authenticated Streamable HTTP MCP session."""

import asyncio, json, os, re
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import commerce as c
from pydantic import BaseModel, Field


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=500)


def history(uid):
    with c.db() as db:
        rows = db.execute(
            "SELECT id,snapshot,cancelled FROM orders WHERE uid=? ORDER BY created DESC LIMIT 10",
            (uid,),
        ).fetchall()
    return rows


def local(t):
    names = {d["name"].split(" (")[0].lower() for d in c.DISHES.values()}
    names.update(
        (
            "rice",
            "dosa",
            "biryani",
            "paneer",
            "chicken",
            "salad",
            "noodles",
            "brownie",
            "chicken biryani",
            "pizza",
            "burger",
        )
    )
    q = max((n for n in names if n in t), key=len, default="")
    cuisine = next(
        (
            r["cuisine"]
            for r in c.RESTAURANTS.values()
            if r["cuisine"].lower() in t and not q
        ),
        "",
    )
    if "dessert" in t:
        cuisine = "Desserts"
    if "light" in t and not q:
        q = "salad"
    if m := re.search(r"from ([\w ]+)", t):
        q = m[1].strip()
    args = dict(
        query=q,
        cuisine=cuisine,
        spice_min=3 if "spicy" in t else 0,
        veg_only=bool(re.search(r"\bveg(etarian)?\b", t)),
    )
    if m := re.search(r"(?:under|below|within) ₹?(\d+)(?!\d| min)", t):
        args["max_price"] = int(m[1]) - 1
    if m := re.search(r"(\d+) min", t):
        args["max_eta"] = int(m[1])
    if (
        q
        or cuisine
        or args["spice_min"]
        or re.search(r"\b(food|lunch|dinner|breakfast|meal)\b", t)
    ):
        return args


async def plan(session, t, emit):
    args = local(t)
    key = os.getenv("GROQ_API_KEY")
    if key and os.getenv("GROQ_MODEL"):
        try:
            tool = next(
                x
                for x in (await session.list_tools()).tools
                if x.name == "search_restaurants"
            )
            body = dict(
                model=os.environ["GROQ_MODEL"],
                messages=[
                    dict(
                        role="system",
                        content="Use search_restaurants only for specific food requests. Use singular dish substrings. If vague ask for clarification.",
                    ),
                    dict(role="user", content=t),
                ],
                tools=[
                    dict(
                        type="function",
                        function=dict(
                            name=tool.name,
                            description=tool.description,
                            parameters=tool.inputSchema,
                        ),
                    )
                ],
                temperature=0,
            )
            async with httpx.AsyncClient(timeout=10) as client:
                res = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": "Bearer " + key},
                    json=body,
                )
                res.raise_for_status()
                calls = res.json()["choices"][0]["message"].get("tool_calls") or []
                if calls:
                    f = calls[0]["function"]
                    if f["name"] != tool.name:
                        raise ValueError()
                    proposed = json.loads(f["arguments"])
                    if (
                        not isinstance(proposed, dict)
                        or not proposed.keys() <= tool.inputSchema["properties"].keys()
                    ):
                        raise ValueError()
                    args = proposed | {k: v for k, v in (args or {}).items() if v}
                emit(
                    mode=(
                        "Groq search planner"
                        if calls
                        else "Groq replied without tool call · local rules"
                    ),
                    model=body["model"],
                )
                return args
        except (ValueError, KeyError, TypeError, IndexError, httpx.HTTPError):
            emit(mode="Provider unavailable · local rules")
    else:
        emit(mode="Local rules")
    return args


async def respond(session, uid, key, text, emit):
    async def call(name, **kw):
        emit(tool=name, args={k: v for k, v in kw.items() if k != "confirmation_id"})
        result = await session.call_tool(name, kw)
        if result.isError:
            raise c.Fault(result.content[0].text)
        obj = result.structuredContent
        obj = obj.get("result", obj)
        if isinstance(obj, dict) and "items" in obj:
            emit(cart={k: v for k, v in obj.items() if k != "confirmation_id"})
        return obj

    t = text.strip().lower().rstrip(".!")
    previous = c.take_preview(key, uid)
    if t in ("yes", "confirm", "yes again"):
        if not previous:
            return "Please preview your cart first."
        preview, second = previous
        if preview["requires_extra_confirmation"] and not second:
            c.remember_preview(key, preview["confirmation_id"], True)
            emit(stage="second")
            return f"₹{preview['total']} exceeds ₹2,000. Please say yes again to approve this amount."
        receipt = await call(
            "place_order",
            confirmation_id=preview["confirmation_id"],
            confirmed_over_budget=preview["over_budget"],
            confirmed_over_2000=second,
        )
        emit(order=receipt)
        await call("view_cart")
        return "Simulated order placed · " + receipt["order_id"]
    if t == "no":
        return "Checkout stopped. Your cart is unchanged."
    rows = history(uid)
    if t in ("track", "track order", "cancel", "cancel order"):
        if not rows:
            return "No previous orders."
        order = await call(
            "cancel_order" if t.startswith("cancel") else "track_order",
            order_id=rows[0]["id"],
        )
        emit(order=order)
        return order["order_id"] + " · " + order["status"]
    cart = await call("view_cart")
    items = cart["items"]
    if t in ("cart", "view cart"):
        return f"Cart total ₹{cart['total']}."
    if t == "clear":
        for i in items:
            await call("add_to_cart", dish_id=i["id"], quantity=0)
        return "Cart cleared."
    if t.startswith("make it") or t.startswith("make two"):
        if len(items) != 1:
            return "Which dish should I change?"
        m = re.fullmatch(r"make (?:it )?(two|\d+)", t)
        if not m:
            return "How many portions?"
        await call(
            "add_to_cart",
            dish_id=items[0]["id"],
            quantity=2 if m[1] == "two" else int(m[1]),
            replace=True,
        )
    elif t not in ("preview", "checkout", "preview order"):
        swap = t.startswith("swap")
        if swap and len(items) != 1:
            return "Which single item should I swap?"
        target = re.split(r"\b(?:for|with|to) ", t)[-1] if swap else t
        prior = [
            i
            for row in rows
            if not row["cancelled"]
            for i in json.loads(row["snapshot"])["items"]
        ]
        if target in ("usual", "my usual", "reorder"):
            if not prior:
                return "No previous favourites yet. What would you like?"
            target = prior[0]["name"]
        args = await plan(session, target.lower(), emit)
        if not args:
            return "Which dish or cuisine would you like, and what budget?"
        qty = items[0]["quantity"] if swap else 2 if "for two" in t else 1
        if m := re.match(r"(?:order |add )?(\d+)\b", t):
            qty = int(m[1])
        with c.db() as db:
            p = c.profile(db, uid)
        if re.search(r"\bjain\b", t) and p.diet != "jain":
            return "Please select Jain in your profile before ordering."
        if re.search(r"allerg|without|\bno | free", t):
            mentioned = {
                a
                for a in (
                    "soy",
                    "egg",
                    "shellfish",
                    "dairy",
                    "peanut",
                    "tree_nut",
                    "gluten",
                )
                if a.replace("_", " ") in t
            }
            if not mentioned or not mentioned.issubset(
                set(map(c.normalize, p.allergens))
            ):
                return (
                    "Please save the exclusion in your allergy profile before ordering."
                )
        cap = args.get("max_price")
        if isinstance(cap, int) and qty > 0:
            args["max_price"] = (cap - (0 if swap else cart["total"])) // qty
        results = await call("search_restaurants", **args)
        matches = [
            d
            for r in results
            for d in r["matches"]
            if (not swap or d["id"] != items[0]["id"])
            and ("from " in t or (args.get("query") or "").lower() in d["name"].lower())
        ]
        if "dessert" in t:
            matches = []
            for dessert in ["gulab jamun", "rasmalai", "custard", "brownie", "chikki"]:
                results = await call(
                    "search_restaurants", **(args | dict(query=dessert, cuisine=""))
                )
                matches = [
                    d
                    for r in results
                    for d in r["matches"]
                    if dessert in d["name"].lower()
                ]
                if matches:
                    break
        if not matches:
            return "No matching option within your profile and filters. Would you like another dish?"
        favorite = {i["id"] for i in prior}
        pick = max(
            matches, key=lambda d: (d["id"] in favorite, d["rating"], -d["price"])
        )
        await call("add_to_cart", dish_id=pick["id"], quantity=qty)
        if swap:
            await call("add_to_cart", dish_id=items[0]["id"], quantity=0)
    preview = await call("preview_order")
    c.remember_preview(key, preview["confirmation_id"])
    emit(stage="preview")
    lines = ", ".join(
        f"{i['quantity']} × {i['name']} from {i['restaurant_name']}"
        for i in preview["items"]
    )
    warning = " Above your budget." if preview["over_budget"] else ""
    return f"Preview · {lines} · ₹{preview['total']} · {preview['eta_minutes']} min.{warning} Say yes to order or no to stop."


async def stream(uid, authorization, text, mcp_app):
    queue = asyncio.Queue()

    def emit(**event):
        queue.put_nowait(event)

    async def run():
        try:
            # Send actual MCP HTTP requests through ASGI without a listening port.
            url = "http://localhost/mcp"
            async with httpx.AsyncClient(
                headers={"Authorization": authorization},
                trust_env=False,
                transport=httpx.ASGITransport(app=mcp_app),
            ) as client, streamable_http_client(url, http_client=client) as (
                r,
                w,
                _,
            ), ClientSession(
                r, w
            ) as session:
                await session.initialize()
                try:
                    reply = await respond(
                        session, uid, c.digest(authorization), text, emit
                    )
                except c.Fault as exc:
                    reply = str(exc)
            for chunk in re.findall(r"\S+\s*", reply):
                emit(delta=chunk)
                await asyncio.sleep(0.008)
        except Exception:
            emit(
                error="Tool session interrupted. Check cart and tracking before retrying."
            )
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(run())
    try:
        while (event := await queue.get()) is not None:
            yield json.dumps(event) + "\n"
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
