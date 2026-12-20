from datetime import datetime, timedelta

from app.db import db, get_settings, row
from app.services.ledger import dashboard, today_tasks
from app.timeutil import now, today


def _already_sent(kind: str, day: str) -> bool:
    with db() as conn:
        return bool(row(conn.execute("SELECT 1 FROM reminder_log WHERE kind=? AND day=?", (kind, day))))


def _mark_sent(kind: str, day: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO reminder_log(kind, day, sent_at) VALUES (?, ?, ?)",
            (kind, day, now().replace(microsecond=0).isoformat()),
        )


def _parse_hhmm(value: str) -> tuple[int, int]:
    hours, minutes = value.split(":")
    return int(hours), int(minutes)


def due_reminders() -> list[tuple[str, str]]:
    settings = get_settings()
    current = now()
    day = today().isoformat()
    due = []
    morning_h, morning_m = _parse_hhmm(settings["reminder_morning"])
    evening_h, evening_m = _parse_hhmm(settings["reminder_evening"])
    work_h, work_m = _parse_hhmm(settings["work_start"])
    before = current.replace(hour=work_h, minute=work_m, second=0, microsecond=0) - timedelta(
        minutes=int(settings["reminder_before_min"])
    )
    checks = [
        ("morning", current.replace(hour=morning_h, minute=morning_m, second=0, microsecond=0)),
        ("before", before),
        ("evening", current.replace(hour=evening_h, minute=evening_m, second=0, microsecond=0)),
    ]
    for kind, when in checks:
        if current >= when and not _already_sent(kind, day):
            due.append((kind, render_reminder(kind)))
    return due


def render_reminder(kind: str) -> str:
    data = dashboard()
    tasks = data["tasks"]
    if kind == "morning":
        lines = [f"Доброе утро. План на {data['today']}:"]
        if not tasks:
            lines.append("На сегодня работ нет.")
        for task in tasks:
            left = max(0, float(task["planned_qty"]) - float(task["done_qty"]))
            lines.append(
                f"• {task['title']}: {left:g} {task['unit'] or ''}".rstrip()
                + (f" — {task['client_name']}" if task.get("client_name") else "")
            )
        if data["debts"]:
            lines.append("Долги клиентов:")
            for debt in data["debts"][:8]:
                lines.append(f"• {debt['title']}: {debt['debt']:g} {debt['currency']}")
        return "\n".join(lines)
    if kind == "before":
        left_tasks = [t for t in tasks if float(t["done_qty"]) < float(t["planned_qty"])]
        if not left_tasks:
            return "Скоро начало работы. На сегодня всё уже закрыто или задач нет."
        lines = ["Скоро работа. Осталось на сегодня:"]
        for task in left_tasks:
            left = float(task["planned_qty"]) - float(task["done_qty"])
            lines.append(f"• {task['title']}: {left:g} {task['unit'] or ''}".rstrip())
        return "\n".join(lines)
    lines = [f"Итоги дня {data['today']}:"]
    if not tasks:
        lines.append("Задач не было.")
    for task in tasks:
        lines.append(
            f"• {task['title']}: {float(task['done_qty']):g} из {float(task['planned_qty']):g} {task['unit'] or ''}".rstrip()
        )
    if data["day_income"]:
        lines.append("Пришло: " + ", ".join(f"{v:g} {k}" for k, v in data["day_income"].items()))
    else:
        lines.append("Оплат сегодня не было.")
    if data["day_expense"]:
        lines.append("Потрачено: " + ", ".join(f"{v:g} {k}" for k, v in data["day_expense"].items()))
    else:
        lines.append("Трат сегодня не было.")
    return "\n".join(lines)


def mark_reminder_sent(kind: str) -> None:
    _mark_sent(kind, today().isoformat())
