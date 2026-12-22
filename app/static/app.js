const $ = (s) => document.querySelector(s),
  screenEl = $("#screen"),
  modal = $("#modal"),
  form = $("#form");
const esc = (v) =>
  String(v)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const money = (v) =>
  (v / 100).toLocaleString("ru-RU", { maximumFractionDigits: 2 }) + " ₽";
const cents = (v) => Math.round(Number(v) * 100);
const today = new Date().toLocaleDateString("sv-SE");
let month = today.slice(0, 7),
  tab = 0,
  state,
  write,
  serial = 0;
const titles = ["Обзор", "Операции", "Счета и цели", "План", "Семья", "За год"];
const categories = [
  "Продукты",
  "Жильё",
  "Транспорт",
  "Кафе",
  "Здоровье",
  "Развлечения",
  "Связь",
  "Зарплата",
  "Другое",
];
const empty = (t) => `<p class="empty">${t}</p>`;
const btn = (a, t, c = "") =>
  `<button type="button" class="${c}" data-action="${a}">${t}</button>`;
const field = (
  key,
  label,
  type = "text",
  value = "",
  attrs = 'required maxlength="48"',
) =>
  `<label>${label}<input name="${key}" type="${type}" value="${esc(value)}" ${attrs}></label>`;
const amount = (key = "amount", label = "Сумма, ₽", value = "", min = "0.01") =>
  field(
    key,
    label,
    "number",
    value,
    `min="${min}" max="10000000000" step="0.01" required`,
  );
const options = (key, label, values) =>
  `<label>${label}<select name="${key}">${values.map(([id, text]) => `<option value="${id}">${esc(text)}</option>`).join("")}</select></label>`;
