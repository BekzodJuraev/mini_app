// Mount inside the doctor's cabinet. Call the returned function on navigation or account change.
let loading;
function loadWidget() {
  if (window.PayoutsData) return Promise.resolve();
  if (!loading) {
    loading = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://yookassa.ru/payouts-data/3.1.0/widget.js";
      script.onload = resolve;
      script.onerror = () => { loading = null; reject(new Error("Виджет ЮKassa недоступен.")); };
      document.head.append(script);
    });
  }
  return loading;
}

export function mountDoctorWithdrawal(root, {apiBase = "/api", onBalance = () => {}} = {}) {
  const max = window.WebApp?.initData;
  const data = max || window.Telegram?.WebApp?.initData;
  if (!data) {
    root.textContent = "Откройте кабинет врача в Telegram или MAX.";
    return () => {};
  }
  const endpoint = apiBase.replace(/\/$/, "") + "/doctor/withdraw";
  const auth = (max ? "MAX " : "Telegram ") + data;
  const money = value => value.toLocaleString("ru-RU") + " ₽";
  const cardId = "payout-" + crypto.randomUUID();
  const controller = new AbortController();
  let timer, widget, pending, account, stopped = false, sending = false, generation = 0;
  root.innerHTML = `
    <section class="mv-payout" aria-label="Вывод средств">
      <style>
        .mv-payout{font:16px/1.45 system-ui,sans-serif;color:#172b43;background:white;max-width:490px;margin:auto;padding:18px;border-radius:18px}
        .mv-payout h2,.mv-payout h3{margin:0 0 12px;font-size:19px}
        .mv-payout h3{margin-top:26px;font-size:16px}
        .mv-payout small{color:#536478;display:block}
        .mv-payout strong{display:block;font-size:27px;margin:2px 0}
        .mv-payout input,.mv-payout button{box-sizing:border-box;width:100%;padding:13px;border-radius:12px;font:inherit;margin:8px 0}
        .mv-payout input{border:1px solid #becddd;color:inherit;background:white}
        .mv-payout button{border:0;background:#1865d1;color:white;font-weight:600;cursor:pointer}
        .mv-payout button:disabled{opacity:.55;cursor:default}
        .mv-payout button.secondary{color:#125cbe;background:#edf5ff}
        .mv-payout article{display:flex;justify-content:space-between;align-items:center;gap:10px;border-top:1px solid #e1e8f0;padding:12px 0}
        .mv-payout [role=status]{font-size:14px;color:#364f6d;white-space:pre-line}
        .mv-payout form{margin-top:18px}
      </style>
      <h2>Вывод средств</h2>
      <small data-mode></small><small>Доступно для вывода</small>
      <strong data-available>—</strong><small data-reserve></small>
      <form hidden>
        <label>Сумма в рублях<input type="number" inputmode="numeric" min="5" step="1" required></label>
        <button>Перейти к вводу карты</button>
      </form>
      <div id="${cardId}"></div>
      <p role="status" aria-live="polite"></p>
      <button data-submit hidden>Подтвердить выплату</button>
      <button data-back class="secondary" hidden>Изменить сумму или карту</button>
      <button data-refresh class="secondary" hidden>Проверить статус</button>
      <h3>История вывода</h3><div data-history></div>
    </section>`;
  const el = selector => root.querySelector(selector);
  const form = el("form"), amount = el("input"), status = el("[role=status]");
  const confirm = el("[data-submit]"), back = el("[data-back]"), refresh = el("[data-refresh]");
  const card = el("#" + cardId);
  function clearWidget() {
    generation++;
    widget?.clearListeners();
    widget = null;
    card.replaceChildren();
  }
  async function request(path = "", body) {
    const result = await fetch(endpoint + path, {
      method: body ? "POST" : "GET", cache: "no-store", redirect: "error",
      signal: controller.signal,
      headers: {Authorization: auth, "Content-Type": "application/json"},
      body: body ? JSON.stringify(body) : undefined,
    });
    const json = await result.json();
    if (!result.ok && !(result.status === 422 && json.transaction)) {
      const err = new Error(json.message || json.detail || "Проверьте данные и повторите попытку.");
      err.declined = [400, 403, 409].includes(result.status);
      throw err;
    }
    return json;
  }
  function balances(info) {
    el("[data-available]").textContent = money(info.available_balance);
    el("[data-reserve]").textContent = "В обработке " + money(info.reserved_balance);
    amount.max = Math.min(500000, info.available_balance);
    onBalance(info.available_balance);
  }
  async function reload() {
    if (stopped || sending) return;
    clearTimeout(timer);
    refresh.disabled = true;
    try {
      let info = await request();
      const active = info.withdrawals.filter(row => row.status === "processing" && row.request_id);
      if (active.length) {
        for (const row of active) await request("/" + row.id);
        info = await request();
      }
      if (stopped) return;
      account = info.account_id;
      el("[data-mode]").textContent = info.test_mode ? "Тестовый режим · без перевода денег" : "";
      balances(info);
      const list = el("[data-history]");
      list.replaceChildren();
      if (!info.withdrawals.length) list.textContent = "Выплат пока нет";
      for (const row of info.withdrawals) {
        const line = document.createElement("article");
        const label = document.createElement("div"), meta = document.createElement("small");
        label.textContent = row.short_masked_card || "Банковская карта";
        meta.textContent = row.date_display + " · " + row.status_display;
        label.append(meta);
        line.append(label, document.createTextNode(row.amount_display));
        list.append(line);
      }
      if (pending) {
        const row = info.withdrawals.find(item => item.request_id === pending.request_id);
        if (row) {
          pending = null;
          confirm.hidden = true;
          status.textContent = row.status_display;
        }
      }
      const waiting = info.withdrawals.some(row => row.status === "processing" && row.request_id);
      form.hidden = Boolean(pending || waiting || !account || info.available_balance < 5);
      refresh.hidden = !waiting && !pending;
      if (!account) status.textContent = "Выплаты пока не настроены.";
      else if (waiting) {
        status.textContent = "Проверяем перевод в ЮKassa. Сумма зарезервирована.";
        timer = setTimeout(reload, 10000);
      } else if (info.available_balance < 5 && !status.textContent) {
        status.textContent = "Минимальная сумма выплаты — 5 ₽.";
      }
    } catch (error) {
      if (stopped) return;
      status.textContent = error.message;
      refresh.hidden = false;
    } finally { refresh.disabled = false; }
  }
  form.onsubmit = async event => {
    event.preventDefault();
    if (form.hidden || !form.reportValidity()) return;
    const value = amount.valueAsNumber, current = ++generation;
    form.hidden = true;
    back.hidden = false;
    status.textContent = "Загружаем защищённую форму ЮKassa…";
    try {
      await loadWidget();
      if (stopped || current !== generation) return;
      widget = new window.PayoutsData({
        type: "payout", account_id: account,
        success_callback: result => {
          if (stopped || current !== generation || !result.payout_token) return;
          clearWidget();
          pending = {request_id: crypto.randomUUID(), amount: value, payout_token: result.payout_token};
          status.textContent = "Перевести " + money(value) + " на карту •••• " + result.last4 + "?";
          confirm.textContent = "Подтвердить выплату";
          confirm.hidden = false;
        },
        error_callback: () => {
          if (!stopped && current === generation) status.textContent = "Не удалось проверить карту. Попробуйте другую карту.";
        },
      });
      status.textContent = "Введите номер карты в форме ЮKassa.";
      widget.render(cardId);
    } catch { if (!stopped && current === generation) status.textContent = "Не удалось открыть форму ЮKassa."; }
  };
  back.onclick = () => {
    if (sending) return;
    clearWidget();
    pending = null;
    back.hidden = confirm.hidden = true;
    status.textContent = "";
    form.hidden = false;
  };
  confirm.onclick = async () => {
    if (sending || !pending) return;
    sending = confirm.disabled = back.hidden = true;
    status.textContent = "Отправляем выплату…";
    try {
      const info = await request("", pending);
      if (stopped) return;
      pending = null;
      confirm.hidden = true;
      status.textContent = info.message;
      balances(info);
    } catch (error) {
      if (stopped) return;
      if (error.declined) {
        pending = null;
        confirm.hidden = true;
        status.textContent = error.message;
      } else {
        status.textContent = "Проверьте историю. При повторе используется та же операция.";
        confirm.textContent = "Повторить запрос";
      }
    } finally { sending = confirm.disabled = false; }
    await reload();
  };
  refresh.onclick = reload;
  reload();
  return () => {
    stopped = true;
    controller.abort();
    clearTimeout(timer);
    pending = null;
    clearWidget();
    root.replaceChildren();
  };
}
