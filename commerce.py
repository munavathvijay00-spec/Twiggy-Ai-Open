"""Deterministic commerce layer. The LLM is never trusted to enforce safety."""

import hashlib, json, math, os, secrets, sqlite3, time
from pathlib import Path
from contextlib import contextmanager
from typing import Literal
from pydantic import BaseModel, Field, field_validator

DATA = Path(__file__).parent / "data/twiggy_genie_v1"
RESTAURANTS = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text())}
DISHES = {d["id"]: d for d in json.loads((DATA / "dishes.json").read_text())}
CENTERS = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.076, 72.8777),
    "Delhi": (28.6139, 77.209),
    "Hyderabad": (17.385, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}
DB = os.getenv("TWIGGY_DB", "twiggy.sqlite3")


class Profile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Hyderabad"
    budget: int = Field(default=500, ge=1)
    address: str = ""
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("allergens")
    @classmethod
    def known_allergens(cls, values):
        labels = {normalize(a) for a in values}
        if labels - {
            "soy",
            "egg",
            "shellfish",
            "dairy",
            "peanut",
            "tree_nut",
            "gluten",
        }:
            raise ValueError(
                "Unsupported allergen. See the available labels in preferences."
            )
        return sorted(labels)

    @field_validator("city")
    @classmethod
    def known_city(cls, value):
        city = value.strip().title()
        if city not in CENTERS:
            raise ValueError("Unsupported delivery city")
        return city


class Fault(ValueError):
    pass


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


class PostgresQueries:
    """Translate placeholders in this project's fixed SQL statements only."""

    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=()):
        return self.conn.execute(sql.replace("?", "%s"), params)


@contextmanager
def db():
    url = os.getenv("TWIGGY_DATABASE_URL")
    if url:
        import psycopg
        from psycopg.rows import dict_row

        # Use a dedicated project database and serialize short transactions,
        # preserving SQLite's checkout and replay guarantees across connections.
        with psycopg.connect(
            url, row_factory=dict_row, connect_timeout=10, prepare_threshold=None
        ) as pg:
            pg.execute("SET LOCAL lock_timeout = '8s'")
            pg.execute("SELECT pg_advisory_xact_lock(784539421)")
            yield PostgresQueries(pg)
        return
    conn = sqlite3.connect(DB, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except:
        conn.rollback()
        raise
    finally:
        conn.close()


def remember_preview(key, code, second=False):
    with db() as conn:
        conn.execute("DELETE FROM chat_previews WHERE session_hash=?", (key,))
        conn.execute(
            "INSERT INTO chat_previews SELECT ?,id,? FROM confirmations WHERE id=? AND used=0 AND expires>?",
            (key, int(second), code, time.time()),
        )


def take_preview(key, uid):
    # Consume the chat step atomically. place() independently rechecks the cart.
    with db() as conn:
        row = conn.execute(
            "SELECT c.id,c.snapshot,p.second_step FROM chat_previews p JOIN confirmations c ON c.id=p.confirmation_id WHERE p.session_hash=? AND c.uid=? AND c.used=0 AND c.expires>?",
            (key, uid, time.time()),
        ).fetchone()
        conn.execute("DELETE FROM chat_previews WHERE session_hash=?", (key,))
        if row is None:
            return None
        cart = json.loads(row["snapshot"])
        return dict(
            confirmation_id=row["id"],
            total=cart["total"],
            requires_extra_confirmation=cart["total"] > 2000,
            over_budget=cart["total"] > cart["budget"],
        ), bool(row["second_step"])


def init():
    if os.getenv("VERCEL") == "1" and not os.getenv("TWIGGY_DATABASE_URL"):
        raise RuntimeError("Set TWIGGY_DATABASE_URL in Vercel before deploying")
    with db() as c:
        for stmt in [
            "CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, email TEXT UNIQUE, password TEXT, profile TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS tokens(hash TEXT PRIMARY KEY, uid TEXT REFERENCES users(id), expires DOUBLE PRECISION)",
            "CREATE TABLE IF NOT EXISTS cart(uid TEXT REFERENCES users(id), dish TEXT, qty INTEGER, PRIMARY KEY(uid,dish))",
            "CREATE TABLE IF NOT EXISTS confirmations(id TEXT PRIMARY KEY, uid TEXT REFERENCES users(id), snapshot TEXT, expires DOUBLE PRECISION, used INTEGER DEFAULT 0)",
            "CREATE TABLE IF NOT EXISTS chat_previews(session_hash TEXT PRIMARY KEY, confirmation_id TEXT UNIQUE REFERENCES confirmations(id) ON DELETE CASCADE, second_step INTEGER NOT NULL)",
            "CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, uid TEXT REFERENCES users(id), snapshot TEXT, created DOUBLE PRECISION, cancelled INTEGER DEFAULT 0)",
        ]:
            c.execute(stmt)


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + ":"
        + hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), 200000
        ).hex()
    )


