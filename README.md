# WorkFinTrack

Личный Telegram-бот и мини-приложение для учёта работы, предоплат, заказов и финансов.

Пользоваться может только владелец с ID из `ADMIN_ID`.

## Что умеет

- оплаты в USD, USDT, RUB, TON, звёздах и своих валютах
- клиенты, частичные оплаты и долги
- заказы день в день или по календарю, воскресенье по умолчанию выходной
- отметка плана и факта за день, недоделанный остаток переносится на следующий рабочий день
- карточки клиентов и заказов, правка и удаление записей
- распределение дохода: работа / жизнь / хотелки
- рабочие и жизненные траты
- напоминания утром, перед работой и вечером
- голосовой и текстовый ввод через OpenRouter с подтверждением, в том числе прямо в мини-приложении
- учёт расходов на ИИ
- выгрузка в Excel

## Установка на Windows-сервер

На роутере пробросьте порты 80 и 443 на этот компьютер. Команды ниже — в PowerShell от администратора.

```powershell
git clone https://github.com/Kujeps/worktrack.git
cd worktrack
copy .env.example .env
notepad .env
```

В `.env` заполните `BOT_TOKEN`, `OPENROUTER_API_KEY` и оставьте `WEBAPP_URL=https://worktrackfin.duckdns.org`.

```powershell
New-NetFirewallRule -DisplayName "WorkFin HTTP" -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow
New-NetFirewallRule -DisplayName "WorkFin HTTPS" -Direction Inbound -Protocol TCP -LocalPort 443 -Action Allow
winget install --id CaddyServer.Caddy -e --accept-package-agreements --accept-source-agreements
.\start.bat
```

Во втором окне, из папки `worktrack`:

```powershell
caddy run
```

Проверка: `curl.exe -I --noproxy "*" https://worktrackfin.duckdns.org/`

## Запуск на Windows

1. Установите Python 3.11+.
2. Скопируйте `.env.example` в `.env` и заполните токены.
3. Запустите `start.bat`.
4. Откройте бота и напишите `/start`.

Мини-приложение Telegram открывает только по HTTPS. На сервере нужен публичный адрес, например через Cloudflare Tunnel или nginx с сертификатом. Этот адрес укажите в `WEBAPP_URL`.

Пока `WEBAPP_URL` пустой, бот работает без кнопки мини-приложения. Локально интерфейс доступен на `http://127.0.0.1:8080`.

## Напоминания

По умолчанию, UTC+4:

- 09:00 — план на сегодня
- за 30 минут до 11:00 — что осталось
- 21:00 — итоги дня

Время меняется в настройках мини-приложения.

## Безопасность

Не кладите `.env` в git и не пересылайте токен бота и ключ OpenRouter. Если ключи уже светились в переписке, перевыпустите их.
