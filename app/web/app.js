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
  calPayments: [],
  calExpenses: [],
  selectedDay: null,
  calMonth: null,
  more: "menu",
  draft: null,
  orders: [],
};

const titles = { today: "Сегодня", orders: "Заказы", calendar: "Календарь", money: "Деньги", more: "Ещё" };

function authHeaders() {
  const h = {};
  if (tg?.initData) h["X-Telegram-Init-Data"] = tg.initData;
  return h;
}

function headers() {
  return { "Content-Type": "application/json", ...authHeaders() };
}

async function api(path, options = {}) {
  const extra = options.headers || {};
  const base = options.body instanceof FormData ? authHeaders() : headers();
  const res = await fetch(path, { ...options, headers: { ...base, ...extra } });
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

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));
}

function monthBounds(month) {
  const [year, mon] = month.split("-").map(Number);
  const last = new Date(year, mon, 0).getDate();
  return {
    start: `${month}-01`,
    end: `${month}-${String(last).padStart(2, "0")}`,
  };
}

async function loadAll() {
  state.meta = await api("/api/meta");
  state.dash = await api("/api/dashboard");
  if (!state.calMonth) state.calMonth = state.meta.today.slice(0, 7);
  await loadCalendar();
  state.orders = await api("/api/orders");
  if (!state.selectedDay) state.selectedDay = state.meta.today;
  render();
}

async function loadCalendar() {
  const bounds = monthBounds(state.calMonth);
  const cal = await api(`/api/calendar?start=${bounds.start}&end=${bounds.end}`);
  state.calendar = cal.tasks || [];
  state.calPayments = cal.payments || [];
  state.calExpenses = cal.expenses || [];
}

function render() {
  document.getElementById("page-title").textContent = titles[state.tab];
  document.querySelectorAll(".tabs button").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === state.tab);
  });
  const view = document.getElementById("view");
  if (state.tab === "today") view.innerHTML = renderToday();
  if (state.tab === "orders") view.innerHTML = renderOrders();
  if (state.tab === "calendar") view.innerHTML = renderCalendar();
  if (state.tab === "money") view.innerHTML = renderMoney();
  if (state.tab === "more") view.innerHTML = renderMore();
  view.classList.remove("swap");
  void view.offsetWidth;
  view.classList.add("swap");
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
      ${(d.debts || []).length ? d.debts.map((x) => `<button class="ghost list-btn" data-order="${x.order_id}"><div class="row"><b>${esc(x.title)}</b><span>${fmt(x.debt)} ${esc(x.currency)}</span></div><div class="muted">${esc(x.client_name || "без клиента")}</div></button>`).join("") : `<div class="muted">Долгов нет.</div>`}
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
  const carry = Number(task.carried_in || 0);
  return `
    <div class="task">
      <div class="row"><b>${esc(task.title)}</b><span>${fmt(task.done_qty)} / ${fmt(task.planned_qty)} ${esc(task.unit || "")}</span></div>
      <div class="muted">${esc(task.client_name || "без клиента")}${carry ? ` · перенос ${fmt(carry)}` : ""}</div>
      <div class="bar"><span style="width:${pct}%"></span></div>
      <div class="actions">
        <button class="primary" data-done="${task.order_id}" data-day="${task.day}" data-qty="${task.planned_qty}">Сделано</button>
        <button class="ghost" data-partial="${task.order_id}" data-day="${task.day}">Частично</button>
      </div>
    </div>
  `;
}

