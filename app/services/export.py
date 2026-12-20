from io import BytesIO

from openpyxl import Workbook

from app.config import DATA_DIR
from app.db import db, rows
from app.services.ledger import balances, list_clients, list_orders
from app.timeutil import now


def _sheet(wb: Workbook, title: str, headers: list[str], data: list[list], first: bool = False):
    ws = wb.active if first else wb.create_sheet(title)
    ws.title = title
    ws.append(headers)
    for line in data:
        ws.append(line)
    for col in ws.columns:
        width = min(42, max(len(str(cell.value or "")) for cell in col) + 2)
        ws.column_dimensions[col[0].column_letter].width = max(12, width)


def build_workbook() -> tuple[BytesIO, str]:
    wb = Workbook()
    with db() as conn:
        payments = rows(conn.execute(
            """SELECT p.*, c.name AS client_name, o.title AS order_title
               FROM payments p
               LEFT JOIN clients c ON c.id = p.client_id
               LEFT JOIN orders o ON o.id = p.order_id
               ORDER BY p.id"""
        ))
        expenses = rows(conn.execute("SELECT * FROM expenses ORDER BY id"))
        usage = rows(conn.execute("SELECT * FROM ai_usage ORDER BY id"))
    _sheet(
        wb, "Оплаты",
        ["id", "дата", "клиент", "заказ", "сумма", "валюта", "зачем", "предоплата", "работа", "жизнь", "хотелки", "заметка"],
        [[p["id"], p["paid_at"], p["client_name"], p["order_title"], p["amount"], p["currency"], p["purpose"],
          "да" if p["is_prepay"] else "нет", p["alloc_work"], p["alloc_life"], p["alloc_wants"], p["note"]] for p in payments],
        first=True,
    )
    _sheet(wb, "Траты",
           ["id", "дата", "конверт", "сумма", "валюта", "категория", "заметка"],
           [[e["id"], e["spent_at"], e["envelope"], e["amount"], e["currency"], e["category"], e["note"]] for e in expenses])
    orders = list_orders()
    _sheet(wb, "Заказы",
           ["id", "клиент", "название", "тип", "цена", "валюта", "оплачено", "долг", "план", "сделано", "статус", "старт", "срок"],
           [[o["id"], o["client_name"], o["title"], o["work_type"], o["price_amount"], o["price_currency"],
             o["paid_amount"], o["debt_amount"], o["quantity_total"], o["quantity_done"], o["status"],
             o["start_date"], o["due_date"]] for o in orders])
    clients = list_clients()
    _sheet(wb, "Клиенты",
           ["id", "имя", "контакт", "заметки"],
           [[c["id"], c["name"], c["contact"], c["notes"]] for c in clients])
    bals = balances()
    _sheet(wb, "Балансы",
           ["валюта", "доход", "работа", "жизнь", "хотелки"],
           [[code, v["income"], v["work"], v["life"], v["wants"]] for code, v in bals.items()])
    _sheet(wb, "ИИ",
           ["id", "дата", "модель", "зачем", "prompt", "completion", "стоимость USD", "ок"],
           [[u["id"], u["created_at"], u["model"], u["purpose"], u["prompt_tokens"], u["completion_tokens"], u["cost_usd"], u["ok"]] for u in usage])
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"workfin-{now().strftime('%Y%m%d-%H%M')}.xlsx"
    (DATA_DIR / "exports" / filename).write_bytes(buf.getvalue())
    buf.seek(0)
    return buf, filename
