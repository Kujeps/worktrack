import base64
import json
import re
from datetime import date
from typing import Any

import httpx

from app.config import OPENROUTER_API_KEY
from app.db import db, get_setting
from app.services.ledger import list_categories, list_clients, list_currencies, list_orders
from app.timeutil import iso_now, today

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def _model() -> str:
    return get_setting("ai_model", "google/gemini-2.5-flash-lite")


def _context() -> str:
    clients = ", ".join(c["name"] for c in list_clients()[:40]) or "пока нет"
    currencies = ", ".join(c["code"] for c in list_currencies(True))
    cats = ", ".join(c["name"] for c in list_categories() if c["kind"] == "income")
    orders = "; ".join(f"#{o['id']} {o['title']}" for o in list_orders()[:20]) or "пока нет"
    return (
        f"Сегодня: {today().isoformat()}. Часовой пояс: UTC+4.\n"
        f"Валюты: {currencies}.\n"
        f"Клиенты: {clients}.\n"
        f"Категории работ: {cats}.\n"
        f"Открытые заказы: {orders}."
    )


SYSTEM_PROMPT = """Ты помощник личного финансового учёта. Пользователь говорит или пишет по-русски.
Верни ТОЛЬКО JSON без markdown. Схема:
{
  "intent": "payment|expense|order|progress|mixed|unknown",
  "summary": "коротко по-русски что будет записано",
  "transcript": "только слова пользователя, без служебных пометок",
  "client_name": "имя или пусто",
  "payment": null или {
    "amount": число,
    "currency": "USD|USDT|RUB|TON|XTR|другая",
    "purpose": "зачем",
    "is_prepay": true/false,
    "paid_at": "YYYY-MM-DD",
    "note": ""
  },
  "order": null или {
    "title": "кратко",
    "details": "что сделать",
    "work_type": "invite|boost|sale|custom",
    "category_name": "Инвайт|Накрутка ботов|Продажа групп|Продажа аккаунтов|другое",
    "price_amount": число,
    "price_currency": "USD",
    "quantity_total": число,
    "daily_quota": число,
    "unit": "человек|шт|",
    "start_date": "YYYY-MM-DD",
    "due_date": "YYYY-MM-DD",
    "same_day": true/false,
    "days_off": [6]
  },
  "expense": null или {
    "envelope": "work|life|wants",
    "amount": число,
    "currency": "RUB",
    "category": "Еда",
    "note": "",
    "spent_at": "YYYY-MM-DD"
  },
  "progress": null или {
    "order_id": число или null,
    "order_title": "",
    "day": "YYYY-MM-DD",
    "done_qty": число,
    "note": ""
  }
}
Правила:
- Если прислали деньги вперёд за работу, это payment.is_prepay=true и обычно нужен order.
- Если работа день в день, same_day=true.
- Воскресенье выходной: days_off=[6], если не сказано иначе.
- Жизненные траты: envelope=life. Хотелка: wants. Рабочий расход: work.
- Звёзды Telegram: currency=XTR.
- Если данных мало, заполни что понял, остальное null или пустые строки.
- Не выдумывай суммы, цены, объём работы и любые числа, которых нет в сообщении.
- Оплата и цена работы — разные вещи. «Скинул 200 рублей» значит только payment.amount=200. price_amount ставь 0, если пользователь прямо не назвал цену работы.
- «По 20 в день» значит только daily_quota=20. quantity_total ставь 0, если пользователь не назвал общий объём.
- Если названы и общий объём, и норма в день, например «2500 инвайта по 300 в день», same_day=false: работу нужно распределить по дням.
- Если пользователь назвал дату начала, start_date — именно эта дата. Не переноси её, даже если это воскресенье.
- «С 20 числа» или «начиная с двадцатого» значит start_date текущего месяца, если эта дата ещё не прошла, иначе следующего месяца.
- Нельзя делить оплату на дневную норму и получать из этого объём или цену. 200 / 20 не равно 10 человек.
- Нельзя считать цену работы из объёма и дневной нормы.
- Имя клиента выбирай только из списка известных клиентов. Бери самое похожее имя, не переводи его и не заменяй другим словом.
- Если похожего клиента нет, оставь услышанное имя как есть.
- В transcript пиши только то, что сказал пользователь. Не добавляй «голосовое сообщение», длительность, таймкоды и другие служебные слова.
"""