function renderCalendar() {
  const today = new Date((state.calMonth || state.meta.today.slice(0, 7)) + "-01T00:00:00");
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
  const moneyDays = new Set([
    ...(state.calPayments || []).map((item) => item.paid_at),
    ...(state.calExpenses || []).map((item) => item.spent_at),
  ]);
  let cells = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"].map((d) => `<div class="dow muted">${d}</div>`).join("");
  for (let i = 0; i < startPad; i++) cells += `<div></div>`;
  for (let day = 1; day <= daysInMonth; day++) {
    const iso = `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    const date = new Date(iso + "T00:00:00");
    const cls = ["day"];
    if (byDay[iso]) cls.push("has");
    if (moneyDays.has(iso)) cls.push("money");
    if (daysOff.has(date.getDay() === 0 ? 6 : date.getDay() - 1) || daysOff.has(date.getDay())) {
      // Python weekday: Mon=0 ... Sun=6. JS: Sun=0 ... Sat=6
    }
    const pyWeekday = date.getDay() === 0 ? 6 : date.getDay() - 1;
    if (daysOff.has(pyWeekday)) cls.push("off");
    if (state.selectedDay === iso) cls.push("sel");
    cells += `<button class="${cls.join(" ")}" data-daypick="${iso}">${day}</button>`;
  }
  const selected = byDay[state.selectedDay] || [];
  const dayPays = (state.calPayments || []).filter((item) => item.paid_at === state.selectedDay);
  const dayExps = (state.calExpenses || []).filter((item) => item.spent_at === state.selectedDay);
  return `
    <div class="card">
      <div class="row">
        <button class="ghost" data-month="-1">‹</button>
        <h2>${today.toLocaleString("ru-RU", { month: "long", year: "numeric" })}</h2>
        <button class="ghost" data-month="1">›</button>
      </div>
      <div class="cal">${cells}</div>
    </div>
    <div class="card">
      <h2>${state.selectedDay}</h2>
      ${selected.length ? selected.map(taskHtml).join("") : `<div class="muted">На этот день работ нет.</div>`}
    </div>
    <div class="card">
      <h2>Оплаты</h2>
      ${dayPays.length ? dayPays.map((p) => `<div class="list-item"><div class="row"><b>+ ${fmt(p.amount)} ${esc(p.currency)}</b><span>${esc(p.client_name || "")}</span></div><div class="muted">${esc(p.purpose || "оплата")}${p.order_title ? " · " + esc(p.order_title) : ""}</div><div class="actions"><button class="danger" data-del-pay="${p.id}" data-order-id="${p.order_id || ""}">Удалить</button></div></div>`).join("") : `<div class="muted">Оплат нет.</div>`}
    </div>
    <div class="card">
      <h2>Траты</h2>
      ${dayExps.length ? dayExps.map((e) => `<div class="list-item"><div class="row"><b>− ${fmt(e.amount)} ${esc(e.currency)}</b><span>${envelopeName(e.envelope)}</span></div><div class="muted">${esc(e.category || e.note || "трата")}</div><div class="actions"><button class="danger" data-del-exp="${e.id}">Удалить</button></div></div>`).join("") : `<div class="muted">Трат нет.</div>`}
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

function orderFinished(order) {
  if (order.status === "done" || order.status === "cancelled") return true;
  return Number(order.quantity_total) > 0 && Number(order.quantity_done) >= Number(order.quantity_total);
}

function statusName(status) {
  return { open: "не начат", in_progress: "в работе", done: "выполнен", cancelled: "отменён" }[status] || status;
}

function sortedOrders(orders) {
  return [...(orders || [])].sort((a, b) => Number(orderFinished(a)) - Number(orderFinished(b)) || b.id - a.id);
}

function orderCardHtml(order) {
  const total = Number(order.quantity_total || 0);
  const done = Number(order.quantity_done || 0);
  const left = Math.max(0, total - done);
  const pct = total ? Math.min(100, (done / total) * 100) : (orderFinished(order) ? 100 : 0);
  return `
    <button class="ghost list-btn order-card ${orderFinished(order) ? "done" : ""}" data-order="${order.id}">
      <div class="row"><b>${esc(order.title)}</b><span class="pill">${statusName(order.status)}</span></div>
      <div class="muted">${esc(order.client_name || "без клиента")}</div>
      <div class="row" style="margin-top:6px"><span>${fmt(done)} из ${fmt(total)} ${esc(order.unit || "")}</span><span>${total ? `осталось ${fmt(left)}` : ""}</span></div>
      <div class="bar"><span style="width:${pct}%"></span></div>
    </button>
  `;
}

function renderOrders() {
  const orders = sortedOrders(state.orders);
  const active = orders.filter((order) => !orderFinished(order));
  const finished = orders.filter((order) => orderFinished(order));
  return `
    <div class="actions" style="margin-bottom:12px">
      <button class="primary" data-open="order">Новый заказ</button>
    </div>
    <div class="card">
      <h2>Невыполненные</h2>
      ${active.length ? active.map(orderCardHtml).join("") : `<div class="muted">Все заказы выполнены.</div>`}
    </div>
    <div class="card">
      <h2>Выполненные</h2>
      ${finished.length ? finished.map(orderCardHtml).join("") : `<div class="muted">Выполненных заказов пока нет.</div>`}
    </div>
  `;
}

function renderMore() {
  if (state.more === "clients") return `<div id="more-body"></div>`;
  if (state.more === "orders") return `<div id="more-body"></div>`;
  if (state.more === "settings") return `<div id="more-body"></div>`;
  return `
    <div class="card">
      <button class="ghost" style="width:100%;margin-bottom:8px" data-more="clients">Клиенты</button>
      <button class="ghost" style="width:100%;margin-bottom:8px" data-tabjump="orders">Заказы</button>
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
  document.querySelectorAll("[data-del-pay]").forEach((btn) => btn.onclick = () => removePayment(Number(btn.dataset.delPay), btn.dataset.orderId));
  document.querySelectorAll("[data-del-exp]").forEach((btn) => btn.onclick = () => removeExpense(Number(btn.dataset.delExp)));
  document.querySelectorAll("[data-month]").forEach((btn) => btn.onclick = () => shiftMonth(Number(btn.dataset.month)));
  document.querySelectorAll("[data-order]").forEach((btn) => btn.onclick = () => openOrder(Number(btn.dataset.order)));
  document.querySelectorAll("[data-more]").forEach((btn) => btn.onclick = () => openMore(btn.dataset.more));
  document.querySelectorAll("[data-tabjump]").forEach((btn) => btn.onclick = () => { state.tab = btn.dataset.tabjump; state.more = "menu"; render(); });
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
    ...payments.map((p) => ({ t: p.paid_at, html: `<div class="list-item"><div class="row"><b>+ ${fmt(p.amount)} ${esc(p.currency)}</b><span>${esc(p.client_name || "")}</span></div><div class="muted">${esc(p.purpose || "оплата")}${p.order_title ? " · " + esc(p.order_title) : ""} · работа ${fmt(p.alloc_work)} / жизнь ${fmt(p.alloc_life)} / хотелки ${fmt(p.alloc_wants)}</div><div class="actions"><button class="ghost" data-edit-pay="${p.id}">Изменить</button><button class="danger" data-del-pay="${p.id}" data-order-id="${p.order_id || ""}">Удалить</button></div></div>` })),
    ...expenses.map((e) => ({ t: e.spent_at, html: `<div class="list-item"><div class="row"><b>− ${fmt(e.amount)} ${esc(e.currency)}</b><span>${envelopeName(e.envelope)}</span></div><div class="muted">${esc(e.category || e.note || "трата")}</div><div class="actions"><button class="ghost" data-edit-exp="${e.id}">Изменить</button><button class="danger" data-del-exp="${e.id}">Удалить</button></div></div>` })),
  ].sort((a, b) => (a.t < b.t ? 1 : -1));
  box.innerHTML = lines.length ? lines.map((x) => x.html).join("") : "Пока пусто.";
  state.payments = payments;
  state.expenses = expenses;
  box.querySelectorAll("[data-edit-pay]").forEach((btn) => btn.onclick = () => openEditPayment(Number(btn.dataset.editPay)));
  box.querySelectorAll("[data-del-pay]").forEach((btn) => btn.onclick = () => removePayment(Number(btn.dataset.delPay), btn.dataset.orderId));
  box.querySelectorAll("[data-edit-exp]").forEach((btn) => btn.onclick = () => openEditExpense(Number(btn.dataset.editExp)));
  box.querySelectorAll("[data-del-exp]").forEach((btn) => btn.onclick = () => removeExpense(Number(btn.dataset.delExp)));
}

async function openMore(kind, keep) {
  state.more = kind;
  if (!keep) render();
  const body = document.getElementById("more-body") || document.getElementById("view");
  if (kind === "clients") {
    const clients = await api("/api/clients");
    body.innerHTML = `<button class="ghost" data-back="1">Назад</button><div class="card" style="margin-top:12px">${clients.map((c) => `<button class="ghost list-btn" data-client="${c.id}"><b>${esc(c.name)}</b><div class="muted">${esc(c.contact || "без контакта")} · долг ${moneyMap(c.stats.debt)}</div></button>`).join("") || "Клиентов нет."}</div>`;
    body.querySelectorAll("[data-client]").forEach((btn) => btn.onclick = () => openClient(Number(btn.dataset.client)));
  }
  if (kind === "orders") {
    state.tab = "orders";
    render();
    return;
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
        <h2>Выходные</h2>
        <div class="actions" id="days-off">${["Пн","Вт","Ср","Чт","Пт","Сб","Вс"].map((name, idx) => `<label><input type="checkbox" data-off="${idx}" ${(s.days_off || []).includes(idx) ? "checked" : ""}> ${name}</label>`).join("")}</div>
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
        <h2>Новая работа</h2>
        <label>Название категории</label><input id="cat_name" placeholder="Новая работа">
        <button class="ghost" id="add-category">Добавить категорию</button>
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
        days_off: [...document.querySelectorAll("[data-off]:checked")].map((el) => Number(el.dataset.off)),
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
    document.getElementById("add-category").onclick = async () => {
      await api("/api/categories", { method: "POST", body: JSON.stringify({
        name: document.getElementById("cat_name").value,
        kind: "income",
      }) });
      toast("Категория добавлена");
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
  return `<option value="">Без клиента</option>` + (state.meta.clients || []).map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
}

function categoryOptions() {
  return (state.meta.categories || []).filter((c) => c.kind === "income").map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
}

let sheetTimer = null;

function openSheet(html) {
  const sheet = document.getElementById("sheet");
  clearTimeout(sheetTimer);
  sheet.classList.remove("hidden");
  sheet.innerHTML = `<div class="panel">${html}<div class="actions"><button class="ghost" id="close-sheet">Закрыть</button></div></div>`;
  requestAnimationFrame(() => sheet.classList.add("open"));
  document.getElementById("close-sheet").onclick = closeSheet;
  sheet.onclick = (e) => { if (e.target === sheet) closeSheet(); };
}

function closeSheet() {
  const sheet = document.getElementById("sheet");
  sheet.classList.remove("open");
  sheetTimer = setTimeout(() => sheet.classList.add("hidden"), 220);
}

async function orderOptions(selected) {
  const orders = await api("/api/orders");
  return `<option value="">Без заказа</option>` + orders.map((o) => `<option value="${o.id}" ${String(o.id) === String(selected || "") ? "selected" : ""}>${esc(o.title)}</option>`).join("");
}

async function openForm(kind) {
  if (kind === "payment") {
    const orders = await orderOptions();
    openSheet(`
      <h2>Новая оплата</h2>
      <label>Клиент</label><select id="f_client">${clientOptions()}</select>
      <label>Или новый клиент</label><input id="f_client_name" placeholder="Имя">
      <label>Заказ</label><select id="f_order">${orders}</select>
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
        order_id: Number(document.getElementById("f_order").value) || null,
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

function ensureMoreBody(kind) {
  state.tab = "more";
  state.more = kind;
  document.getElementById("page-title").textContent = titles.more;
  document.querySelectorAll(".tabs button").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === "more");
  });
  let body = document.getElementById("more-body");
  if (!body) {
    document.getElementById("view").innerHTML = `<div id="more-body"></div>`;
    body = document.getElementById("more-body");
  }
  return body;
}

