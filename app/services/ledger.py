import json
from datetime import date, timedelta

from app.db import db, get_settings, row, rows
from app.timeutil import iso_now, parse_date, today


def money(value) -> float:
    return round(float(value or 0), 6)


def list_currencies(active_only: bool = False) -> list[dict]:
    sql = "SELECT * FROM currencies"
    if active_only:
        sql += " WHERE active = 1"
    sql += " ORDER BY code"
    with db() as conn:
        return rows(conn.execute(sql))


def add_currency(code: str, name: str, symbol: str, decimals: int = 2) -> dict:
    code = code.strip().upper()
    with db() as conn:
        conn.execute(
            """INSERT INTO currencies(code, name, symbol, decimals, active)
               VALUES (?, ?, ?, ?, 1)
               ON CONFLICT(code) DO UPDATE SET name=excluded.name, symbol=excluded.symbol,
               decimals=excluded.decimals, active=1""",
            (code, name.strip() or code, symbol.strip() or code, int(decimals)),
        )
        return row(conn.execute("SELECT * FROM currencies WHERE code = ?", (code,)))


def list_categories() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM categories WHERE active = 1 ORDER BY kind, parent_id, name"))


def add_category(name: str, kind: str, parent_id: int | None = None) -> dict:
    with db() as conn:
        conn.execute(
            "INSERT INTO categories(parent_id, name, kind) VALUES (?, ?, ?)",
            (parent_id, name.strip(), kind),
        )
        cid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        return row(conn.execute("SELECT * FROM categories WHERE id = ?", (cid,)))


def list_clients() -> list[dict]:
    with db() as conn:
        clients = rows(conn.execute("SELECT * FROM clients ORDER BY name"))
        for client in clients:
            client["stats"] = client_stats(conn, client["id"])
        return clients


def get_client(client_id: int) -> dict | None:
    with db() as conn:
        client = row(conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)))
        if not client:
            return None
        client["stats"] = client_stats(conn, client_id)
        client["orders"] = rows(conn.execute("SELECT * FROM orders WHERE client_id = ? ORDER BY id DESC", (client_id,)))
        client["payments"] = rows(conn.execute("SELECT * FROM payments WHERE client_id = ? ORDER BY id DESC", (client_id,)))
        return client


def client_stats(conn, client_id: int) -> dict:
    paid = rows(conn.execute(
        "SELECT currency, SUM(amount) AS total FROM payments WHERE client_id = ? GROUP BY currency",
        (client_id,),
    ))
    orders = rows(conn.execute(
        "SELECT price_currency AS currency, SUM(price_amount) AS total FROM orders WHERE client_id = ? AND status != 'cancelled' GROUP BY price_currency",
        (client_id,),
    ))
    debt = {}
    for item in orders:
        debt[item["currency"]] = money(item["total"])
    for item in paid:
        debt[item["currency"]] = money(debt.get(item["currency"], 0) - item["total"])
    return {
        "paid": {i["currency"]: money(i["total"]) for i in paid},
        "ordered": {i["currency"]: money(i["total"]) for i in orders},
        "debt": {k: v for k, v in debt.items() if abs(v) > 1e-9},
    }


def upsert_client(name: str, contact: str = "", notes: str = "", client_id: int | None = None) -> dict:
    name = name.strip()
    if not name:
        raise ValueError("Нужно имя клиента")
    with db() as conn:
        if client_id:
            conn.execute(
                "UPDATE clients SET name=?, contact=?, notes=? WHERE id=?",
                (name, contact.strip(), notes.strip(), client_id),
            )
        else:
            existing = row(conn.execute("SELECT * FROM clients WHERE lower(name) = lower(?)", (name,)))
            if existing:
                return existing
            conn.execute(
                "INSERT INTO clients(name, contact, notes, created_at) VALUES (?, ?, ?, ?)",
                (name, contact.strip(), notes.strip(), iso_now()),
            )
            client_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        return row(conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)))


_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}


def _fold_name(value: str) -> str:
    text = (value or "").lower().replace("ё", "е")
    text = "".join(_TRANSLIT.get(ch, ch) for ch in text)
    return "".join(ch for ch in text if ch.isalnum())


