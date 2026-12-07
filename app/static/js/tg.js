// Страница /tg: карточка профиля из Telegram.WebApp.initDataUnsafe.user (D4, спека 028).
// Сервер эти данные не получает; всё выводится через textContent.
const telegramApp = window.Telegram?.WebApp;
const user = telegramApp?.initDataUnsafe?.user;

if (user) {
  const name = [user.first_name, user.last_name].filter(Boolean).join(" ");
  const username = user.username ? "@" + user.username : "";
  const fields = {
    "tg-name": name,
    "tg-handle": username,
    "tg-id": user.id,
    "tg-first-name": user.first_name,
    "tg-last-name": user.last_name,
    "tg-username": username,
    "tg-language": user.language_code,
    "tg-platform": telegramApp.platform,
    "tg-premium": user.is_premium ? "да" : "нет",
  };
  for (const [id, value] of Object.entries(fields)) {
    document.getElementById(id).textContent = value || "—";
  }
  document.getElementById("tg-handle").hidden = !username;

  const initials = [user.first_name, user.last_name].filter(Boolean).map((part) => part[0]);
  document.getElementById("tg-initials").textContent = initials.join("").toUpperCase() || "?";
  if (user.photo_url) {
    const photo = document.getElementById("tg-photo");
    photo.src = user.photo_url;
    photo.hidden = false;
    document.getElementById("tg-initials").hidden = true;
  }
  document.getElementById("tg-outside").hidden = true;
  document.getElementById("tg-user").hidden = false;
}