async function openClient(clientId) {
  const client = await api(`/api/clients/${clientId}`);
  const body = ensureMoreBody("clients");
  body.innerHTML = `
    <button class="ghost" id="back-clients">Назад</button>
    <div class="card" style="margin-top:12px">
      <h2>${esc(client.name)}</h2>
      <div class="muted">${esc(client.contact || "без контакта")}</div>
      <div>${esc(client.notes || "")}</div>
      <div class="muted" style="margin-top:8px">Оплачено: ${moneyMap(client.stats.paid)}</div>
      <div class="muted">Долг: ${moneyMap(client.stats.debt)}</div>
      <div class="actions">
        <button class="ghost" id="edit-client">Изменить</button>
      </div>
    </div>
    <div class="card"><h2>Заказы</h2>${(client.orders || []).map((o) => `<button class="ghost list-btn" data-order="${o.id}"><b>${esc(o.title)}</b><div class="muted">${esc(o.status)} · ${fmt(o.price_amount)} ${esc(o.price_currency)}</div></button>`).join("") || "Заказов нет."}</div>
    <div class="card"><h2>Оплаты</h2>${(client.payments || []).map((p) => `<div class="list-item"><b>${fmt(p.amount)} ${esc(p.currency)}</b><div class="muted">${esc(p.paid_at)} · ${esc(p.purpose || "")}</div></div>`).join("") || "Оплат нет."}</div>
  `;
  document.getElementById("back-clients").onclick = () => openMore("clients");
  body.querySelectorAll("[data-order]").forEach((btn) => btn.onclick = () => { state.more = "orders"; openOrder(Number(btn.dataset.order)); });
  document.getElementById("edit-client").onclick = () => {
    openSheet(`
      <h2>Клиент</h2>
      <label>Имя</label><input id="f_name" value="${esc(client.name)}">
      <label>Контакт</label><input id="f_contact" value="${esc(client.contact || "")}">
      <label>Заметки</label><textarea id="f_notes" rows="3">${esc(client.notes || "")}</textarea>
      <button class="primary" id="save-form">Сохранить</button>
    `);
    document.getElementById("save-form").onclick = async () => {
      await api("/api/clients", { method: "POST", body: JSON.stringify({
        id: client.id,
        name: document.getElementById("f_name").value,
        contact: document.getElementById("f_contact").value,
        notes: document.getElementById("f_notes").value,
      }) });
      closeSheet(); toast("Клиент сохранён"); await loadAll(); openClient(client.id);
    };
  };
}