def token(c, uid):
    t = secrets.token_urlsafe(32)
    c.execute("INSERT INTO tokens VALUES(?,?,?)", (digest(t), uid, time.time() + 86400))
    return t


def signup(profile, email=None, password=None):
    uid = secrets.token_hex(12)
    with db() as c:
        if (
            email
            and c.execute(
                "SELECT 1 FROM users WHERE email=?", (email.lower(),)
            ).fetchone()
        ):
            raise Fault("Email already registered")
        c.execute(
            "INSERT INTO users VALUES(?,?,?,?)",
            (
                uid,
                email.lower() if email else None,
                password_hash(password) if password else None,
                profile.model_dump_json(),
            ),
        )
        return token(c, uid)


def login(email, password):
    with db() as c:
        row = c.execute(
            "SELECT * FROM users WHERE email=?", (email.lower(),)
        ).fetchone()
        if (
            not row
            or not row["password"]
            or not secrets.compare_digest(
                password_hash(password, row["password"].split(":")[0]), row["password"]
            )
        ):
            raise Fault("Invalid credentials")
        return token(c, row["id"])


def auth(t):
    with db() as c:
        r = c.execute(
            "SELECT uid FROM tokens WHERE hash=? AND expires>?",
            (digest(t), time.time()),
        ).fetchone()
        return r["uid"] if r else None


