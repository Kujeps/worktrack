import uuid
from io import BytesIO

from aiogram import Bot, Dispatcher, F
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from app.config import ADMIN_ID, BOT_TOKEN, TELEGRAM_PROXY, WEBAPP_URL
from app.db import get_draft, pop_draft, save_draft
from app.services.ai import parse_user_input
from app.services.ledger import apply_ai_draft, build_schedule, dashboard, list_clients, match_client
from app.services.reminders import due_reminders, mark_reminder_sent, render_reminder

def _make_bot() -> Bot | None:
    if not BOT_TOKEN:
        return None
    session = AiohttpSession(proxy=TELEGRAM_PROXY) if TELEGRAM_PROXY else AiohttpSession()
    return Bot(BOT_TOKEN, session=session)


bot = _make_bot()
dp = Dispatcher()


def is_admin(user_id: int | None) -> bool:
    return bool(user_id) and int(user_id) == int(ADMIN_ID)


def main_keyboard() -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="Сегодня"), KeyboardButton(text="Баланс")],
        [KeyboardButton(text="Итоги дня")],
    ]
    if WEBAPP_URL:
        rows.insert(0, [KeyboardButton(text="Открыть учёт", web_app=WebAppInfo(url=WEBAPP_URL))])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


pending_edit: dict[int, str] = {}