async function openOrder(orderId) {
  const order = await api(`/api/orders/${orderId}`);
  state.tab = "orders";
  state.more = "menu";
  document.getElementById("page-title").textContent = titles.orders;
  document.querySelectorAll(".tabs button").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === "orders");
  });
  const body = document.getElementById("view");
  body.innerHTML = `
    <button class="ghost" id="back-orders">Назад</button>
    <div class="card" style="margin-top:12px">
      <div class="row"><h2>${esc(order.title)}</h2><span class="pill">${statusName(order.status)}</span></div>
      <div class="muted">${esc(order.client_name || "без клиента")}</div>
      <div>${esc(order.details || "")}</div>
      <div class="muted" style="margin-top:8px">Цена ${fmt(order.price_amount)} ${esc(order.price_currency)} · оплачено ${fmt(order.paid_amount)} · долг ${fmt(order.debt_amount)}</div>
      <div class="muted">Сделано ${fmt(order.quantity_done)} из ${fmt(order.quantity_total)} ${esc(order.unit || "")}</div>
      <div class="actions">
        <button class="primary" id="pay-order">Доплата</button>
        <button class="ghost" id="edit-order">Изменить</button>
        <button class="ghost" id="close-order">${order.status === "done" ? "Открыть снова" : "Закрыть"}</button>
        <button class="danger" id="del-order">Удалить</button>
      </div>
    </div>
    <div class="card"><h2>Календарь заказа</h2>${(order.days || []).map((d) => `<div class="list-item"><div class="row"><b>${esc(d.day)}</b><span>${fmt(d.done_qty)} / ${fmt(d.planned_qty)}</span></div>${Number(d.carried_in) ? `<div class="muted">перенос ${fmt(d.carried_in)}</div>` : ""}<div class="actions"><button class="primary" data-done="${order.id}" data-day="${d.day}" data-qty="${d.planned_qty}">Сделано</button><button class="ghost" data-partial="${order.id}" data-day="${d.day}">Частично</button></div></div>`).join("") || "Дней нет."}</div>
  `;
  document.getElementById("back-orders").onclick = () => { state.tab = "orders"; render(); };
  body.querySelectorAll("[data-done]").forEach((btn) => btn.onclick = async () => {
    await api(`/api/orders/${btn.dataset.done}/progress`, { method: "POST", body: JSON.stringify({ day: btn.dataset.day, done_qty: Number(btn.dataset.qty) }) });
    toast("Отметил выполнение");
    await loadAll();
    openOrder(order.id);
  });
  body.querySelectorAll("[data-partial]").forEach((btn) => btn.onclick = () => openPartial(btn.dataset.partial, btn.dataset.day));
  document.getElementById("close-order").onclick = async () => {
    const status = order.status === "done" ? "open" : "done";
    await api(`/api/orders/${order.id}/status`, { method: "POST", body: JSON.stringify({ status }) });
    toast(status === "done" ? "Заказ закрыт" : "Заказ снова открыт");
    await loadAll();
    openOrder(order.id);
  };
  document.getElementById("pay-order").onclick = async () => {
    await openForm("payment");
    const select = document.getElementById("f_order");
    if (select) select.value = String(order.id);
    const client = document.getElementById("f_client");
    if (client && order.client_id) client.value = String(order.client_id);
  };
  document.getElementById("edit-order").onclick = () => {
    openSheet(`
      <h2>Заказ</h2>
      <label>Название</label><input id="f_title" value="${esc(order.title)}">
      <label>Что сделать</label><textarea id="f_details" rows="3">${esc(order.details || "")}</textarea>
      <label>Цена</label><input id="f_price" type="number" value="${order.price_amount}">
      <label>Валюта</label><select id="f_currency">${currencyOptions(order.price_currency)}</select>
      <label>Объём</label><input id="f_qty" type="number" value="${order.quantity_total}">
      <label>В день</label><input id="f_daily" type="number" value="${order.daily_quota}">
      <label>Старт</label><input id="f_start" type="date" value="${order.start_date || ""}">
      <label>Срок</label><input id="f_due" type="date" value="${order.due_date || ""}">
      <button class="primary" id="save-form">Сохранить</button>
    `);
    document.getElementById("save-form").onclick = async () => {
      await api(`/api/orders/${order.id}`, { method: "POST", body: JSON.stringify({
        title: document.getElementById("f_title").value,
        details: document.getElementById("f_details").value,
        price_amount: Number(document.getElementById("f_price").value || 0),
        price_currency: document.getElementById("f_currency").value,
        quantity_total: Number(document.getElementById("f_qty").value || 0),
        daily_quota: Number(document.getElementById("f_daily").value || 0),
        unit: order.unit,
        start_date: document.getElementById("f_start").value,
        due_date: document.getElementById("f_due").value,
        client_id: order.client_id,
        category_id: order.category_id,
        same_day: !(Number(document.getElementById("f_daily").value) > 0 && Number(document.getElementById("f_qty").value) > Number(document.getElementById("f_daily").value)),
      }) });
      closeSheet(); toast("Заказ обновлён"); await loadAll(); openOrder(order.id);
    };
  };
  document.getElementById("del-order").onclick = async () => {
    if (!confirm("Удалить этот заказ? Оплаты останутся без привязки.")) return;
    await api(`/api/orders/${order.id}`, { method: "DELETE" });
    toast("Заказ удалён");
    await loadAll();
    state.tab = "orders";
    render();
  };
}