def match_client(heard: str | None) -> dict:
    from difflib import SequenceMatcher

    heard = (heard or "").strip()
    clients = list_clients()
    if not heard or not clients:
        return {"heard": heard, "client": None, "score": 0, "confident": False, "candidates": clients[:5]}
    ranked = []
    heard_fold = _fold_name(heard)
    for client in clients:
        name = client["name"]
        score = max(
            SequenceMatcher(None, heard.lower(), name.lower()).ratio(),
            SequenceMatcher(None, heard_fold, _fold_name(name)).ratio(),
        )
        if heard_fold and heard_fold in _fold_name(name):
            score = max(score, 0.86)
        ranked.append((score, client))
    ranked.sort(key=lambda item: item[0], reverse=True)
    best_score, best = ranked[0]
    return {
        "heard": heard,
        "client": best if best_score >= 0.78 else None,
        "score": round(best_score, 3),
        "confident": best_score >= 0.78,
        "candidates": [item[1] for item in ranked[:5]],
    }


def find_or_create_client(name: str | None) -> dict | None:
    if not name or not str(name).strip():
        return None
    return upsert_client(str(name).strip())


def allocation_split(amount: float) -> tuple[float, float, float]:
    settings = get_settings()
    work = money(amount * settings["alloc_work"] / 100)
    life = money(amount * settings["alloc_life"] / 100)
    wants = money(amount - work - life)
    return work, life, wants


def add_payment(data: dict) -> dict:
    amount = money(data.get("amount"))
    if amount <= 0:
        raise ValueError("Сумма оплаты должна быть больше нуля")
    currency = str(data.get("currency") or "USD").upper()
    client = None
    if data.get("client_id"):
        with db() as conn:
            client = row(conn.execute("SELECT * FROM clients WHERE id = ?", (int(data["client_id"]),)))
    elif data.get("client_name"):
        client = find_or_create_client(data.get("client_name"))
    work, life, wants = allocation_split(amount)
    paid_at = data.get("paid_at") or today().isoformat()
    with db() as conn:
        conn.execute(
            """INSERT INTO payments(client_id, order_id, amount, currency, purpose, is_prepay, paid_at, note,
               alloc_work, alloc_life, alloc_wants, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                client["id"] if client else data.get("client_id"),
                data.get("order_id"),
                amount,
                currency,
                (data.get("purpose") or "").strip(),
                1 if data.get("is_prepay") else 0,
                paid_at,
                (data.get("note") or "").strip(),
                work,
                life,
                wants,
                iso_now(),
            ),
        )
        pid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        return payment_view(conn, pid)


def payment_view(conn, payment_id: int) -> dict:
    item = row(conn.execute(
        """SELECT p.*, c.name AS client_name, o.title AS order_title
           FROM payments p
           LEFT JOIN clients c ON c.id = p.client_id
           LEFT JOIN orders o ON o.id = p.order_id
           WHERE p.id = ?""",
        (payment_id,),
    ))
    return item


def update_payment(payment_id: int, data: dict) -> dict:
    amount = money(data.get("amount"))
    if amount <= 0:
        raise ValueError("Сумма оплаты должна быть больше нуля")
    work, life, wants = allocation_split(amount)
    with db() as conn:
        current = row(conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)))
        if not current:
            raise ValueError("Оплата не найдена")
        conn.execute(
            """UPDATE payments SET client_id=?, order_id=?, amount=?, currency=?, purpose=?, is_prepay=?,
               paid_at=?, note=?, alloc_work=?, alloc_life=?, alloc_wants=? WHERE id=?""",
            (
                data.get("client_id", current["client_id"]),
                data.get("order_id", current["order_id"]),
                amount,
                str(data.get("currency") or current["currency"]).upper(),
                (data.get("purpose") if data.get("purpose") is not None else current["purpose"]) or "",
                1 if data.get("is_prepay", current["is_prepay"]) else 0,
                data.get("paid_at") or current["paid_at"],
                (data.get("note") if data.get("note") is not None else current["note"]) or "",
                work, life, wants, payment_id,
            ),
        )
        return payment_view(conn, payment_id)


def delete_payment(payment_id: int, drop_order: bool = False) -> dict:
    with db() as conn:
        payment = row(conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)))
        if not payment:
            raise ValueError("Оплата не найдена")
        order_id = payment["order_id"]
        conn.execute("DELETE FROM payments WHERE id = ?", (payment_id,))
        left = 0
        if order_id:
            left = row(conn.execute(
                "SELECT COUNT(*) AS n FROM payments WHERE order_id = ?",
                (order_id,),
            ))["n"]
    removed_order = False
    if drop_order and order_id and not left:
        delete_order(order_id)
        removed_order = True
    return {"ok": True, "order_id": order_id, "removed_order": removed_order}


def list_payments(limit: int = 100, start: str | None = None, end: str | None = None) -> list[dict]:
    sql = """SELECT p.*, c.name AS client_name, o.title AS order_title
             FROM payments p
             LEFT JOIN clients c ON c.id = p.client_id
             LEFT JOIN orders o ON o.id = p.order_id"""
    params: list = []
    if start and end:
        sql += " WHERE p.paid_at BETWEEN ? AND ?"
        params.extend([start, end])
    sql += " ORDER BY p.id DESC LIMIT ?"
    params.append(limit)
    with db() as conn:
        return rows(conn.execute(sql, params))


def add_expense(data: dict) -> dict:
    amount = money(data.get("amount"))
    if amount <= 0:
        raise ValueError("Сумма траты должна быть больше нуля")
    envelope = data.get("envelope") or "life"
    if envelope not in {"work", "life", "wants"}:
        raise ValueError("Конверт должен быть work, life или wants")
    with db() as conn:
        conn.execute(
            """INSERT INTO expenses(envelope, amount, currency, category, note, spent_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                envelope,
                amount,
                str(data.get("currency") or "USD").upper(),
                (data.get("category") or "").strip(),
                (data.get("note") or "").strip(),
                data.get("spent_at") or today().isoformat(),
                iso_now(),
            ),
        )
        eid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        return row(conn.execute("SELECT * FROM expenses WHERE id = ?", (eid,)))