def draft_keyboard(draft_id: str, parsed: dict | None = None) -> InlineKeyboardMarkup:
    rows = [[
        InlineKeyboardButton(text="Записать", callback_data=f"ok:{draft_id}"),
        InlineKeyboardButton(text="Исправить", callback_data=f"ed:{draft_id}"),
    ]]
    match = (parsed or {}).get("client_match") or {}
    if parsed and parsed.get("heard_client_name") and not match.get("confident"):
        for client in match.get("candidates") or []:
            rows.append([InlineKeyboardButton(
                text=f"Клиент: {client['name']}",
                callback_data=f"cl:{draft_id}:{client['id']}",
            )])
    rows.append([InlineKeyboardButton(text="Отмена", callback_data=f"no:{draft_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def format_dashboard() -> str:
    data = dashboard()
    lines = [f"Сегодня {data['today']}"]
    if data["tasks"]:
        lines.append("Работы:")
        for task in data["tasks"]:
            lines.append(
                f"• {task['title']}: {float(task['done_qty']):g}/{float(task['planned_qty']):g} {task['unit'] or ''}".rstrip()
            )
    else:
        lines.append("Работ на сегодня нет.")
    if data["balances"]:
        lines.append("Конверты:")
        for code, item in data["balances"].items():
            lines.append(
                f"• {code}: работа {item['work']:g}, жизнь {item['life']:g}, хотелки {item['wants']:g}"
            )
    return "\n".join(lines)


def format_draft(parsed: dict) -> str:
    usage = parsed.get("_usage") or {}
    lines = [parsed.get("summary") or "Черновик записи", ""]
    if parsed.get("transcript"):
        lines.append(f"Услышал: {parsed['transcript']}")
        lines.append("")
    if parsed.get("client_name"):
        lines.append(f"Клиент: {parsed['client_name']}")
        heard = parsed.get("heard_client_name")
        if heard and heard != parsed.get("client_name"):
            lines.append(f"Услышал имя: {heard}")
        elif heard and not (parsed.get("client_match") or {}).get("confident") and list_clients():
            lines.append("Точного клиента не нашёл. Выберите из списка или исправьте текст.")
    payment = parsed.get("payment")
    if payment:
        lines.append(
            f"Оплата: {payment.get('amount')} {payment.get('currency')} — {payment.get('purpose') or 'без описания'}"
        )
        if payment.get("is_prepay"):
            lines.append("Это предоплата.")
    order = parsed.get("order")
    if order:
        lines.append(f"Заказ: {order.get('title')}")
        if order.get("details"):
            lines.append(order["details"])
        if order.get("price_amount"):
            lines.append(f"Цена работы: {order.get('price_amount')} {order.get('price_currency') or ''}".rstrip())
        else:
            lines.append("Цена работы не указана.")
        if order.get("start_date"):
            lines.append(f"Старт: {order.get('start_date')}")
        if order.get("quantity_total"):
            lines.append(
                f"Объём: {order.get('quantity_total')} {order.get('unit') or ''}, в день {order.get('daily_quota') or '—'}".rstrip()
            )
        elif order.get("daily_quota"):
            lines.append(f"В день: {order.get('daily_quota')} {order.get('unit') or ''}. Общий объём не указан.".rstrip())
        if order.get("quantity_total") and order.get("daily_quota") and float(order["quantity_total"]) > float(order["daily_quota"]):
            plan = build_schedule(order)
            lines.append("Распределение по дням:")
            for day, qty in plan:
                lines.append(f"• {day}: {qty:g} {order.get('unit') or ''}".rstrip())
    expense = parsed.get("expense")
    if expense:
        lines.append(
            f"Трата ({expense.get('envelope')}): {expense.get('amount')} {expense.get('currency')} — {expense.get('category') or expense.get('note') or ''}"
        )
    progress = parsed.get("progress")
    if progress:
        lines.append(f"Прогресс: {progress.get('done_qty')} по заказу {progress.get('order_title') or progress.get('order_id')}")
    if usage:
        lines.append("")
        lines.append(f"ИИ: ${usage.get('cost_usd', 0):.6f}")
    lines.append("")
    lines.append("Записать это в базу?")
    return "\n".join(lines)


async def deny(message: Message) -> None:
    await message.answer("Этот бот личный.")


@dp.message(CommandStart())
async def start(message: Message):
    if not is_admin(message.from_user.id if message.from_user else None):
        return await deny(message)
    text = (
        "Личный учёт работы и финансов.\n"
        "Можно открыть мини-приложение, написать текстом или прислать голосовое.\n"
        "Примеры: «Вася скинул 100 USDT за инвайт», «потратил 1500 рублей на еду»."
    )
    if not WEBAPP_URL:
        text += "\n\nМини-приложение появится после того, как в настройках будет HTTPS-адрес WEBAPP_URL."
    await message.answer(text, reply_markup=main_keyboard())


@dp.message(Command("today"))
@dp.message(F.text == "Сегодня")
async def today_cmd(message: Message):
    if not is_admin(message.from_user.id if message.from_user else None):
        return await deny(message)
    await message.answer(format_dashboard())


@dp.message(Command("balance"))
@dp.message(F.text == "Баланс")
async def balance_cmd(message: Message):
    if not is_admin(message.from_user.id if message.from_user else None):
        return await deny(message)
    data = dashboard()
    if not data["balances"]:
        return await message.answer("Пока пусто.")
    lines = ["Баланс конвертов:"]
    for code, item in data["balances"].items():
        lines.append(f"{code}: работа {item['work']:g}, жизнь {item['life']:g}, хотелки {item['wants']:g}")
    await message.answer("\n".join(lines))


@dp.message(F.text == "Итоги дня")
async def evening_cmd(message: Message):
    if not is_admin(message.from_user.id if message.from_user else None):
        return await deny(message)
    await message.answer(render_reminder("evening"))


async def handle_ai(message: Message, text: str = "", audio: bytes | None = None, replace_draft_id: str | None = None):
    wait = await message.answer("Разбираю…")
    try:
        parsed = await parse_user_input(text=text, audio_bytes=audio, audio_format="ogg")
    except Exception as exc:
        return await wait.edit_text(f"Не получилось разобрать: {exc}")
    draft_id = replace_draft_id or uuid.uuid4().hex[:10]
    if replace_draft_id:
        pop_draft(replace_draft_id)
    save_draft(draft_id, parsed)
    await wait.edit_text(format_draft(parsed), reply_markup=draft_keyboard(draft_id, parsed))


@dp.message(F.voice)
async def voice_msg(message: Message):
    if not is_admin(message.from_user.id if message.from_user else None):
        return await deny(message)
    file = await bot.get_file(message.voice.file_id)
    buf = BytesIO()
    await bot.download_file(file.file_path, buf)
    await handle_ai(message, audio=buf.getvalue())


@dp.message(F.text)
async def text_msg(message: Message):
    if not is_admin(message.from_user.id if message.from_user else None):
        return await deny(message)
    text = (message.text or "").strip()
    if text.startswith("/"):
        return
    user_id = message.from_user.id if message.from_user else 0
    if user_id in pending_edit:
        draft_id = pending_edit.pop(user_id)
        await handle_ai(message, text=text, replace_draft_id=draft_id)
        return
    await handle_ai(message, text=text)


@dp.callback_query(F.data.startswith("ok:"))
async def confirm_draft(call: CallbackQuery):
    if not is_admin(call.from_user.id if call.from_user else None):
        return await call.answer("Нет доступа", show_alert=True)
    draft_id = call.data.split(":", 1)[1]
    payload = pop_draft(draft_id)
    if not payload:
        return await call.answer("Черновик уже недействителен", show_alert=True)
    try:
        apply_ai_draft(payload)
    except Exception as exc:
        return await call.message.edit_text(f"Не записал: {exc}")
    await call.message.edit_text("Записал.\n\n" + format_dashboard())
    await call.answer()


@dp.callback_query(F.data.startswith("ed:"))
async def edit_draft(call: CallbackQuery):
    if not is_admin(call.from_user.id if call.from_user else None):
        return await call.answer("Нет доступа", show_alert=True)
    draft_id = call.data.split(":", 1)[1]
    payload = get_draft(draft_id)
    if not payload:
        return await call.answer("Черновик уже недействителен", show_alert=True)
    pending_edit[call.from_user.id] = draft_id
    heard = payload.get("transcript") or ""
    await call.message.answer(
        "Пришлите исправленный текст целиком.\n\nСейчас я услышал:\n" + (heard or "пусто")
    )
    await call.answer()


@dp.callback_query(F.data.startswith("cl:"))
async def pick_client(call: CallbackQuery):
    if not is_admin(call.from_user.id if call.from_user else None):
        return await call.answer("Нет доступа", show_alert=True)
    _, draft_id, client_id = call.data.split(":")
    payload = get_draft(draft_id)
    if not payload:
        return await call.answer("Черновик уже недействителен", show_alert=True)
    client = next((item for item in list_clients() if str(item["id"]) == client_id), None)
    if not client:
        return await call.answer("Клиент не найден", show_alert=True)
    payload["client_id"] = client["id"]
    payload["client_name"] = client["name"]
    payload["client_match"] = {"score": 1, "confident": True, "candidates": []}
    save_draft(draft_id, payload)
    await call.message.edit_text(format_draft(payload), reply_markup=draft_keyboard(draft_id, payload))
    await call.answer()


@dp.callback_query(F.data.startswith("no:"))
async def cancel_draft(call: CallbackQuery):
    if not is_admin(call.from_user.id if call.from_user else None):
        return await call.answer("Нет доступа", show_alert=True)
    pop_draft(call.data.split(":", 1)[1])
    await call.message.edit_text("Отменил, в базу ничего не писал.")
    await call.answer()


async def reminder_loop():
    import asyncio
    while True:
        try:
            if bot and ADMIN_ID:
                for kind, text in due_reminders():
                    await bot.send_message(ADMIN_ID, text)
                    mark_reminder_sent(kind)
        except Exception:
            pass
        await asyncio.sleep(30)