async function openEditPayment(paymentId) {
  const payment = (state.payments || []).find((item) => item.id === paymentId);
  if (!payment) return;
  const orders = await orderOptions(payment.order_id);
  openSheet(`
    <h2>Оплата</h2>
    <label>Клиент</label><select id="f_client">${clientOptions()}</select>
    <label>Заказ</label><select id="f_order">${orders}</select>
    <label>Сумма</label><input id="f_amount" type="number" value="${payment.amount}">
    <label>Валюта</label><select id="f_currency">${currencyOptions(payment.currency)}</select>
    <label>Зачем</label><input id="f_purpose" value="${esc(payment.purpose || "")}">
    <label><input id="f_prepay" type="checkbox" ${payment.is_prepay ? "checked" : ""}> Предоплата</label>
    <label>Дата</label><input id="f_date" type="date" value="${payment.paid_at}">
    <button class="primary" id="save-form">Сохранить</button>
  `);
  if (payment.client_id) document.getElementById("f_client").value = String(payment.client_id);
  document.getElementById("save-form").onclick = async () => {
    await api(`/api/payments/${payment.id}`, { method: "POST", body: JSON.stringify({
      amount: Number(document.getElementById("f_amount").value),
      currency: document.getElementById("f_currency").value,
      purpose: document.getElementById("f_purpose").value,
      paid_at: document.getElementById("f_date").value,
      client_id: Number(document.getElementById("f_client").value) || null,
      order_id: Number(document.getElementById("f_order").value) || null,
      is_prepay: document.getElementById("f_prepay").checked,
      note: payment.note || "",
    }) });
    closeSheet(); toast("Оплата обновлена"); await loadAll(); fillHistory();
  };
}