def update_expense(expense_id: int, data: dict) -> dict:
    amount = money(data.get("amount"))
    if amount <= 0:
        raise ValueError("Сумма траты должна быть больше нуля")
    envelope = data.get("envelope") or "life"
    if envelope not in {"work", "life", "wants"}:
        raise ValueError("Конверт должен быть work, life или wants")
    with db() as conn:
        current = row(conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)))
        if not current:
            raise ValueError("Трата не найдена")
        conn.execute(
            """UPDATE expenses SET envelope=?, amount=?, currency=?, category=?, note=?, spent_at=? WHERE id=?""",
            (
                envelope,
                amount,
                str(data.get("currency") or current["currency"]).upper(),
                (data.get("category") if data.get("category") is not None else current["category"]) or "",
                (data.get("note") if data.get("note") is not None else current["note"]) or "",
                data.get("spent_at") or current["spent_at"],
                expense_id,
            ),
        )
        return row(conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)))


def delete_expense(expense_id: int) -> None:
    with db() as conn:
        conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))


def list_expenses(limit: int = 100, start: str | None = None, end: str | None = None) -> list[dict]:
    sql = "SELECT * FROM expenses"
    params: list = []
    if start and end:
        sql += " WHERE spent_at BETWEEN ? AND ?"
        params.extend([start, end])
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with db() as conn:
        return rows(conn.execute(sql, params))


