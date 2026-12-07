// Сценарий страниц задач действует до подключения общего app.js из D2.
for (const time of document.querySelectorAll("time[datetime]")) {
  time.textContent = new Date(time.dateTime).toLocaleString("ru");
}

for (const select of document.querySelectorAll("[data-submit-on-change]")) {
  select.addEventListener("change", () => select.form.requestSubmit());
}

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.matches("form[data-method]")) return;
  event.preventDefault();
  const data = new URLSearchParams(new FormData(form));
  const from = Number(data.get("id_from"));
  const to = Number(data.get("id_to"));
  let confirmation = form.dataset.confirm;
  if (form.hasAttribute("data-confirm-range") && from <= to) {
    confirmation = `Удалить задачи с ID от ${from} до ${to} (позиций в диапазоне: ${to - from + 1})?`;
  }
  if (confirmation && !window.confirm(confirmation)) return;
  let alert = form.querySelector('[role="alert"]');
  if (!alert) {
    alert = document.createElement("p");
    alert.setAttribute("role", "alert");
    form.append(alert);
  }
  alert.textContent = "";
  const method = form.dataset.method;
  const url = new URL(form.action);
  const options = { method, headers: { Accept: "application/json" } };
  if (method === "DELETE") {
    url.search = data.toString();
  } else {
    options.body = data;
  }
  try {
    const response = await fetch(url, options);
    if (response.ok) {
      window.location.assign(form.dataset.next || window.location.href);
    } else if (response.status === 401) {
      const next = window.location.pathname + window.location.search;
      window.location.assign("/login?next=" + encodeURIComponent(next));
    } else {
      const { detail } = await response.json();
      alert.textContent = typeof detail === "string" ? detail : "Проверьте поля формы.";
    }
  } catch {
    alert.textContent = "Не удалось отправить запрос. Попробуйте ещё раз.";
  }
});