function openEditExpense(expenseId) {
  const expense = (state.expenses || []).find((item) => item.id === expenseId);
  if (!expense) return;
  openSheet(`
    <h2>Трата</h2>
    <label>Конверт</label>
    <select id="f_env"><option value="life">Жизнь</option><option value="wants">Хотелки</option><option value="work">Работа</option></select>
    <label>Сумма</label><input id="f_amount" type="number" value="${expense.amount}">
    <label>Валюта</label><select id="f_currency">${currencyOptions(expense.currency)}</select>
    <label>Категория</label><input id="f_cat" value="${esc(expense.category || "")}">
    <label>Дата</label><input id="f_date" type="date" value="${expense.spent_at}">
    <button class="primary" id="save-form">Сохранить</button>
  `);
  document.getElementById("f_env").value = expense.envelope;
  document.getElementById("save-form").onclick = async () => {
    await api(`/api/expenses/${expense.id}`, { method: "POST", body: JSON.stringify({
      envelope: document.getElementById("f_env").value,
      amount: Number(document.getElementById("f_amount").value),
      currency: document.getElementById("f_currency").value,
      category: document.getElementById("f_cat").value,
      note: expense.note || "",
      spent_at: document.getElementById("f_date").value,
    }) });
    closeSheet(); toast("Трата обновлена"); await loadAll(); fillHistory();
  };
}