def _daterange(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def next_work_day(day: date, days_off: set[int]) -> date:
    current = day
    while current.weekday() in days_off:
        current += timedelta(days=1)
    return current


def resolve_start(start_date: str | None, days_off: set[int]) -> date:
    explicit = parse_date(start_date)
    if explicit:
        return explicit
    return next_work_day(today(), days_off)


def is_schedule_day(day: date, start: date, days_off: set[int]) -> bool:
    return day == start or day.weekday() not in days_off


def build_schedule(order: dict) -> list[tuple[str, float]]:
    days_off = set(json.loads(order["days_off"]) if isinstance(order["days_off"], str) else (order.get("days_off") or [6]))
    start = resolve_start(order.get("start_date"), days_off)
    total = money(order.get("quantity_total"))
    quota = money(order.get("daily_quota"))
    spread = quota > 0 and total > quota
    due = parse_date(order.get("due_date") or None) or start
    if due < start:
        due = start
    work_days = [d for d in _daterange(start, due) if is_schedule_day(d, start, days_off)]
    if not work_days:
        work_days = [start]
    if (order.get("same_day") and not spread) or total <= 0:
        qty = total if total > 0 else 1
        return [(work_days[0].isoformat(), qty)]
    if quota <= 0:
        quota = money(total / max(len(work_days), 1)) or total
    explicit_due = parse_date(order.get("due_date") or None)
    plan = []
    left = total
    day = start
    guard = 0
    while left > 0 and guard < 400:
        guard += 1
        if is_schedule_day(day, start, days_off):
            last_allowed = explicit_due is not None and day >= explicit_due
            take = left if last_allowed else min(quota, left)
            plan.append((day.isoformat(), take))
            left = money(left - take)
            if last_allowed:
                break
        day += timedelta(days=1)
    return plan


def refresh_order_schedule(conn, order_id: int) -> None:
    order = row(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)))
    existing = {r["day"]: r for r in rows(conn.execute("SELECT * FROM order_days WHERE order_id = ?", (order_id,)))}
    plan = build_schedule(order)
    keep = set()
    for day, qty in plan:
        keep.add(day)
        if day in existing:
            conn.execute(
                "UPDATE order_days SET planned_qty = ? WHERE order_id = ? AND day = ?",
                (qty, order_id, day),
            )
        else:
            conn.execute(
                "INSERT INTO order_days(order_id, day, planned_qty, done_qty) VALUES (?, ?, ?, 0)",
                (order_id, day, qty),
            )
    for day, item in existing.items():
        if day not in keep and money(item["done_qty"]) == 0:
            conn.execute("DELETE FROM order_days WHERE id = ?", (item["id"],))


def add_order(data: dict) -> dict:
    title = (data.get("title") or "").strip()
    if not title:
        raise ValueError("Нужно название заказа")
    client = None
    if data.get("client_id"):
        with db() as conn:
            client = row(conn.execute("SELECT * FROM clients WHERE id = ?", (int(data["client_id"]),)))
    elif data.get("client_name"):
        client = find_or_create_client(data.get("client_name"))
    settings = get_settings()
    days_off = data.get("days_off")
    if days_off is None:
        days_off = settings["days_off"]
    days_off_set = set(days_off or [6])
    start_day = resolve_start(data.get("start_date"), days_off_set)
    start = start_day.isoformat()
    qty = money(data.get("quantity_total"))
    quota = money(data.get("daily_quota"))
    same_day = 1 if data.get("same_day", True) else 0
    if quota > 0 and qty > quota:
        same_day = 0
    due = data.get("due_date") or start
    if not data.get("due_date") and not same_day and qty > 0 and quota > 0:
        need = int((qty + quota - 1) // quota)
        cursor = parse_date(start) or today()
        counted = 0
        while counted < need:
            if is_schedule_day(cursor, start_day, days_off_set):
                counted += 1
                due = cursor.isoformat()
            cursor += timedelta(days=1)
    with db() as conn:
        conn.execute(
            """INSERT INTO orders(client_id, category_id, title, details, work_type, price_amount, price_currency,
               quantity_total, quantity_done, daily_quota, unit, start_date, due_date, same_day, days_off, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, 'open', ?)""",
            (
                client["id"] if client else data.get("client_id"),
                data.get("category_id"),
                title,
                (data.get("details") or "").strip(),
                data.get("work_type") or "custom",
                money(data.get("price_amount")),
                str(data.get("price_currency") or data.get("currency") or "USD").upper(),
                money(data.get("quantity_total")),
                money(data.get("daily_quota")),
                (data.get("unit") or "").strip(),
                start,
                due,
                same_day,
                json.dumps(days_off),
                iso_now(),
            ),
        )
        oid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        refresh_order_schedule(conn, oid)
        recompute_carry(conn, oid)
        if data.get("payment_id"):
            conn.execute("UPDATE payments SET order_id = ? WHERE id = ?", (oid, int(data["payment_id"])))
        return order_view(conn, oid)


def order_view(conn, order_id: int) -> dict:
    order = row(conn.execute(
        """SELECT o.*, c.name AS client_name, cat.name AS category_name
           FROM orders o
           LEFT JOIN clients c ON c.id = o.client_id
           LEFT JOIN categories cat ON cat.id = o.category_id
           WHERE o.id = ?""",
        (order_id,),
    ))
    if not order:
        return None
    order["days"] = [_with_effective_plan(item) for item in rows(conn.execute(
        "SELECT * FROM order_days WHERE order_id = ? ORDER BY day",
        (order_id,),
    ))]
    paid = row(conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM payments WHERE order_id = ?",
        (order_id,),
    ))
    order["paid_amount"] = money(paid["total"])
    order["debt_amount"] = money(order["price_amount"] - order["paid_amount"])
    order["days_off"] = json.loads(order["days_off"] or "[6]")
    return order