function notice(t) {
  let el = $("#toast");
  el.textContent = t;
  el.hidden = false;
  clearTimeout(notice.timer);
  notice.timer = setTimeout(() => (el.hidden = true), 4000);
}
async function api(path, body, method = body ? "POST" : "GET") {
  const r = await fetch("/api/" + path, {
    method,
    headers: { "Content-Type": "application/json", "X-Budget": "1" },
    body: JSON.stringify(body),
  });
  if (r.status === 401 && path !== "login") {
    modal.close();
    welcome();
    return null;
  }
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Проверьте заполнение полей",
    );
  return data;
}
function welcome() {
  state = null;
  tab = 0;
  month = today.slice(0, 7);
  $("#user").innerHTML = "";
  screenEl.innerHTML = `<section class="auth"><h1>Семейный бюджет</h1><p class="muted">Общие расходы, лимиты и накопления в одном месте.</p>${btn("demo", "Открыть демобюджет", "primary")}${btn("register", "Создать бюджет или присоединиться")}${btn("login", "Войти", "link")}<p class="muted">В деморежиме используются вымышленные данные. После выхода вернуться к ним нельзя.</p></section>`;
}
function openForm(title, html, save, submit = "Сохранить") {
  form.innerHTML = `<div class="line"><h2>${title}</h2>${btn("close", "Закрыть", "link")}</div>${html}<p class="error"></p>${save ? `<button class="primary">${submit}</button>` : ""}`;
  form.onsubmit = async (ev) => {
    ev.preventDefault();
    if (!save) return;
    const b = ev.submitter;
    if (b) b.disabled = true;
    try {
      if ((await save(Object.fromEntries(new FormData(form)))) === false)
        return;
      modal.close();
      await load();
    } catch (e) {
      if (modal.open) $("#form .error").textContent = e.message;
      else notice(e.message);
    } finally {
      if (b) b.disabled = false;
    }
  };
  modal.showModal();
}
function authenticate(reg) {
  openForm(
    reg ? "Регистрация" : "Вход",
    (reg ? field("name", "Ваше имя") : "") +
      field(
        "login",
        "Логин",
        "text",
        "",
        'required minlength="3" maxlength="80"',
      ) +
      field(
        "password",
        "Пароль",
        "password",
        "",
        'required minlength="8" maxlength="128" placeholder="Минимум 8 символов"',
      ) +
      (reg
        ? field("family", "Название новой семьи", "text", "Моя семья") +
          field(
            "invite",
            "Код приглашения, если есть",
            "text",
            "",
            'maxlength="64"',
          ) +
          "<small>С кодом вы присоединитесь к существующей семье.</small>"
        : ""),
    (d) => api(reg ? "register" : "login", d),
    reg ? "Создать аккаунт" : "Войти",
  );
}
async function load() {
  const seq = ++serial;
  let d = await api("dashboard?month=" + month);
  if (!d || seq !== serial) return;
  if (
    d.role !== "viewer" &&
    d.salaries.some(
      (r) =>
        r.next_month.slice(0, 7) <
        +d.today.slice(0, 4) + 1 + d.today.slice(4, 7),
    )
  ) {
    await api("salaries/extend", {});
    d = await api("dashboard?month=" + month);
    if (!d || seq !== serial) return;
  }
  state = d;
  write = d.role !== "viewer";
  render();
}
const acc = (id) => state.accounts.find((a) => a.id === id).name;
function rows(items) {
  return (
    items
      .map(
        (e) =>
          `<div class="row"><b class="icon ${e.kind}">${{ income: "+", expense: "−", transfer: "⇄" }[e.kind]}</b><div class="grow"><b>${esc(e.note || e.category)}</b><br><small>${e.day.slice(8)}.${e.day.slice(5, 7)} · ${esc(e.kind === "transfer" ? acc(e.account) + " → " + acc(e.destination) : e.category + " · " + acc(e.account))} · ${esc(state.people[e.author])}</small></div><b class="${e.kind}">${e.kind === "income" ? "+" : e.kind === "expense" ? "−" : ""}${money(e.amount)}</b>${e.receipt ? btn("details:" + e.id, "Чек", "link") : ""}${write && e.planned ? btn("pay:" + e.id, "Провести") : ""}${write && tab !== 0 ? btn("edit:" + e.id, "Изменить", "link") + btn("delete:" + e.id, "Удалить", "link") : ""}</div>`,
      )
      .join("") || empty("Операций за этот месяц нет.")
  );
}
function progress(val, total, color) {
  return `<div class="track"><div style="width:${Math.min(100, (100 * val) / total)}%;background:${color}"></div></div>`;
}
function budgets() {
  return (
    `<section><div class="line"><h2>Расходы и лимиты</h2>${write ? btn("limit", "+ Лимит", "link") : ""}</div>` +
    state.categories
      .map(
        (c, i) =>
          `<div class="cat"><div class="line"><b>${write ? btn("limit:" + i, esc(c.name), "link") : esc(c.name)}</b><span>${money(c.spent)} <small>/ ${c.limit ? money(c.limit) : "нет лимита"}</small></span></div>${c.limit ? progress(c.spent, c.limit, c.spent > c.limit ? "#d85c37" : ["#1f9a86", "#e5aa54", "#7985cb", "#5799cd"][i % 4]) : ""}${c.limit && c.spent > c.limit ? `<small class="expense">Превышение на ${money(c.spent - c.limit)}</small>` : ""}</div>`,
      )
      .join("") +
    (state.categories.length
      ? ""
      : empty("Установите первый лимит на месяц.")) +
    "</section>"
  );
}
function accounts(goals) {
  return (
    `<section><div class="line"><h2>${goals ? "Накопления" : "Счета"}</h2>${write ? btn(goals ? "goal" : "account", goals ? "+ Цель" : "+ Счёт", "link") : ""}</div>` +
    (state.accounts
      .filter((a) => !!a.target === goals)
      .map(
        (a) =>
          `<div class="cat"><div class="line"><b>${esc(a.name)}</b><b>${money(a.balance)}</b></div>${goals ? progress(a.balance, a.target, "#7985cb") + `<small>${Math.floor((a.balance / a.target) * 100)}% из ${money(a.target)}</small>` : ""}</div>`,
      )
      .join("") || empty("Добавьте цель и пополняйте её переводами.")) +
    "</section>"
  );
}
function render() {
  const d = state,
    actual = d.entries.filter((e) => !e.planned),
    plans = d.entries.filter((e) => e.planned).reverse();
  $("#user").innerHTML =
    `${d.demo ? '<span class="tag">Демо</span>' : ""}<span class="muted">${esc(d.name)}</span>${btn("logout", "Выйти", "link")}`;
  const title = new Date(month + "-01T12:00")
    .toLocaleDateString("ru", { month: "long", year: "numeric" })
    .replace(" г.", "");
  const head = `<div class="line top"><h1>${esc(d.family)}</h1><div class="actions">${btn("prev", "←")}${btn("now", tab === 5 ? month.slice(0, 4) : title)}${btn("next", "→")}${write ? btn("add", "+ Операция", "primary") : ""}</div></div>
 <nav>${titles.map((t, i) => btn("tab:" + i, t + (i === 3 && plans.length ? " · " + plans.length : ""), tab === i ? "active" : "")).join("")}</nav>`;
  const stats = `<div class="stats">${[
    ["Доступно сейчас", d.available],
    ["Доходы за месяц", d.income, "income"],
    ["Расходы за месяц", d.expense, "expense"],
    ["Прогноз на конец месяца", d.forecast],
  ]
    .map(
      ([l, v, c]) =>
        `<section><small>${l}</small><strong class="${c || ""}">${v === null ? "—" : money(v)}</strong></section>`,
    )
    .join("")}</div>`;
  const max = Math.max(1, ...d.daily);
  const graph = `<section><div class="line"><h2>Расходы по дням</h2><small>Пик · ${money(max === 1 ? Math.max(...d.daily) : max)}</small></div><div class="chart">${d.daily.map((v, i) => `<div class="bar" title="${i + 1} · ${money(v)}" style="height:${v ? Math.max(3, (100 * v) / max) : 0}%"><span>${[1, 5, 10, 15, 20, 25, 30].includes(i + 1) ? i + 1 : ""}</span></div>`).join("")}</div></section>`;
  let body;
  if (tab === 0)
    body = `<div class="grid"><div class="stack">${graph}<section><div class="line"><h2>Последние операции</h2>${btn("tab:1", "Все →", "link")}</div>${rows(actual.slice(0, 5))}</section></div><div class="stack">${budgets()}${accounts(true)}</div></div>`;
  if (tab === 1)
    body = `<section><div class="line"><h2>Операции за месяц</h2><div class="actions">${write ? btn("bank", "Выписка банка", "primary") + btn("import", "Импорт CSV") : ""}${btn("csv", "Скачать CSV")}</div></div><br><input id="filter" placeholder="Поиск по категории, счёту или описанию"><div id="list">${rows(actual)}</div></section>`;
  if (tab === 2)
    body = `<div class="cols">${accounts(false)}${accounts(true)}</div><p class="empty">Счета целей исключены из доступного остатка. Для пополнения выберите перевод.</p>`;
  if (tab === 3)
    body = `<div class="grid"><section><div class="line"><h2>План на месяц</h2>${write ? btn("plan", "+ Запланировать") : ""}</div><p class="muted">Прогноз учитывает текущий остаток и все открытые операции до конца выбранного месяца, включая просроченные. Лимиты отдельно не вычитаются. При проведении ставится сегодняшняя дата.</p>${rows(plans)}</section>${budgets()}</div>`;
  if (tab === 4)
    body = `<section><h2>Участники</h2><p class="empty">${Object.values(d.people).map(esc).join(", ")}</p>Ваша роль — ${{ owner: "владелец", member: "участник", viewer: "наблюдатель" }[d.role]}<p class="muted">Участники могут менять общий бюджет, наблюдатели видят все данные без права изменений.</p><br>${d.demo ? "Приглашения доступны после регистрации." : d.role === "owner" ? btn("invite:member", "Пригласить участника") + " " + btn("invite:viewer", "Пригласить наблюдателя") : ""}</section>`;
  if (tab === 3) body = salaryPanel() + body;
  screenEl.innerHTML = head + (tab === 5 ? yearView(d.annual) : stats + body);
  if (tab === 1)
    $("#filter").oninput = (e) => {
      const q = e.target.value.toLowerCase();
      $("#list").innerHTML = rows(
        actual.filter((i) =>
          [
            i.category,
            i.note,
            acc(i.account),
            i.destination ? acc(i.destination) : "",
          ]
            .join(" ")
            .toLowerCase()
            .includes(q),
        ),
      );
    };
}
function category(v = "") {
  return (
    field(
      "category",
      "Категория",
      "text",
      v,
      'required maxlength="48" list="categories"',
    ) +
    `<datalist id="categories">${[...new Set([...categories, ...state.categories.map((c) => c.name)])].map((c) => `<option value="${esc(c)}"></option>`).join("")}</datalist>`
  );
}
function operation(plan, existing = null) {
  const accounts = state.accounts.map((a) => [a.id, a.name]);
  const date = month === state.today.slice(0, 7) ? state.today : month + "-01";
  openForm(
    existing?.id ? "Изменить операцию" : "Новая операция",
    options("kind", "Тип", [
      ["expense", "Расход"],
      ["income", "Доход"],
      ["transfer", "Перевод"],
    ]) +
      amount() +
      options("account", "Счёт", accounts) +
      options("destination", "Куда", accounts) +
      category("Продукты") +
      field("note", "Комментарий", "text", "", 'maxlength="140"') +
      field("day", "Дата", "date", date) +
      `<label class="actions"><input type="checkbox" name="planned" ${plan || date > state.today ? "checked" : ""}> Запланировано</label>`,
    async (d) => {
      await api(
        existing?.id ? "entries/" + existing.id : "entries",
        {
          ...d,
          account: +d.account,
          amount: cents(d.amount),
          destination: d.kind === "transfer" ? +d.destination : null,
          category: d.kind === "transfer" ? "Перевод" : d.category,
          planned: !!d.planned,
        },
        existing?.id ? "PUT" : "POST",
      );
      month = d.day.slice(0, 7);
      tab = d.planned ? 3 : existing ? 1 : 0;
    },
  );
  const f = form.elements;
  f.kind.onchange = () => {
    const transfer = f.kind.value === "transfer";
    f.destination.parentElement.hidden = !transfer;
    f.category.parentElement.hidden = transfer;
    f.category.disabled = transfer;
    f.category.value = f.kind.value === "income" ? "Зарплата" : "Продукты";
    if (accounts.length > 1)
      f.destination.value = accounts.find((a) => a[0] !== +f.account.value)[0];
  };
  if (existing?.kind) f.kind.value = existing.kind;
  f.kind.onchange();
  if (existing) {
    for (const key of ["account", "destination", "category", "note", "day"])
      if (existing[key] != null) f[key].value = existing[key];
    f.amount.value = existing.amount / 100;
    f.planned.checked = !!existing.planned;
  }
}
function csv() {
  const lines = [
    ["Дата", "Тип", "Счёт", "Куда", "Категория", "Сумма (руб.)", "Комментарий"],
    ...state.entries
      .filter((e) => !e.planned)
      .map((e) => [
        e.day,
        e.kind,
        acc(e.account),
        e.destination ? acc(e.destination) : "",
        e.category,
        (e.amount / 100).toFixed(2).replace(".", ","),
        e.note,
      ]),
  ];
  const content = lines
    .map((row) =>
      row
        .map(
          (x) =>
            '"' +
            (/^[\s]*[=+@-]/.test(x) ? "'" : "") +
            x.replaceAll('"', '""') +
            '"',
        )
        .join(";"),
    )
    .join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(["\uFEFF", content], { type: "text/csv" }),
  );
  a.download = "budget-" + month + ".csv";
  a.click();
  URL.revokeObjectURL(a.href);
}
document.addEventListener("click", async (ev) => {
  const b = ev.target.closest("[data-action]");
  if (!b) return;
  const [action, id] = b.dataset.action.split(":");
  b.disabled = true;
  try {
    switch (action) {
      case "details":
        return openForm(
          "Исходный чек",
          receiptInfo(state.entries.find((e) => e.id === +id).receipt),
        );
      case "bank":
        return upload();
      case "edit": {
        const e = state.entries.find((x) => x.id === +id);
        return operation(e.planned, e);
      }
      case "salary":
        return salaryForm();
      case "cancelSalary":
        if (!confirm("Убрать расписание и все непроведённые выплаты по нему?"))
          return;
        await api("salaries/" + id, undefined, "DELETE");
        break;
      case "close":
        return modal.close();
      case "login":
      case "register":
        return authenticate(action === "register");
      case "demo":
        await api("demo", {});
        break;
      case "logout":
        await api("logout", {});
        return welcome();
      case "tab":
        tab = +id;
        break;
      case "prev":
      case "next": {
        const t = new Date(month + "-01T00:00Z");
        t.setUTCMonth(
          t.getUTCMonth() + (tab === 5 ? 12 : 1) * (action === "prev" ? -1 : 1),
        );
        month = t.toISOString().slice(0, 7);
        break;
      }
      case "now":
        month = state.today.slice(0, 7);
        break;
      case "import":
        return importFile();
      case "csv":
        return csv();
      case "pay":
        await api("entries/" + id + "/confirm", {});
        month = state.today.slice(0, 7);
        tab = 1;
        break;
      case "delete":
        if (!confirm("Удалить операцию и пересчитать остаток?")) return;
        await api("entries/" + id, undefined, "DELETE");
        break;
      case "add":
      case "plan":
        return operation(action === "plan");
      case "limit": {
        const c = state.categories[id];
        return openForm(
          "Лимит на " + month,
          category(c?.name) +
            amount("amount", "Лимит, ₽ (0 — снять)", c ? c.limit / 100 : "", 0),
          (d) => api("limits", { month, ...d, amount: cents(d.amount) }, "PUT"),
        );
      }
      case "account":
      case "goal": {
        const goal = action === "goal";
        return openForm(
          goal ? "Новая цель" : "Новый счёт",
          field("name", "Название") +
            amount("initial", "Уже есть, ₽", 0, 0) +
            (goal ? amount("target", "Нужно накопить, ₽") : ""),
          (d) =>
            api("accounts", {
              ...d,
              initial: cents(d.initial),
              target: cents(d.target || 0),
            }),
        );
      }
      case "invite": {
        const data = await api("invite?role=" + id, {});
        if (data)
          openForm(
            "Одноразовый код",
            field("code", "Действует 24 часа", "text", data.code, "readonly") +
              "Передайте код участнику для регистрации.",
          );
        return;
      }
    }
    await load();
  } catch (e) {
    notice(e.message);
  } finally {
    b.disabled = false;
  }
});
load().catch((e) => notice(e.message));
function importFile() {
  openForm(
    "Импорт операций",
    '<small>CSV в формате экспорта FamilyBudget, до 500 строк. Счета должны уже существовать.</small><input type="file" accept=".csv" required><div id="preview"></div>',
    async () => {
      const file = $("#form input").files[0];
      if (file.size > 250000) throw Error("Максимальный размер — 250 КБ");
      const content = await file.text();
      const result = await api("import", { content });
      if (!result) return;
      const sample = result.sample
        .map((i) => i.day + " · " + i.category + " · " + money(i.amount))
        .join("\n");
      if (
        !confirm(
          "Первые строки:\n" +
            sample +
            "\n\nДобавить операций: " +
            result.count +
            "? Повторный импорт создаст дубликаты.",
        )
      )
        throw Error("Импорт отменён");
      await api("import", { content, confirm: true });
      month = result.sample[0].day.slice(0, 7);
      notice("Добавлено операций: " + result.count);
    },
    "Предпросмотр",
  );
}
function salaryPanel() {
  return `<section class="payroll"><div class="line"><h2>Зарплаты семьи</h2>${write ? btn("salary", "+ Выплата", "primary") : ""}</div><p class="muted">Укажите каждую зарплату и аванс один раз. Подтвердите выплату в плане, когда деньги придут.</p>${state.salaries.map((r) => `<div class="row"><div class="grow"><b>${esc(r.person)}</b><br><small>${r.payday}-го числа · ${esc(acc(r.account))}</small></div><b class="income">${money(r.amount)}</b>${write ? btn("cancelSalary:" + r.id, "Отключить", "link") : ""}</div>`).join("")}</section>`;
}
function chooseAccount() {
  return options(
    "account",
    "Счёт",
    state.accounts.map((a) => [a.id, a.name]),
  );
}
function salaryForm() {
  openForm(
    "Ежемесячная выплата",
    field(
      "person",
      "Получатель",
      "text",
      "",
      'list="people" maxlength="48" required',
    ) +
      `<datalist id="people">${Object.values(state.people)
        .map((n) => `<option value="${esc(n)}"></option>`)
        .join("")}</datalist>` +
      field(
        "payday",
        "День месяца",
        "number",
        10,
        'min="1" max="31" required',
      ) +
      amount() +
      chooseAccount() +
      "<small>Если в месяце нет такого числа, выплата попадёт на последний день. Начало с ближайшей даты.</small>",
    async (d) => {
      await api("salaries", {
        ...d,
        account: +d.account,
        payday: +d.payday,
        amount: cents(d.amount),
      });
      month = state.today.slice(0, 7);
    },
  );
}
function yearView(y) {
  const peak = Math.max(1, ...y.months.flatMap((m) => [m.income, m.expense]));
  return `<div class="stats">${[
    ["Доходы", money(y.income), "income"],
    ["Расходы", money(y.expense), "expense"],
    ["Разница", money(y.income - y.expense), ""],
    [
      "Доля сбережений",
      y.income ? Math.round((1 - y.expense / y.income) * 100) + "%" : "—",
      "",
    ],
  ]
    .map(
      ([label, v, c]) =>
        `<section><small>${label}</small><strong class="${c}">${v}</strong></section>`,
    )
    .join("")}</div>
<div class="grid"><section><div class="line"><h2>Динамика за ${month.slice(0, 4)} год</h2><small><b class="income">Доходы</b> / <b class="expense">Расходы</b></small></div>
${y.months.map((m, i) => `<div class="period"><b>${"Янв Фев Мар Апр Май Июн Июл Авг Сен Окт Ноя Дек".split(" ")[i]}</b><div><i style="width:${(100 * m.income) / peak}%"></i><i style="width:${(100 * m.expense) / peak}%"></i></div><small>${money(m.income)}<br>${money(m.expense)}</small></div>`).join("")}</section>
<div class="stack"><section><h2>Расходы по категориям</h2>${y.categories.map(([k, v]) => `<div class="cat"><div class="line"><b>${esc(k)}</b><span>${money(v)}</span></div>${progress(v, y.expense, "#168a80")}<small>${((100 * v) / y.expense).toFixed(1)}%</small></div>`).join("") || empty("Пока нет расходов")}</section><p class="muted">Только проведённые операции. Переводы между счетами исключены.</p></div></div>`;
}
function fileContent(file) {
  if (file.size > 8 * 1024 * 1024) throw Error("Файл больше 8 МБ");
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.onerror = () => reject(Error("Ошибка чтения"));
    reader.readAsDataURL(file);
  });
}
function upload() {
  openForm(
    "Банковская выписка",
    chooseAccount() +
      '<small>CSV или XLSX · до 1000 строк. Только рубли. Проверьте знаки сумм и исключите свои переводы.</small><input type="file" required accept=".csv,.xlsx">',
    async (d) => {
      const content = await fileContent($("#form input[type=file]").files[0]);
      $("#form .error").textContent = "Читаем файл…";
      const request = { content, account: +d.account };
      const preview = await api("statement", request);
      if (!preview || !modal.open) return false;
      const { rows, skipped, duplicates } = preview;
      openForm(
        "Проверка выписки",
        `<small>Новых операций — ${rows.length}. Повторов — ${duplicates}. Пропущено — ${skipped}.</small><small>Снимите отметки с переводов и уже внесённых вручную операций, включая зарплаты.</small><div class="review">${rows.map((r) => `<label class="row"><input type="checkbox" value="${r.key}" checked><span class="grow">${esc(r.note || r.category)}<br><small>${r.day} · ${esc(r.category)}</small></span><b class="${r.kind}">${r.kind === "income" ? "+" : "−"}${money(r.amount)}</b></label>`).join("")}</div>`,
        rows.length
          ? async () => {
              const selected = Array.from(
                form.querySelectorAll("input:checked"),
                (i) => i.value,
              );
              if (!selected.length) throw Error("Выберите операции");
              const result = await api("statement", { ...request, selected });
              month = rows.find((r) => r.key === selected[0]).day.slice(0, 7);
              tab = 1;
              notice("Добавлено операций: " + result.saved);
            }
          : null,
        "Добавить выбранные",
      );
      return false;
    },
    "Предпросмотр",
  );
}
function receiptInfo(c) {
  const type = [
    "",
    "Покупка",
    "Возврат покупки",
    "Выплата покупателю",
    "Возврат выплаты",
  ][+c.operation];
  return `<div><small>${c.verified ? "Источник · " + esc(c.provider) : "QR · без проверки"} · ${c.day}</small><h2>${type} · ${money(c.amount)}</h2>${esc(c.shop)}</div>
 ${c.items.length ? `<details open><summary>Позиции · ${c.items.length}</summary><div class="review">${c.items.map((i) => `<div class="row"><span class="grow">${esc(i.name)} × ${esc(i.quantity)}</span><b>${money(i.amount)}</b></div>`).join("")}</div></details>` : ""}`;
}
