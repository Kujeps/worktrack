from datetime import date, timedelta

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.auth import require_admin
from app.config import WEB_DIR
from app.db import get_settings, set_setting
from app.services.ai import parse_user_input, usage_stats
from app.services.export import build_workbook
from app.services.ledger import (
    add_category,
    add_currency,
    add_expense,
    add_order,
    add_payment,
    apply_ai_draft,
    calendar_range,
    dashboard,
    delete_expense,
    delete_order,
    delete_payment,
    get_client,
    get_order,
    list_categories,
    list_clients,
    list_currencies,
    list_expenses,
    list_orders,
    list_payments,
    mark_progress,
    set_order_status,
    update_expense,
    update_order,
    update_payment,
    upsert_client,
)
from app.timeutil import today

app = FastAPI(title="WorkFinTrack")
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


class ClientIn(BaseModel):
    name: str
    contact: str = ""
    notes: str = ""
    id: int | None = None


class PaymentIn(BaseModel):
    amount: float
    currency: str = "USD"
    client_id: int | None = None
    client_name: str | None = None
    order_id: int | None = None
    purpose: str = ""
    is_prepay: bool = False
    paid_at: str | None = None
    note: str = ""


class ExpenseIn(BaseModel):
    envelope: str = "life"
    amount: float
    currency: str = "RUB"
    category: str = ""
    note: str = ""
    spent_at: str | None = None


class OrderIn(BaseModel):
    title: str
    client_id: int | None = None
    client_name: str | None = None
    category_id: int | None = None
    details: str = ""
    work_type: str = "custom"
    price_amount: float = 0
    price_currency: str = "USD"
    quantity_total: float = 0
    daily_quota: float = 0
    unit: str = ""
    start_date: str | None = None
    due_date: str | None = None
    same_day: bool = True
    days_off: list[int] = Field(default_factory=lambda: [6])
    payment_id: int | None = None


class ProgressIn(BaseModel):
    day: str | None = None
    done_qty: float | None = None
    note: str = ""


class CurrencyIn(BaseModel):
    code: str
    name: str = ""
    symbol: str = ""
    decimals: int = 2


class CategoryIn(BaseModel):
    name: str
    kind: str = "income"
    parent_id: int | None = None


class SettingsIn(BaseModel):
    alloc_work: int | None = None
    alloc_life: int | None = None
    alloc_wants: int | None = None
    reminder_morning: str | None = None
    work_start: str | None = None
    reminder_before_min: int | None = None
    reminder_evening: str | None = None
    days_off: list[int] | None = None
    ai_model: str | None = None


class TextIn(BaseModel):
    text: str


@app.get("/")
async def index():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/dashboard")
async def api_dashboard(_=Depends(require_admin)):
    return dashboard()


@app.get("/api/meta")
async def api_meta(_=Depends(require_admin)):
    return {
        "currencies": list_currencies(),
        "categories": list_categories(),
        "clients": list_clients(),
        "settings": get_settings(),
        "today": today().isoformat(),
    }


@app.get("/api/clients")
async def api_clients(_=Depends(require_admin)):
    return list_clients()


@app.get("/api/clients/{client_id}")
async def api_client(client_id: int, _=Depends(require_admin)):
    item = get_client(client_id)
    if not item:
        raise HTTPException(404, "Клиент не найден")
    return item


@app.post("/api/clients")
async def api_save_client(payload: ClientIn, _=Depends(require_admin)):
    return upsert_client(payload.name, payload.contact, payload.notes, payload.id)


@app.get("/api/payments")
async def api_payments(_=Depends(require_admin)):
    return list_payments()


