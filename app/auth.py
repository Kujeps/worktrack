import hashlib
import hmac
import json
from urllib.parse import parse_qsl

from fastapi import Header, HTTPException, Request

from app.config import ADMIN_ID, BOT_TOKEN, LOCAL_DEV


def validate_init_data(init_data: str) -> dict:
    parsed = dict(parse_qsl(init_data, keep_blank_values=True))
    received = parsed.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received):
        raise HTTPException(401, "Неверная подпись Telegram")
    user = json.loads(parsed.get("user") or "{}")
    if int(user.get("id") or 0) != int(ADMIN_ID):
        raise HTTPException(403, "Нет доступа")
    return user


async def require_admin(
    request: Request,
    x_telegram_init_data: str | None = Header(default=None),
):
    if LOCAL_DEV and request.client and request.client.host in {"127.0.0.1", "localhost", "::1"}:
        return {"id": ADMIN_ID, "local": True}
    init_data = x_telegram_init_data or request.query_params.get("initData") or ""
    if not init_data:
        raise HTTPException(401, "Нужна авторизация Telegram")
    return validate_init_data(init_data)