_DAY_WORDS = {
    "первого": 1, "второго": 2, "третьего": 3, "четвёртого": 4, "четвертого": 4,
    "пятого": 5, "шестого": 6, "седьмого": 7, "восьмого": 8, "девятого": 9,
    "десятого": 10, "одиннадцатого": 11, "двенадцатого": 12, "тринадцатого": 13,
    "четырнадцатого": 14, "пятнадцатого": 15, "шестнадцатого": 16, "семнадцатого": 17,
    "восемнадцатого": 18, "девятнадцатого": 19, "двадцатого": 20, "двадцать первого": 21,
    "двадцать второго": 22, "двадцать третьего": 23, "двадцать четвёртого": 24,
    "двадцать четвертого": 24, "двадцать пятого": 25, "двадцать шестого": 26,
    "двадцать седьмого": 27, "двадцать восьмого": 28, "двадцать девятого": 29,
    "тридцатого": 30, "тридцать первого": 31,
}


def infer_start_date(text: str) -> str | None:
    raw = (text or "").lower().replace("ё", "е")
    day = None
    match = re.search(r"(?:начиная\s+с|со?\s+)\s*(\d{1,2})(?:\s*числа)?", raw)
    if match:
        day = int(match.group(1))
    else:
        for word, value in sorted(_DAY_WORDS.items(), key=lambda item: len(item[0]), reverse=True):
            if re.search(rf"(?:начиная\s+с|с)\s+{word}", raw):
                day = value
                break
    if not day or day < 1 or day > 31:
        return None
    base = today()
    month = base.month
    year = base.year
    if day < base.day:
        month += 1
        if month == 13:
            month = 1
            year += 1
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _numbers_in(text: str) -> set[float]:
    found = set()
    for raw in re.findall(r"\d+(?:[.,]\d+)?", text or ""):
        found.add(float(raw.replace(",", ".")))
    return found


def clean_transcript(text: str) -> str:
    value = text or ""
    value = re.sub(r"(?i)голосовое сообщение", " ", value)
    value = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", value)
    value = re.sub(r"\s+", " ", value).strip(" \n\t-–—.,;")
    return value


def sanitize_parsed(parsed: dict, source_text: str = "") -> dict:
    transcript = clean_transcript(parsed.get("transcript") or source_text or "")
    numbers = _numbers_in(transcript)
    payment = parsed.get("payment") or None
    order = parsed.get("order") or None
    expense = parsed.get("expense") or None

    if payment and payment.get("amount") is not None:
        amount = float(payment["amount"])
        if numbers and amount not in numbers:
            payment["amount"] = 0

    if expense and expense.get("amount") is not None:
        amount = float(expense["amount"])
        if numbers and amount not in numbers:
            expense["amount"] = 0

    if order:
        price = float(order.get("price_amount") or 0)
        total = float(order.get("quantity_total") or 0)
        daily = float(order.get("daily_quota") or 0)
        paid = float((payment or {}).get("amount") or 0)

        if numbers:
            if daily and daily not in numbers:
                order["daily_quota"] = 0
                daily = 0
            if total and total not in numbers:
                order["quantity_total"] = 0
                total = 0
            if price and price not in numbers:
                order["price_amount"] = 0
                price = 0
        # Payment is not the job price unless the user named the price separately.
        if price and paid and price == paid:
            price_said = bool(re.search(r"(цен[аыуе]|стоим|за работ|прайс)", transcript, re.I))
            if not price_said:
                order["price_amount"] = 0
                price = 0
        if total and daily and paid and abs(total - (paid / daily)) < 0.001 and total not in numbers:
            order["quantity_total"] = 0
        inferred = infer_start_date(transcript)
        if inferred:
            order["start_date"] = inferred

    parsed["transcript"] = transcript
    from app.services.ledger import match_client
    heard = (parsed.get("client_name") or "").strip()
    matched = match_client(heard)
    parsed["heard_client_name"] = heard
    parsed["client_match"] = {
        "score": matched["score"],
        "confident": matched["confident"],
        "candidates": [{"id": c["id"], "name": c["name"]} for c in matched["candidates"]],
    }
    if matched["client"]:
        parsed["client_name"] = matched["client"]["name"]
        parsed["client_id"] = matched["client"]["id"]
    return parsed


