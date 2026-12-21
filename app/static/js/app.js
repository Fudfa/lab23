// Общий сценарий страниц (SPEC §8.5). Подключается из base.html после блока scripts.

const notices = document.getElementById("notices");

// Telegram mini app (SPEC §9 D4, спека 028, docs/design.md §8): внутри Telegram initData не пустой.
const webApp = window.Telegram && window.Telegram.WebApp;
const inTelegram = Boolean(webApp && webApp.initData);

// Вибро-отклик: "selection" — смена вкладки, "success" и "error" — результат запроса.
function haptic(kind) {
  if (!inTelegram || !webApp.isVersionAtLeast("6.1")) return;
  if (kind === "selection") webApp.HapticFeedback.selectionChanged();
  else webApp.HapticFeedback.notificationOccurred(kind);
}

function showError(form, text) {
  haptic("error");
  let alert = form.querySelector('[role="alert"]');
  if (!alert) {
    alert = document.createElement("p");
    alert.className = "notice notice--error";
    alert.setAttribute("role", "alert");
    (notices || form).append(alert);
  }
  alert.textContent = text;
}

function loginUrl() {
  const next = window.location.pathname + window.location.search;
  return "/login?next=" + encodeURIComponent(next);
}

function confirmationFor(form, data) {
  let text = form.dataset.confirm;
  if (form.hasAttribute("data-confirm-range")) {
    const from = Number(data.get("id_from"));
    const to = Number(data.get("id_to"));
    if (from <= to) {
      text = `Удалить задачи с ID от ${from} до ${to} (позиций в диапазоне: ${to - from + 1})?`;
    }
  }
  return text;
}

// Время из <time datetime="…Z"> — в локальном времени браузера, без секунд, как на сервере.
const timeFormat = new Intl.DateTimeFormat("ru", { dateStyle: "short", timeStyle: "short" });
for (const time of document.querySelectorAll("time[datetime]")) {
  const date = new Date(time.dateTime);
  if (!Number.isNaN(date.getTime())) time.textContent = timeFormat.format(date);
}

for (const control of document.querySelectorAll("[data-submit-on-change]")) {
  control.addEventListener("change", () => control.form.requestSubmit());
}

document.addEventListener("submit", async (event) => {
  if (event.defaultPrevented) return;
  const form = event.target;
  if (!(form instanceof HTMLFormElement)) return;
  const data = new URLSearchParams(new FormData(form));
  const confirmation = confirmationFor(form, data);

  if (!form.hasAttribute("data-method")) {
    // Обычная форма: только подтверждение, отправляет браузер.
    if (confirmation && !window.confirm(confirmation)) event.preventDefault();
    return;
  }

  event.preventDefault();
  if (confirmation && !window.confirm(confirmation)) return;

  const method = form.dataset.method.toUpperCase();
  const url = new URL(form.action, window.location.href);
  const options = { method, headers: { Accept: "application/json" } };
  if (method === "DELETE" || method === "GET") {
    url.search = data.toString();
  } else {
    options.body = data;
  }

  try {
    const response = await fetch(url, options);
    if (response.ok) {
      haptic("success");
      window.location.assign(form.dataset.next || window.location.href);
      return;
    }
    if (response.status === 401) {
      window.location.assign(loginUrl());
      return;
    }
    let detail = "Не удалось выполнить действие. Попробуйте ещё раз.";
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = "Проверьте поля формы.";
    } catch {
      // ответ не JSON — остаётся общий текст
    }
    showError(form, detail);
  } catch {
    showError(form, "Не удалось отправить запрос. Проверьте соединение и попробуйте ещё раз.");
  }
});

// Кнопка бота «Новая задача» открывает /list#title: сразу в поле заголовка.
// У гостя формы нет — сначала вход, затем сервер вернёт на /list#title (спека 039).
if (window.location.hash === "#title") {
  const title = document.getElementById("title");
  if (title) title.focus();
  else if (window.location.pathname === "/list") {
    window.location.replace("/login?next=" + encodeURIComponent("/list#title"));
  }
}

// Возможности новых клиентов Telegram включаются по версии, старые их пропускают.
if (inTelegram) {
  document.documentElement.classList.add("tg");
  webApp.ready();
  webApp.expand();
  if (webApp.isVersionAtLeast("6.9")) {
    webApp.setHeaderColor("#040506");
    webApp.setBackgroundColor("#040506");
  }
  if (webApp.isVersionAtLeast("7.7")) webApp.disableVerticalSwipes();
  if (webApp.isVersionAtLeast("7.10")) webApp.setBottomBarColor("#040506");

  // «Назад» Telegram — на страницах, которых нет среди вкладок.
  const tabs = [...document.querySelectorAll("a.tabbar__tab")].map((tab) => tab.pathname);
  if (webApp.isVersionAtLeast("6.1")) {
    if (tabs.includes(window.location.pathname)) {
      webApp.BackButton.hide();
    } else {
      webApp.BackButton.onClick(() => {
        if (window.history.length > 1) window.history.back();
        else window.location.assign("/list");
      });
      webApp.BackButton.show();
    }
  }
  for (const tab of document.querySelectorAll(".tabbar__tab")) {
    tab.addEventListener("click", () => haptic("selection"));
  }
}