def get_order(order_id: int) -> dict | None:
    with db() as conn:
        recompute_carry(conn, order_id)
        return order_view(conn, order_id)


def list_orders(status: str | None = None) -> list[dict]:
    with db() as conn:
        sync_carry(conn)
        if status:
            items = rows(conn.execute("SELECT id FROM orders WHERE status = ? ORDER BY id DESC", (status,)))
        else:
            items = rows(conn.execute("SELECT id FROM orders ORDER BY id DESC"))
        return [order_view(conn, item["id"]) for item in items]


def mark_progress(order_id: int, day: str | None = None, done_qty: float | None = None, note: str = "") -> dict:
    day = day or today().isoformat()
    with db() as conn:
        order = row(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)))
        if not order:
            raise ValueError("Заказ не найден")
        item = row(conn.execute("SELECT * FROM order_days WHERE order_id = ? AND day = ?", (order_id, day)))
        if not item:
            planned = money(order["daily_quota"] or order["quantity_total"] or 1)
            conn.execute(
                "INSERT INTO order_days(order_id, day, planned_qty, done_qty, note) VALUES (?, ?, ?, 0, '')",
                (order_id, day, planned),
            )
            item = row(conn.execute("SELECT * FROM order_days WHERE order_id = ? AND day = ?", (order_id, day)))
        planned = money(item["planned_qty"]) + money(item.get("carried_in"))
        qty = money(planned if done_qty is None else done_qty)
        conn.execute(
            "UPDATE order_days SET done_qty = ?, note = ? WHERE id = ?",
            (qty, note, item["id"]),
        )
        total_done = row(conn.execute(
            "SELECT COALESCE(SUM(done_qty), 0) AS total FROM order_days WHERE order_id = ?",
            (order_id,),
        ))["total"]
        status = order["status"]
        if order["quantity_total"] and total_done >= order["quantity_total"]:
            status = "done"
        elif total_done > 0:
            status = "in_progress"
        conn.execute(
            "UPDATE orders SET quantity_done = ?, status = ? WHERE id = ?",
            (money(total_done), status, order_id),
        )
        recompute_carry(conn, order_id)
        return order_view(conn, order_id)