def _extract_json(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).removesuffix("```").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise ValueError("Модель не вернула JSON")
        return json.loads(match.group(0))


def _cost_from_usage(usage: dict, model: str) -> float:
    if not usage:
        return 0.0
    if usage.get("cost") is not None:
        return float(usage["cost"])
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    # fallback estimate for gemini-2.5-flash-lite
    return round(prompt * 0.0000001 + completion * 0.0000004, 8)


def log_usage(model: str, purpose: str, usage: dict, ok: bool, detail: str = "") -> dict:
    prompt = int((usage or {}).get("prompt_tokens") or 0)
    completion = int((usage or {}).get("completion_tokens") or 0)
    cost = _cost_from_usage(usage or {}, model)
    with db() as conn:
        conn.execute(
            """INSERT INTO ai_usage(created_at, model, purpose, prompt_tokens, completion_tokens, cost_usd, ok, detail)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (iso_now(), model, purpose, prompt, completion, cost, 1 if ok else 0, detail[:500]),
        )
    return {"prompt_tokens": prompt, "completion_tokens": completion, "cost_usd": cost}


def usage_stats() -> dict:
    with db() as conn:
        total = conn.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(cost_usd),0) AS cost, COALESCE(SUM(prompt_tokens),0) AS prompt, COALESCE(SUM(completion_tokens),0) AS completion FROM ai_usage"
        ).fetchone()
        today_row = conn.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(cost_usd),0) AS cost FROM ai_usage WHERE created_at LIKE ?",
            (today().isoformat() + "%",),
        ).fetchone()
        recent = [dict(r) for r in conn.execute("SELECT * FROM ai_usage ORDER BY id DESC LIMIT 30").fetchall()]
    return {
        "requests": total["n"],
        "cost_usd": round(float(total["cost"]), 6),
        "prompt_tokens": total["prompt"],
        "completion_tokens": total["completion"],
        "today_requests": today_row["n"],
        "today_cost_usd": round(float(today_row["cost"]), 6),
        "model": _model(),
        "recent": recent,
    }


async def parse_user_input(text: str = "", audio_bytes: bytes | None = None, audio_format: str = "ogg") -> dict:
    if not OPENROUTER_API_KEY:
        raise RuntimeError("Не задан OPENROUTER_API_KEY")
    model = _model()
    user_content: list[dict[str, Any]] = [
        {"type": "text", "text": _context() + "\n\nСообщение пользователя:\n" + (text or "Пользователь прислал голос. Расшифруй только его слова.")}
    ]
    if audio_bytes:
        user_content.append({
            "type": "input_audio",
            "input_audio": {
                "data": base64.b64encode(audio_bytes).decode("ascii"),
                "format": audio_format,
            },
        })
    payload = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": 800,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
    }
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/Kujeps/worktrack",
        "X-Title": "WorkFinTrack",
    }
    purpose = "voice" if audio_bytes else "text"
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(OPENROUTER_URL, headers=headers, json=payload)
        data = response.json()
        if response.status_code >= 400:
            log_usage(model, purpose, data.get("usage") or {}, False, str(data)[:500])
            raise RuntimeError(data.get("error", {}).get("message") or f"OpenRouter HTTP {response.status_code}")
        usage = data.get("usage") or {}
        content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or ""
        try:
            parsed = sanitize_parsed(_extract_json(content), text)
            stats = log_usage(model, purpose, usage, True)
        except Exception as exc:
            log_usage(model, purpose, usage, False, content[:500])
            raise RuntimeError(f"Не разобрал ответ модели: {exc}") from exc
    parsed["_usage"] = stats
    parsed["_model"] = model
    return parsed