@app.post("/api/payments")
async def api_add_payment(payload: PaymentIn, _=Depends(require_admin)):
    try:
        return add_payment(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/payments/{payment_id}")
async def api_update_payment(payment_id: int, payload: PaymentIn, _=Depends(require_admin)):
    try:
        return update_payment(payment_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.delete("/api/payments/{payment_id}")
async def api_delete_payment(payment_id: int, drop_order: bool = False, _=Depends(require_admin)):
    try:
        return delete_payment(payment_id, drop_order)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/expenses")
async def api_expenses(_=Depends(require_admin)):
    return list_expenses()


@app.post("/api/expenses")
async def api_add_expense(payload: ExpenseIn, _=Depends(require_admin)):
    try:
        return add_expense(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/expenses/{expense_id}")
async def api_update_expense(expense_id: int, payload: ExpenseIn, _=Depends(require_admin)):
    try:
        return update_expense(expense_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.delete("/api/expenses/{expense_id}")
async def api_delete_expense(expense_id: int, _=Depends(require_admin)):
    delete_expense(expense_id)
    return {"ok": True}


@app.get("/api/orders")
async def api_orders(_=Depends(require_admin)):
    return list_orders()


@app.get("/api/orders/{order_id}")
async def api_order(order_id: int, _=Depends(require_admin)):
    item = get_order(order_id)
    if not item:
        raise HTTPException(404, "Заказ не найден")
    return item


@app.post("/api/orders")
async def api_add_order(payload: OrderIn, _=Depends(require_admin)):
    try:
        return add_order(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/orders/{order_id}")
async def api_update_order(order_id: int, payload: OrderIn, _=Depends(require_admin)):
    try:
        return update_order(order_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.delete("/api/orders/{order_id}")
async def api_delete_order(order_id: int, _=Depends(require_admin)):
    delete_order(order_id)
    return {"ok": True}


@app.post("/api/orders/{order_id}/progress")
async def api_progress(order_id: int, payload: ProgressIn, _=Depends(require_admin)):
    try:
        return mark_progress(order_id, payload.day, payload.done_qty, payload.note)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/orders/{order_id}/status")
async def api_status(order_id: int, payload: dict, _=Depends(require_admin)):
    return set_order_status(order_id, payload.get("status") or "open")


@app.get("/api/calendar")
async def api_calendar(start: str | None = None, end: str | None = None, _=Depends(require_admin)):
    start_day = date.fromisoformat(start) if start else today().replace(day=1)
    end_day = date.fromisoformat(end) if end else (start_day + timedelta(days=40))
    start_iso = start_day.isoformat()
    end_iso = end_day.isoformat()
    return {
        "tasks": calendar_range(start_iso, end_iso),
        "payments": list_payments(300, start_iso, end_iso),
        "expenses": list_expenses(300, start_iso, end_iso),
    }


@app.post("/api/currencies")
async def api_currency(payload: CurrencyIn, _=Depends(require_admin)):
    return add_currency(payload.code, payload.name, payload.symbol, payload.decimals)


@app.post("/api/categories")
async def api_category(payload: CategoryIn, _=Depends(require_admin)):
    return add_category(payload.name, payload.kind, payload.parent_id)


@app.get("/api/settings")
async def api_get_settings(_=Depends(require_admin)):
    data = get_settings()
    data["ai"] = usage_stats()
    return data


@app.post("/api/settings")
async def api_save_settings(payload: SettingsIn, _=Depends(require_admin)):
    data = payload.model_dump(exclude_none=True)
    if {"alloc_work", "alloc_life", "alloc_wants"} & data.keys():
        current = get_settings()
        work = data.get("alloc_work", current["alloc_work"])
        life = data.get("alloc_life", current["alloc_life"])
        wants = data.get("alloc_wants", current["alloc_wants"])
        if work + life + wants != 100:
            raise HTTPException(400, "Доли должны давать 100%")
    import json
    for key, value in data.items():
        if key == "days_off":
            set_setting(key, json.dumps(value))
        else:
            set_setting(key, str(value))
    data = get_settings()
    data["ai"] = usage_stats()
    return data


@app.get("/api/ai/usage")
async def api_ai_usage(_=Depends(require_admin)):
    return usage_stats()


def _audio_format(filename: str | None, content_type: str | None) -> str:
    raw = f"{filename or ''} {content_type or ''}".lower()
    if "wav" in raw:
        return "wav"
    if "mp3" in raw or "mpeg" in raw:
        return "mp3"
    if "mp4" in raw or "m4a" in raw or "aac" in raw:
        return "m4a"
    if "ogg" in raw or "webm" in raw:
        return "ogg"
    return "ogg"


@app.post("/api/ai/parse")
async def api_ai_parse(payload: TextIn, _=Depends(require_admin)):
    try:
        return await parse_user_input(text=payload.text)
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/ai/voice")
async def api_ai_voice(file: UploadFile = File(...), _=Depends(require_admin)):
    data = await file.read()
    if not data:
        raise HTTPException(400, "Пустая запись")
    if len(data) > 8_000_000:
        raise HTTPException(400, "Голосовое слишком длинное")
    try:
        return await parse_user_input(
            audio_bytes=data,
            audio_format=_audio_format(file.filename, file.content_type),
        )
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/ai/apply")
async def api_ai_apply(payload: dict, _=Depends(require_admin)):
    try:
        return apply_ai_draft(payload)
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/export")
async def api_export(_=Depends(require_admin)):
    buf, filename = build_workbook()
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