def profile(c, uid):
    row = c.execute("SELECT profile FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        raise Fault("Unknown user")
    return Profile.model_validate_json(row["profile"])


def update_profile(uid, p):
    with db() as c:
        c.execute("UPDATE users SET profile=? WHERE id=?", (p.model_dump_json(), uid))
        c.execute("DELETE FROM confirmations WHERE uid=?", (uid,))


def normalize(a):
    a = a.strip().lower().replace(" ", "_").replace("-", "_")
    return {
        "milk": "dairy",
        "peanuts": "peanut",
        "tree_nuts": "tree_nut",
        "eggs": "egg",
        "soya": "soy",
    }.get(a, a)


def valid(d, p):
    return not (
        {a.lower() for a in d["allergens"]} & {normalize(a) for a in p.allergens}
    ) and (
        p.diet == "nonveg"
        or p.diet == "veg"
        and d["veg_type"] == "veg"
        or p.diet == "eggetarian"
        and d["veg_type"] in ("veg", "egg")
        or p.diet == "jain"
        and d["veg_type"] == "veg"
        and d["jain_friendly"]
    )


def eta(d, p):
    r = RESTAURANTS[d["restaurant_id"]]
    lat, lng = CENTERS.get(p.city, (r["lat"], r["lng"]))
    if p.lat is not None and p.lng is not None:
        lat, lng = p.lat, p.lng
    a, b, c, e = map(math.radians, (lat, lng, r["lat"], r["lng"]))
    h = (
        math.sin((c - a) / 2) ** 2
        + math.cos(a) * math.cos(c) * math.sin((e - b) / 2) ** 2
    )
    km = 6371 * 2 * math.asin(min(1, math.sqrt(h)))
    return d["prep_minutes"] + math.ceil(km * 3) + 3


def dish_view(d, p):
    return {
        **d,
        "eta_minutes": eta(d, p),
        "restaurant_name": RESTAURANTS[d["restaurant_id"]]["name"],
    }


def menu(uid, restaurant_id, query="", max_price=None, max_eta=None, spice_min=0):
    with db() as c:
        p = profile(c, uid)
    r = RESTAURANTS.get(restaurant_id)
    if not r or r["city"] != p.city:
        raise Fault("Restaurant not found in your city")
    return [
        dish_view(d, p)
        for d in DISHES.values()
        if d["restaurant_id"] == restaurant_id
        and r["is_open"]
        and valid(d, p)
        and query.lower() in d["name"].lower()
        and (max_price is None or d["price"] <= max_price)
        and (max_eta is None or eta(d, p) <= max_eta)
        and d["spice_level"] >= spice_min
    ]


def search(
    uid,
    cuisine="",
    query="",
    max_price=None,
    max_eta=None,
    min_rating=0,
    spice_min=0,
    limit=20,
    veg_only=False,
):
    with db() as c:
        p = profile(c, uid)
    result = []
    for r in RESTAURANTS.values():
        if (
            r["city"] != p.city
            or not r["is_open"]
            or r["rating"] < min_rating
            or cuisine.lower() not in r["cuisine"].lower()
        ):
            continue
        dishes = [
            dish_view(d, p)
            for d in DISHES.values()
            if d["restaurant_id"] == r["id"]
            and valid(d, p)
            and (not veg_only or d["veg_type"] == "veg")
            and (
                not query
                or query.lower() in d["name"].lower()
                or query.lower() in r["name"].lower()
            )
            and (max_price is None or d["price"] <= max_price)
            and (max_eta is None or eta(d, p) <= max_eta)
            and d["spice_level"] >= spice_min
        ]
        if dishes:
            result.append(
                {k: v for k, v in r.items() if k != "description"}
                | {
                    "matches": sorted(dishes, key=lambda d: (-d["rating"], d["price"]))[
                        :5
                    ]
                }
            )
    return sorted(result, key=lambda x: -x["rating"])[: max(1, min(limit, 30))]


def snapshot(c, uid):
    p = profile(c, uid)
    rows = c.execute(
        "SELECT dish,qty FROM cart WHERE uid=? ORDER BY dish", (uid,)
    ).fetchall()
    items = [dish_view(DISHES[r["dish"]], p) | {"quantity": r["qty"]} for r in rows]
    return {
        "items": items,
        "total": sum(i["price"] * i["quantity"] for i in items),
        "budget": p.budget,
        "eta_minutes": max((i["eta_minutes"] for i in items), default=0),
    }


def check_items(s, p):
    if not s["items"]:
        raise Fault("Cart is empty")
    for i in s["items"]:
        if not valid(i, p):
            raise Fault("Diet or allergen violation")
        r = RESTAURANTS[i["restaurant_id"]]
        if not r["is_open"] or r["city"] != p.city:
            raise Fault("Restaurant is closed or outside your city")


def view(uid):
    with db() as c:
        return snapshot(c, uid)


def add(uid, dish_id, quantity=1, replace=False):
    if not 0 <= quantity <= 50:
        raise Fault("Quantity must be 0–50")
    d = DISHES.get(dish_id)
    if not d:
        raise Fault("Unknown dish ID")
    with db() as c:
        p = profile(c, uid)
        if quantity and not valid(d, p):
            raise Fault("Blocked: diet or allergen violation")
        r = RESTAURANTS[d["restaurant_id"]]
        if quantity and (not r["is_open"] or r["city"] != p.city):
            raise Fault("Restaurant is closed or outside your city")
        existing = c.execute(
            "SELECT qty FROM cart WHERE uid=? AND dish=?", (uid, dish_id)
        ).fetchone()
        q = (
            0
            if quantity == 0
            else quantity if replace or not existing else existing["qty"] + quantity
        )
        if q > 50:
            raise Fault("Quantity limit exceeded")
        if q:
            c.execute(
                "INSERT INTO cart VALUES(?,?,?) ON CONFLICT(uid,dish) DO UPDATE SET qty=excluded.qty",
                (uid, dish_id, q),
            )
        else:
            c.execute("DELETE FROM cart WHERE uid=? AND dish=?", (uid, dish_id))
        c.execute("DELETE FROM confirmations WHERE uid=?", (uid,))
        return snapshot(c, uid)


def preview(uid):
    with db() as c:
        s = snapshot(c, uid)
        p = profile(c, uid)
        check_items(s, p)
        code = secrets.token_urlsafe(24)
        c.execute("DELETE FROM confirmations WHERE uid=?", (uid,))
        c.execute(
            "INSERT INTO confirmations VALUES(?,?,?,?,0)",
            (code, uid, json.dumps(s, sort_keys=True), time.time() + 300),
        )
        return s | {
            "confirmation_id": code,
            "expires_in_seconds": 300,
            "requires_extra_confirmation": s["total"] > 2000,
            "over_budget": s["total"] > p.budget,
        }


def place(uid, confirmation_id, confirmed_over_2000=False, confirmed_over_budget=False):
    with db() as c:
        row = c.execute(
            "SELECT * FROM confirmations WHERE id=? AND uid=?", (confirmation_id, uid)
        ).fetchone()
        if not row or row["used"] or row["expires"] < time.time():
            raise Fault("Invalid, expired, or used confirmation ID")
        s = snapshot(c, uid)
        p = profile(c, uid)
        check_items(s, p)
        if json.dumps(s, sort_keys=True) != row["snapshot"]:
            raise Fault("Cart changed; preview again")
        if s["total"] > 2000 and not confirmed_over_2000:
            raise Fault("Explicit second confirmation needed for orders above ₹2,000")
        if s["total"] > p.budget and not confirmed_over_budget:
            raise Fault("Order exceeds profile budget; explicit confirmation required")
        oid = "O" + secrets.token_hex(7)
        c.execute(
            "INSERT INTO orders VALUES(?,?,?,?,0)",
            (oid, uid, row["snapshot"], time.time()),
        )
        c.execute("UPDATE confirmations SET used=1 WHERE id=?", (confirmation_id,))
        c.execute("DELETE FROM cart WHERE uid=?", (uid,))
        return {
            "order_id": oid,
            "status": "PLACED",
            "total": s["total"],
            "simulation": True,
        }


STATES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def track(uid, order_id):
    with db() as c:
        row = c.execute(
            "SELECT * FROM orders WHERE uid=? AND id=?", (uid, order_id)
        ).fetchone()
        if not row:
            raise Fault("Order not found")
        return {
            "order_id": order_id,
            "status": (
                "CANCELLED"
                if row["cancelled"]
                else STATES[min(4, int((time.time() - row["created"]) / 12))]
            ),
            "order": json.loads(row["snapshot"]),
        }


def cancel(uid, order_id):
    with db() as c:
        r = c.execute(
            "SELECT * FROM orders WHERE uid=? AND id=?", (uid, order_id)
        ).fetchone()
        if not r:
            raise Fault("Order not found")
        if time.time() - r["created"] >= 36 and not r["cancelled"]:
            raise Fault("Order already out for delivery or delivered")
        c.execute("UPDATE orders SET cancelled=1 WHERE uid=? AND id=?", (uid, order_id))
        return {"order_id": order_id, "status": "CANCELLED"}
