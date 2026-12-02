"""Order endpoint for the demo shop, with ground truth for duplicate-submission checks.

POST /demo-api/orders creates an order immediately, then waits `delay_ms` (the shop's simulated slowness)
before answering. With an `idempotency_key` a repeated submission returns the first order instead.
GET /demo-api/orders?session=... counts the orders of one test session (header X-PP-Session, set by the
runner on built-in targets). Test data only, kept in memory.
"""
import asyncio
import json
import threading
import time

from fastapi import APIRouter, Header, Query, Request

router = APIRouter()
MAX_DELAY_MS = 5000
MAX_KEYS = 5000  # remembered idempotency keys; the oldest are forgotten first
MAX_BODY = 16_000
MAX_ITEMS = 50


def _delay_ms(value) -> int:
    """A number of milliseconds from 0 to MAX_DELAY_MS; anything else (text, null, huge) counts as no delay."""
    try:
        return min(max(int(float(value)), 0), MAX_DELAY_MS)
    except (TypeError, ValueError, OverflowError):
        return 0


class OrderBook:
    def __init__(self):
        self._lock = threading.Lock()
        self._orders: dict[str, list[dict]] = {}
        self._keys: dict[tuple[str, str], dict] = {}
        self._next = 1000

    def create(self, session: str, key: str | None, items) -> tuple[dict, bool]:
        with self._lock:
            if key and (session, key) in self._keys:
                return self._keys[(session, key)], True
            self._next += 1
            order = {"order_id": self._next, "items": items[:MAX_ITEMS] if isinstance(items, list) else [],
                     "at": time.time()}
            self._orders.setdefault(session, []).append(order)
            if len(self._orders) > 2000:  # bounded memory
                self._orders.pop(next(iter(self._orders)))
            if key:
                self._keys[(session, key)] = order
                if len(self._keys) > MAX_KEYS:
                    self._keys.pop(next(iter(self._keys)))
            return order, False

    def count(self, session: str) -> dict:
        with self._lock:
            orders = self._orders.get(session, [])
            return {"session": session, "count": len(orders), "order_ids": [o["order_id"] for o in orders]}


BOOK = OrderBook()


def handle_post(session: str, body: dict) -> tuple[dict, float]:
    order, repeat = BOOK.create(session[:120] or "anonymous", str(body.get("idempotency_key") or "")[:80] or None,
                                body.get("items"))
    return {"order_id": order["order_id"], "repeat": repeat}, _delay_ms(body.get("delay_ms")) / 1000


@router.post("/demo-api/orders")
async def create_order(request: Request, x_pp_session: str = Header("")):
    try:
        raw = await request.body()
        body = json.loads(raw) if 0 < len(raw) <= MAX_BODY else {}
    except ValueError:
        body = {}
    reply, delay = handle_post(x_pp_session, body if isinstance(body, dict) else {})
    await asyncio.sleep(delay)
    return reply


@router.get("/demo-api/orders")
async def count_orders(session: str = Query(max_length=120)):
    return BOOK.count(session)