async function shiftMonth(delta) {
  const [year, month] = (state.calMonth || state.meta.today.slice(0, 7)).split("-").map(Number);
  const next = new Date(year, month - 1 + delta, 1);
  state.calMonth = `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, "0")}`;
  const bounds = monthBounds(state.calMonth);
  await loadCalendar();
  if (!state.selectedDay || state.selectedDay.slice(0, 7) !== state.calMonth) {
    state.selectedDay = state.calMonth === state.meta.today.slice(0, 7) ? state.meta.today : bounds.start;
  }
  render();
}

async function removeExpense(expenseId) {
  if (!confirm("Удалить эту трату?")) return;
  await api(`/api/expenses/${expenseId}`, { method: "DELETE" });
  toast("Трата удалена");
  await loadAll();
  if (state.tab === "money") fillHistory();
}

async function removePayment(paymentId, orderId) {
  if (!confirm("Удалить эту оплату?")) return;
  let dropOrder = false;
  if (orderId) {
    dropOrder = confirm("Убрать связанный заказ из календаря тоже?");
  }
  const result = await api(`/api/payments/${paymentId}?drop_order=${dropOrder ? "true" : "false"}`, { method: "DELETE" });
  toast(result.removed_order ? "Оплата и заказ удалены" : "Оплата удалена");
  await loadAll();
  if (state.tab === "money") fillHistory();
}

function pickMime() {
  const types = ["audio/ogg;codecs=opus", "audio/mp4", "audio/webm;codecs=opus", "audio/webm"];
  if (!window.MediaRecorder) return "";
  return types.find((type) => MediaRecorder.isTypeSupported(type)) || "";
}

async function openVoice() {
  openSheet(`
    <h2>Голос</h2>
    <div class="muted" id="voice-status">Нажмите запись и скажите, что внести.</div>
    <button class="primary" id="voice-toggle">Запись</button>
    <label>Или напишите текстом</label>
    <textarea id="voice-text" rows="3" placeholder="Вася скинул 100 USDT за инвайт"></textarea>
    <button class="ghost" id="voice-parse">Разобрать текст</button>
  `);
  let recorder = null;
  let chunks = [];
  let stream = null;
  const status = document.getElementById("voice-status");
  const toggle = document.getElementById("voice-toggle");
  toggle.onclick = async () => {
    if (recorder && recorder.state === "recording") {
      recorder.stop();
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      status.textContent = "Микрофон недоступен. Разрешите доступ или напишите текстом.";
      return;
    }
    const mime = pickMime();
    chunks = [];
    recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
    recorder.onstop = async () => {
      stream.getTracks().forEach((track) => track.stop());
      toggle.textContent = "Запись";
      status.textContent = "Разбираю…";
      const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
      const form = new FormData();
      const ext = (blob.type.includes("mp4") || blob.type.includes("m4a")) ? "m4a" : blob.type.includes("ogg") ? "ogg" : "webm";
      form.append("file", blob, `voice.${ext}`);
      try {
        const draft = await api("/api/ai/voice", { method: "POST", body: form });
        showDraft(draft);
      } catch (err) {
        status.textContent = err.message;
      }
    };
    recorder.start();
    toggle.textContent = "Стоп";
    status.innerHTML = `<span class="rec">Идёт запись…</span>`;
    setTimeout(() => { if (recorder && recorder.state === "recording") recorder.stop(); }, 60000);
  };
  document.getElementById("voice-parse").onclick = async () => {
    const text = document.getElementById("voice-text").value.trim();
    if (!text) return toast("Напишите, что внести");
    status.textContent = "Разбираю…";
    try {
      showDraft(await api("/api/ai/parse", { method: "POST", body: JSON.stringify({ text }) }));
    } catch (err) {
      status.textContent = err.message;
    }
  };
}