def update_order(order_id: int, data: dict) -> dict:
    with db() as conn:
        current = row(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)))
        if not current:
            raise ValueError("Заказ не найден")
        title = (data.get("title") or current["title"]).strip()
        qty = money(data.get("quantity_total", current["quantity_total"]))
        quota = money(data.get("daily_quota", current["daily_quota"]))
        same_day = 0 if quota > 0 and qty > quota else int(data.get("same_day", current["same_day"]))
        days_off = data.get("days_off")
        if days_off is None:
            days_off = json.loads(current["days_off"] or "[6]")
        start = data.get("start_date") or current["start_date"]
        due = data.get("due_date") or current["due_date"]
        if "due_date" not in data and not same_day and qty > 0 and quota > 0:
            need = int((qty + quota - 1) // quota)
            start_day = parse_date(start) or today()
            cursor = start_day
            counted = 0
            days_off_set = set(days_off or [6])
            while counted < need:
                if is_schedule_day(cursor, start_day, days_off_set):
                    counted += 1
                    due = cursor.isoformat()
                cursor += timedelta(days=1)
        conn.execute(
            """UPDATE orders SET client_id=?, category_id=?, title=?, details=?, price_amount=?, price_currency=?,
               quantity_total=?, daily_quota=?, unit=?, start_date=?, due_date=?, same_day=?, days_off=? WHERE id=?""",
            (
                data.get("client_id", current["client_id"]),
                data.get("category_id", current["category_id"]),
                title,
                data.get("details") if data.get("details") is not None else current["details"],
                money(data.get("price_amount", current["price_amount"])),
                str(data.get("price_currency") or current["price_currency"]).upper(),
                qty,
                quota,
                data.get("unit") if data.get("unit") is not None else current["unit"],
                start,
                due,
                same_day,
                json.dumps(days_off),
                order_id,
            ),
        )
        refresh_order_schedule(conn, order_id)
        recompute_carry(conn, order_id)
        return order_view(conn, order_id)


def delete_order(order_id: int) -> None:
    with db() as conn:
        conn.execute("UPDATE payments SET order_id = NULL WHERE order_id = ?", (order_id,))
        conn.execute("DELETE FROM orders WHERE id = ?", (order_id,))


def set_order_status(order_id: int, status: str) -> dict:
    with db() as conn:
        conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
        return order_view(conn, order_id)


def _with_effective_plan(item: dict) -> dict:
    item = dict(item)
    item["base_planned"] = money(item.get("planned_qty"))
    item["carried_in"] = money(item.get("carried_in"))
    item["planned_qty"] = money(item["base_planned"] + item["carried_in"])
    return item


def sync_carry(conn) -> None:
    for item in rows(conn.execute("SELECT id FROM orders WHERE status != 'cancelled'")):
        recompute_carry(conn, item["id"])


def recompute_carry(conn, order_id: int) -> None:
    order = row(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)))
    if not order or order["status"] == "cancelled":
        return
    cols = {item[1] for item in conn.execute("PRAGMA table_info(order_days)").fetchall()}
    if "carried_in" not in cols:
        return
    days_off = set(json.loads(order["days_off"] or "[6]"))
    existing = {
        item["day"]: item
        for item in rows(conn.execute("SELECT * FROM order_days WHERE order_id = ?", (order_id,)))
    }
    if not existing:
        return
    start = parse_date(order.get("start_date")) or parse_date(min(existing))
    horizon = max(parse_date(max(existing)), today())
    carry = 0.0
    day = start
    guard = 0
    while guard < 500:
        guard += 1
        iso = day.isoformat()
        if is_schedule_day(day, start, days_off) or iso in existing:
            item = existing.get(iso)
            if item is None and carry > 1e-9:
                conn.execute(
                    """INSERT INTO order_days(order_id, day, planned_qty, done_qty, carried_in, note)
                       VALUES (?, ?, 0, 0, 0, '')""",
                    (order_id, iso),
                )
                item = row(conn.execute(
                    "SELECT * FROM order_days WHERE order_id = ? AND day = ?",
                    (order_id, iso),
                ))
                existing[iso] = item
            if item is not None:
                base = money(item["planned_qty"])
                applied = carry
                if base + applied < 0:
                    applied = -base
                conn.execute(
                    "UPDATE order_days SET carried_in = ? WHERE id = ?",
                    (money(applied), item["id"]),
                )
                effective = money(base + applied)
                done = money(item["done_qty"])
                if day < today() or done > 0:
                    carry = money(effective - done)
                else:
                    carry = 0
            elif day > horizon and carry <= 1e-9:
                break
        day += timedelta(days=1)
        if day > horizon and carry <= 1e-9:
            break
    for item in rows(conn.execute("SELECT * FROM order_days WHERE order_id = ?", (order_id,))):
        if money(item["planned_qty"]) == 0 and money(item["done_qty"]) == 0 and money(item["carried_in"]) == 0:
            conn.execute("DELETE FROM order_days WHERE id = ?", (item["id"],))


def calendar_range(start: str, end: str) -> list[dict]:
    with db() as conn:
        sync_carry(conn)
        items = rows(conn.execute(
            """SELECT d.*, o.title, o.unit, o.status, o.work_type, c.name AS client_name
               FROM order_days d
               JOIN orders o ON o.id = d.order_id
               LEFT JOIN clients c ON c.id = o.client_id
               WHERE d.day BETWEEN ? AND ? AND o.status != 'cancelled'
               ORDER BY d.day, o.id""",
            (start, end),
        ))
        return [_with_effective_plan(item) for item in items]


