const tg = window.Telegram?.WebApp;
if (tg) {
  tg.ready();
  tg.expand();
  tg.setHeaderColor("#ffffff");
  tg.setBackgroundColor("#e7eef6");
}

const state = {
  tab: "today",
  meta: null,
  dash: null,
  calendar: [],
  selectedDay: null,
  more: "menu",
};

const titles = { today: "Сегодня", calendar: "Календарь", money: "Деньги", more: "Ещё" };

function headers() {
  const h = { "Content-Type": "application/json" };
  if (tg?.initData) h["X-Telegram-Init-Data"] = tg.initData;
  return h;
}

async function api(path, options = {}) {
  const res = await fetch(path, { ...options, headers: { ...headers(), ...(options.headers || {}) } });
  if (!res.ok) {
    let msg = "Ошибка запроса";
    try { msg = (await res.json()).detail || msg; } catch {}
    throw new Error(msg);
  }
  const type = res.headers.get("content-type") || "";
  if (type.includes("sheet") || type.includes("octet")) return res.blob();
  return res.json();
}

function toast(text) {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = text;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 2200);
}

function moneyMap(map) {
  const entries = Object.entries(map || {});
  if (!entries.length) return "—";
  return entries.map(([k, v]) => `${fmt(v)} ${k}`).join(" · ");
}

function fmt(n) {
  return Number(n || 0).toLocaleString("ru-RU", { maximumFractionDigits: 4 });
}

function envelopeName(key) {
  return { work: "Работа", life: "Жизнь", wants: "Хотелки" }[key] || key;
}

async function loadAll() {
  state.meta = await api("/api/meta");
  state.dash = await api("/api/dashboard");
  const start = state.meta.today.slice(0, 8) + "01";
  state.calendar = await api(`/api/calendar?start=${start}`);
  if (!state.selectedDay) state.selectedDay = state.meta.today;
  render();
}

function render() {
  document.getElementById("page-title").textContent = titles[state.tab];
  document.querySelectorAll(".tabs button").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === state.tab);
  });
  const view = document.getElementById("view");
  if (state.tab === "today") view.innerHTML = renderToday();
  if (state.tab === "calendar") view.innerHTML = renderCalendar();
  if (state.tab === "money") view.innerHTML = renderMoney();
  if (state.tab === "more") view.innerHTML = renderMore();
  bindView();
}

function renderToday() {
  const d = state.dash;
  const tasks = d.tasks || [];
  const bals = d.balances || {};
  return `
    <div class="card">
      <div class="row"><h2>Работы на сегодня</h2><span class="pill">${d.today}</span></div>
      ${tasks.length ? tasks.map(taskHtml).join("") : `<div class="muted">На сегодня задач нет.</div>`}
    </div>
    <div class="card">
      <h2>Конверты</h2>
      ${Object.keys(bals).length ? Object.entries(bals).map(([code, item]) => `
        <div class="muted" style="margin:8px 0 6px">${code}</div>
        <div class="grid">
          <div class="env work">Работа<b>${fmt(item.work)}</b></div>
          <div class="env life">Жизнь<b>${fmt(item.life)}</b></div>
          <div class="env wants">Хотелки<b>${fmt(item.wants)}</b></div>
          <div class="env">Доход<b>${fmt(item.income)}</b></div>
        </div>
      `).join("") : `<div class="muted">Пока нет движений.</div>`}
    </div>
    <div class="card">
      <h2>Долги по заказам</h2>
      ${(d.debts || []).length ? d.debts.map((x) => `<div class="list-item"><div class="row"><b>${x.title}</b><span>${fmt(x.debt)} ${x.currency}</span></div><div class="muted">${x.client_name || "без клиента"}</div></div>`).join("") : `<div class="muted">Долгов нет.</div>`}
    </div>
    <div class="actions">
      <button class="primary" data-open="payment">Оплата</button>
      <button class="ghost" data-open="expense">Трата</button>
      <button class="ghost" data-open="order">Заказ</button>
    </div>
  `;
}