function draftLines(draft) {
  const lines = [];
  if (draft.client_name) lines.push(`Клиент: ${draft.client_name}`);
  if (draft.heard_client_name && draft.heard_client_name !== draft.client_name) {
    lines.push(`Услышал имя: ${draft.heard_client_name}`);
  }
  const payment = draft.payment;
  if (payment) lines.push(`Оплата: ${payment.amount} ${payment.currency || ""} — ${payment.purpose || "без описания"}`);
  const order = draft.order;
  if (order) {
    lines.push(`Заказ: ${order.title || ""}`);
    if (order.quantity_total) lines.push(`Объём: ${order.quantity_total} ${order.unit || ""}, в день ${order.daily_quota || "—"}`);
  }
  const expense = draft.expense;
  if (expense) lines.push(`Трата: ${expense.amount} ${expense.currency || ""} — ${expense.category || expense.note || ""}`);
  const progress = draft.progress;
  if (progress) lines.push(`Прогресс: ${progress.done_qty}`);
  return lines;
}

function showDraft(draft) {
  state.draft = draft;
  const match = draft.client_match || {};
  const candidates = (!match.confident && draft.heard_client_name) ? (match.candidates || []) : [];
  openSheet(`
    <h2>Проверьте запись</h2>
    <label>Что услышал</label>
    <textarea id="draft-text" rows="3">${esc(draft.transcript || "")}</textarea>
    <div class="muted">${draftLines(draft).map((line) => esc(line)).join("<br>")}</div>
    ${candidates.map((client) => `<button class="ghost" data-pick-client="${client.id}" style="width:100%;margin-top:8px">Клиент: ${esc(client.name)}</button>`).join("")}
    <button class="primary" id="draft-save">Записать</button>
    <button class="ghost" id="draft-reparse">Переразобрать текст</button>
  `);
  document.querySelectorAll("[data-pick-client]").forEach((btn) => btn.onclick = () => {
    const client = candidates.find((item) => String(item.id) === btn.dataset.pickClient);
    if (!client) return;
    state.draft.client_id = client.id;
    state.draft.client_name = client.name;
    state.draft.client_match = { confident: true, candidates: [] };
    showDraft(state.draft);
  });
  document.getElementById("draft-reparse").onclick = async () => {
    const text = document.getElementById("draft-text").value.trim();
    if (!text) return;
    try {
      showDraft(await api("/api/ai/parse", { method: "POST", body: JSON.stringify({ text }) }));
    } catch (err) {
      toast(err.message);
    }
  };
  document.getElementById("draft-save").onclick = async () => {
    const text = document.getElementById("draft-text").value.trim();
    try {
      if (text && text !== (state.draft.transcript || "")) {
        const picked = state.draft.client_id;
        state.draft = await api("/api/ai/parse", { method: "POST", body: JSON.stringify({ text }) });
        if (picked) state.draft.client_id = picked;
      }
      await api("/api/ai/apply", { method: "POST", body: JSON.stringify(state.draft) });
      closeSheet();
      toast("Записал");
      await loadAll();
    } catch (err) {
      toast(err.message);
    }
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
document.getElementById("btn-voice").onclick = () => openVoice().catch((e) => toast(e.message));

loadAll().catch((e) => {
  document.getElementById("view").innerHTML = `<div class="card">Не удалось открыть учёт: ${e.message}</div>`;
});