def today_tasks(day: str | None = None) -> list[dict]:
    day = day or today().isoformat()
    return calendar_range(day, day)


def balances() -> dict:
    with db() as conn:
        income = rows(conn.execute(
            """SELECT currency,
                      SUM(alloc_work) AS work,
                      SUM(alloc_life) AS life,
                      SUM(alloc_wants) AS wants,
                      SUM(amount) AS total
               FROM payments GROUP BY currency"""
        ))
        expenses = rows(conn.execute(
            """SELECT currency, envelope, SUM(amount) AS total
               FROM expenses GROUP BY currency, envelope"""
        ))
    result = {}
    for item in income:
        result[item["currency"]] = {
            "income": money(item["total"]),
            "work": money(item["work"]),
            "life": money(item["life"]),
            "wants": money(item["wants"]),
        }
    for item in expenses:
        bucket = result.setdefault(item["currency"], {"income": 0, "work": 0, "life": 0, "wants": 0})
        bucket[item["envelope"]] = money(bucket.get(item["envelope"], 0) - item["total"])
    return result


def dashboard() -> dict:
    day = today().isoformat()
    tasks = today_tasks(day)
    open_orders = [o for o in list_orders() if o["status"] in {"open", "in_progress"}]
    debts = []
    for order in open_orders:
        if order["debt_amount"] > 0:
            debts.append({
                "order_id": order["id"],
                "title": order["title"],
                "client_name": order["client_name"],
                "debt": order["debt_amount"],
                "currency": order["price_currency"],
            })
    with db() as conn:
        day_income = rows(conn.execute(
            "SELECT currency, SUM(amount) AS total FROM payments WHERE paid_at = ? GROUP BY currency",
            (day,),
        ))
        day_expense = rows(conn.execute(
            "SELECT currency, SUM(amount) AS total FROM expenses WHERE spent_at = ? GROUP BY currency",
            (day,),
        ))
    return {
        "today": day,
        "tasks": tasks,
        "balances": balances(),
        "open_orders": open_orders,
        "debts": debts,
        "day_income": {i["currency"]: money(i["total"]) for i in day_income},
        "day_expense": {i["currency"]: money(i["total"]) for i in day_expense},
        "settings": get_settings(),
    }


def apply_ai_draft(payload: dict) -> dict:
    created = {"payments": [], "orders": [], "expenses": [], "progress": [], "clients": []}
    client = None
    if payload.get("client_id"):
        with db() as conn:
            client = row(conn.execute("SELECT * FROM clients WHERE id = ?", (int(payload["client_id"]),)))
    elif payload.get("client_name") and (
        not list_clients() or (payload.get("client_match") or {}).get("confident")
    ):
        client = find_or_create_client(payload["client_name"])
    if client:
        created["clients"].append(client)
    payment = payload.get("payment")
    order = payload.get("order")
    expense = payload.get("expense")
    progress = payload.get("progress")
    order_obj = None
    if order:
        if client:
            order["client_id"] = client["id"]
        if order.get("category_name") and not order.get("category_id"):
            with db() as conn:
                found = row(conn.execute(
                    "SELECT id FROM categories WHERE lower(name) = lower(?) LIMIT 1",
                    (order["category_name"],),
                ))
                if found:
                    order["category_id"] = found["id"]
        order_obj = add_order(order)
        created["orders"].append(order_obj)
    if payment:
        if client:
            payment["client_id"] = client["id"]
        if order_obj:
            payment["order_id"] = order_obj["id"]
        created["payments"].append(add_payment(payment))
    if expense:
        created["expenses"].append(add_expense(expense))
    if progress:
        order_id = progress.get("order_id") or (order_obj["id"] if order_obj else None)
        if not order_id and progress.get("order_title"):
            with db() as conn:
                found = row(conn.execute(
                    "SELECT id FROM orders WHERE title LIKE ? ORDER BY id DESC LIMIT 1",
                    (f"%{progress['order_title']}%",),
                ))
                order_id = found["id"] if found else None
        if order_id:
            created["progress"].append(mark_progress(order_id, progress.get("day"), progress.get("done_qty"), progress.get("note") or ""))
    return created