function taskHtml(task) {
  const pct = task.planned_qty ? Math.min(100, (task.done_qty / task.planned_qty) * 100) : 0;
  return `
    <div class="task">
      <div class="row"><b>${task.title}</b><span>${fmt(task.done_qty)} / ${fmt(task.planned_qty)} ${task.unit || ""}</span></div>
      <div class="muted">${task.client_name || "без клиента"}</div>
      <div class="bar"><span style="width:${pct}%"></span></div>
      <div class="actions">
        <button class="primary" data-done="${task.order_id}" data-day="${task.day}" data-qty="${task.planned_qty}">Сделано</button>
        <button class="ghost" data-partial="${task.order_id}" data-day="${task.day}">Частично</button>
      </div>
    </div>
  `;
}

function renderCalendar() {
  const today = new Date(state.meta.today + "T00:00:00");
  const year = today.getFullYear();
  const month = today.getMonth();
  const first = new Date(year, month, 1);
  const startPad = (first.getDay() + 6) % 7;
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const daysOff = new Set(state.meta.settings.days_off || [6]);
  const byDay = {};
  (state.calendar || []).forEach((item) => {
    byDay[item.day] = byDay[item.day] || [];
    byDay[item.day].push(item);
  });
  let cells = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"].map((d) => `<div class="dow muted">${d}</div>`).join("");
  for (let i = 0; i < startPad; i++) cells += `<div></div>`;
  for (let day = 1; day <= daysInMonth; day++) {
    const iso = `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    const date = new Date(iso + "T00:00:00");
    const cls = ["day"];
    if (byDay[iso]) cls.push("has");
    if (daysOff.has(date.getDay() === 0 ? 6 : date.getDay() - 1) || daysOff.has(date.getDay())) {
      // Python weekday: Mon=0 ... Sun=6. JS: Sun=0 ... Sat=6
    }
    const pyWeekday = date.getDay() === 0 ? 6 : date.getDay() - 1;
    if (daysOff.has(pyWeekday)) cls.push("off");
    if (state.selectedDay === iso) cls.push("sel");
    cells += `<button class="${cls.join(" ")}" data-daypick="${iso}">${day}</button>`;
  }
  const selected = byDay[state.selectedDay] || [];
  return `
    <div class="card">
      <h2>${today.toLocaleString("ru-RU", { month: "long", year: "numeric" })}</h2>
      <div class="cal">${cells}</div>
    </div>
    <div class="card">
      <h2>${state.selectedDay}</h2>
      ${selected.length ? selected.map(taskHtml).join("") : `<div class="muted">На этот день работ нет.</div>`}
    </div>
  `;
}

function renderMoney() {
  return `
    <div class="actions" style="margin-bottom:12px">
      <button class="primary" data-open="payment">Оплата</button>
      <button class="ghost" data-open="expense">Трата</button>
      <button class="ghost" id="btn-export">Выгрузить таблицу</button>
    </div>
    <div class="card"><h2>История</h2><div id="money-history" class="muted">Загружаю…</div></div>
  `;
}

function renderMore() {
  if (state.more === "clients") return `<div id="more-body"></div>`;
  if (state.more === "orders") return `<div id="more-body"></div>`;
  if (state.more === "settings") return `<div id="more-body"></div>`;
  return `
    <div class="card">
      <button class="ghost" style="width:100%;margin-bottom:8px" data-more="clients">Клиенты</button>
      <button class="ghost" style="width:100%;margin-bottom:8px" data-more="orders">Заказы</button>
      <button class="ghost" style="width:100%;margin-bottom:8px" data-more="settings">Настройки</button>
      <button class="ghost" style="width:100%" data-open="client">Новый клиент</button>
    </div>
  `;
}

function bindView() {
  document.querySelectorAll("[data-open]").forEach((btn) => btn.onclick = () => openForm(btn.dataset.open));
  document.querySelectorAll("[data-done]").forEach((btn) => btn.onclick = async () => {
    await api(`/api/orders/${btn.dataset.done}/progress`, { method: "POST", body: JSON.stringify({ day: btn.dataset.day, done_qty: Number(btn.dataset.qty) }) });
    toast("Отметил выполнение");
    await loadAll();
  });
  document.querySelectorAll("[data-partial]").forEach((btn) => btn.onclick = () => openPartial(btn.dataset.partial, btn.dataset.day));
  document.querySelectorAll("[data-daypick]").forEach((btn) => btn.onclick = () => { state.selectedDay = btn.dataset.daypick; render(); });
  document.querySelectorAll("[data-more]").forEach((btn) => btn.onclick = () => openMore(btn.dataset.more));
  const exp = document.getElementById("btn-export");
  if (exp) exp.onclick = downloadExport;
  if (state.tab === "money") fillHistory();
  if (state.tab === "more" && state.more !== "menu") openMore(state.more, true);
}

async function fillHistory() {
  const [payments, expenses] = await Promise.all([api("/api/payments"), api("/api/expenses")]);
  const box = document.getElementById("money-history");
  if (!box) return;
  const lines = [
    ...payments.map((p) => ({ t: p.paid_at, html: `<div class="list-item"><div class="row"><b>+ ${fmt(p.amount)} ${p.currency}</b><span>${p.client_name || ""}</span></div><div class="muted">${p.purpose || "оплата"} · работа ${fmt(p.alloc_work)} / жизнь ${fmt(p.alloc_life)} / хотелки ${fmt(p.alloc_wants)}</div></div>` })),
    ...expenses.map((e) => ({ t: e.spent_at, html: `<div class="list-item"><div class="row"><b>− ${fmt(e.amount)} ${e.currency}</b><span>${envelopeName(e.envelope)}</span></div><div class="muted">${e.category || e.note || "трата"}</div></div>` })),
  ].sort((a, b) => (a.t < b.t ? 1 : -1));
  box.innerHTML = lines.length ? lines.map((x) => x.html).join("") : "Пока пусто.";
}

async function openMore(kind, keep) {
  state.more = kind;
  if (!keep) render();
  const body = document.getElementById("more-body") || document.getElementById("view");
  if (kind === "clients") {
    const clients = await api("/api/clients");
    body.innerHTML = `<button class="ghost" data-back="1">Назад</button><div class="card" style="margin-top:12px">${clients.map((c) => `<div class="list-item"><b>${c.name}</b><div class="muted">${c.contact || "без контакта"} · долг ${moneyMap(c.stats.debt)}</div></div>`).join("") || "Клиентов нет."}</div>`;
  }
  if (kind === "orders") {
    const orders = await api("/api/orders");
    body.innerHTML = `<button class="ghost" data-back="1">Назад</button><div class="card" style="margin-top:12px">${orders.map((o) => `<div class="list-item"><div class="row"><b>${o.title}</b><span class="pill">${o.status}</span></div><div class="muted">${o.client_name || "без клиента"} · ${fmt(o.quantity_done)}/${fmt(o.quantity_total)} ${o.unit || ""} · долг ${fmt(o.debt_amount)} ${o.price_currency}</div></div>`).join("") || "Заказов нет."}</div>`;
  }
  if (kind === "settings") {
    const s = await api("/api/settings");
    body.innerHTML = `
      <button class="ghost" data-back="1">Назад</button>
      <div class="card" style="margin-top:12px">
        <h2>Распределение, %</h2>
        <label>Работа</label><input id="alloc_work" type="number" value="${s.alloc_work}">
        <label>Жизнь</label><input id="alloc_life" type="number" value="${s.alloc_life}">
        <label>Хотелки</label><input id="alloc_wants" type="number" value="${s.alloc_wants}">
        <h2>Напоминания</h2>
        <label>Утро</label><input id="reminder_morning" type="time" value="${s.reminder_morning}">
        <label>Начало работы</label><input id="work_start" type="time" value="${s.work_start}">
        <label>За сколько минут до работы</label><input id="reminder_before_min" type="number" value="${s.reminder_before_min}">
        <label>Вечер</label><input id="reminder_evening" type="time" value="${s.reminder_evening}">
        <button class="primary" id="save-settings">Сохранить</button>
      </div>
      <div class="card">
        <h2>Валюты</h2>
        <div class="muted">${(state.meta.currencies || []).map((c) => c.code).join(", ")}</div>
        <label>Код новой валюты</label><input id="cur_code" placeholder="EUR">
        <label>Название</label><input id="cur_name" placeholder="Евро">
        <button class="ghost" id="add-currency">Добавить валюту</button>
      </div>
      <div class="card">
        <h2>Расход на ИИ</h2>
        <div>Модель: ${s.ai.model}</div>
        <div>Всего запросов: ${s.ai.requests}</div>
        <div>Потрачено: $${Number(s.ai.cost_usd).toFixed(6)}</div>
        <div>Сегодня: $${Number(s.ai.today_cost_usd).toFixed(6)}</div>
      </div>
    `;
    document.getElementById("save-settings").onclick = async () => {
      await api("/api/settings", { method: "POST", body: JSON.stringify({
        alloc_work: Number(document.getElementById("alloc_work").value),
        alloc_life: Number(document.getElementById("alloc_life").value),
        alloc_wants: Number(document.getElementById("alloc_wants").value),
        reminder_morning: document.getElementById("reminder_morning").value,
        work_start: document.getElementById("work_start").value,
        reminder_before_min: Number(document.getElementById("reminder_before_min").value),
        reminder_evening: document.getElementById("reminder_evening").value,
      }) });
      toast("Настройки сохранены");
      await loadAll();
      openMore("settings");
    };
    document.getElementById("add-currency").onclick = async () => {
      await api("/api/currencies", { method: "POST", body: JSON.stringify({
        code: document.getElementById("cur_code").value,
        name: document.getElementById("cur_name").value,
        symbol: document.getElementById("cur_code").value,
      }) });
      toast("Валюта добавлена");
      await loadAll();
      openMore("settings");
    };
  }
  body.querySelector("[data-back]")?.addEventListener("click", () => { state.more = "menu"; render(); });
}

function currencyOptions(selected) {
  return (state.meta.currencies || []).filter((c) => c.active).map((c) => `<option ${c.code === selected ? "selected" : ""}>${c.code}</option>`).join("");
}

function clientOptions() {
  return `<option value="">Без клиента</option>` + (state.meta.clients || []).map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
}

function categoryOptions() {
  return (state.meta.categories || []).filter((c) => c.kind === "income").map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
}

function openSheet(html) {
  const sheet = document.getElementById("sheet");
  sheet.classList.remove("hidden");
  sheet.innerHTML = `<div class="panel">${html}<div class="actions"><button class="ghost" id="close-sheet">Закрыть</button></div></div>`;
  document.getElementById("close-sheet").onclick = closeSheet;
  sheet.onclick = (e) => { if (e.target === sheet) closeSheet(); };
}

function closeSheet() {
  document.getElementById("sheet").classList.add("hidden");
}

function openForm(kind) {
  if (kind === "payment") {
    openSheet(`
      <h2>Новая оплата</h2>
      <label>Клиент</label><select id="f_client">${clientOptions()}</select>
      <label>Или новый клиент</label><input id="f_client_name" placeholder="Имя">
      <label>Сумма</label><input id="f_amount" type="number" step="0.01">
      <label>Валюта</label><select id="f_currency">${currencyOptions("USDT")}</select>
      <label>Зачем</label><input id="f_purpose" placeholder="Инвайт в чат">
      <label><input id="f_prepay" type="checkbox"> Предоплата</label>
      <label>Дата</label><input id="f_date" type="date" value="${state.meta.today}">
      <button class="primary" id="save-form">Сохранить</button>
    `);
    document.getElementById("save-form").onclick = async () => {
      await api("/api/payments", { method: "POST", body: JSON.stringify({
        client_id: Number(document.getElementById("f_client").value) || null,
        client_name: document.getElementById("f_client_name").value,
        amount: Number(document.getElementById("f_amount").value),
        currency: document.getElementById("f_currency").value,
        purpose: document.getElementById("f_purpose").value,
        is_prepay: document.getElementById("f_prepay").checked,
        paid_at: document.getElementById("f_date").value,
      }) });
      closeSheet(); toast("Оплата записана"); await loadAll();
    };
  }
  if (kind === "expense") {
    openSheet(`
      <h2>Новая трата</h2>
      <label>Конверт</label>
      <select id="f_env"><option value="life">Жизнь</option><option value="wants">Хотелки</option><option value="work">Работа</option></select>
      <label>Сумма</label><input id="f_amount" type="number" step="0.01">
      <label>Валюта</label><select id="f_currency">${currencyOptions("RUB")}</select>
      <label>Категория</label><input id="f_cat" placeholder="Еда">
      <label>Заметка</label><input id="f_note">
      <label>Дата</label><input id="f_date" type="date" value="${state.meta.today}">
      <button class="primary" id="save-form">Сохранить</button>
    `);
    document.getElementById("save-form").onclick = async () => {
      await api("/api/expenses", { method: "POST", body: JSON.stringify({
        envelope: document.getElementById("f_env").value,
        amount: Number(document.getElementById("f_amount").value),
        currency: document.getElementById("f_currency").value,
        category: document.getElementById("f_cat").value,
        note: document.getElementById("f_note").value,
        spent_at: document.getElementById("f_date").value,
      }) });
      closeSheet(); toast("Трата записана"); await loadAll();
    };
  }
  if (kind === "order") {
    openSheet(`
      <h2>Новый заказ</h2>
      <label>Клиент</label><select id="f_client">${clientOptions()}</select>
      <label>Или новый клиент</label><input id="f_client_name">
      <label>Категория</label><select id="f_cat">${categoryOptions()}</select>
      <label>Название</label><input id="f_title" placeholder="Инвайт в чат N">
      <label>Что сделать</label><textarea id="f_details" rows="3" placeholder="Добавить 200 человек, по 20 в день"></textarea>
      <label>Цена</label><input id="f_price" type="number" step="0.01">
      <label>Валюта</label><select id="f_currency">${currencyOptions("USDT")}</select>
      <label>Объём</label><input id="f_qty" type="number" value="0">
      <label>В день</label><input id="f_daily" type="number" value="0">
      <label>Единица</label><input id="f_unit" placeholder="человек">
      <label>Старт</label><input id="f_start" type="date" value="${state.meta.today}">
      <label>Срок</label><input id="f_due" type="date" value="${state.meta.today}">
      <label><input id="f_sameday" type="checkbox" checked> День в день</label>
      <button class="primary" id="save-form">Сохранить</button>
    `);
    document.getElementById("save-form").onclick = async () => {
      const same = document.getElementById("f_sameday").checked;
      await api("/api/orders", { method: "POST", body: JSON.stringify({
        client_id: Number(document.getElementById("f_client").value) || null,
        client_name: document.getElementById("f_client_name").value,
        category_id: Number(document.getElementById("f_cat").value) || null,
        title: document.getElementById("f_title").value,
        details: document.getElementById("f_details").value,
        price_amount: Number(document.getElementById("f_price").value || 0),
        price_currency: document.getElementById("f_currency").value,
        quantity_total: Number(document.getElementById("f_qty").value || 0),
        daily_quota: Number(document.getElementById("f_daily").value || 0),
        unit: document.getElementById("f_unit").value,
        start_date: document.getElementById("f_start").value,
        due_date: document.getElementById("f_due").value,
        same_day: same,
        work_type: same ? "custom" : "invite",
      }) });
      closeSheet(); toast("Заказ создан"); await loadAll();
    };
  }
  if (kind === "client") {
    openSheet(`
      <h2>Клиент</h2>
      <label>Имя</label><input id="f_name">
      <label>Контакт</label><input id="f_contact" placeholder="@username">
      <label>Заметки</label><textarea id="f_notes" rows="3"></textarea>
      <button class="primary" id="save-form">Сохранить</button>
    `);
    document.getElementById("save-form").onclick = async () => {
      await api("/api/clients", { method: "POST", body: JSON.stringify({
        name: document.getElementById("f_name").value,
        contact: document.getElementById("f_contact").value,
        notes: document.getElementById("f_notes").value,
      }) });
      closeSheet(); toast("Клиент сохранён"); await loadAll();
    };
  }
}

function openPartial(orderId, day) {
  openSheet(`
    <h2>Сколько сделано</h2>
    <label>Количество</label><input id="f_qty" type="number">
    <button class="primary" id="save-form">Сохранить</button>
  `);
  document.getElementById("save-form").onclick = async () => {
    await api(`/api/orders/${orderId}/progress`, { method: "POST", body: JSON.stringify({ day, done_qty: Number(document.getElementById("f_qty").value) }) });
    closeSheet(); toast("Прогресс записан"); await loadAll();
  };
}

async function downloadExport() {
  const blob = await api("/api/export");
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "workfin.xlsx";
  a.click();
  URL.revokeObjectURL(url);
}

document.querySelectorAll(".tabs button").forEach((btn) => {
  btn.onclick = () => { state.tab = btn.dataset.tab; if (state.tab !== "more") state.more = "menu"; render(); };
});
document.getElementById("btn-refresh").onclick = () => loadAll().catch((e) => toast(e.message));

loadAll().catch((e) => {
  document.getElementById("view").innerHTML = `<div class="card">Не удалось открыть учёт: ${e.message}</div>`;
});
