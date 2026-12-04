// Страница /tg: данные из Telegram.WebApp.initDataUnsafe.user (D4). Сервер их не получает.
const user = window.Telegram?.WebApp?.initDataUnsafe?.user;

if (user) {
  const fields = {
    "tg-id": user.id,
    "tg-first-name": user.first_name,
    "tg-last-name": user.last_name,
    "tg-username": user.username ? "@" + user.username : "",
    "tg-language": user.language_code,
  };
  for (const [id, value] of Object.entries(fields)) {
    document.getElementById(id).textContent = value ?? "—";
  }
  if (user.photo_url) {
    const photo = document.getElementById("tg-photo");
    photo.src = user.photo_url;
    photo.hidden = false;
  }
  document.getElementById("tg-outside").hidden = true;
  document.getElementById("tg-user").hidden = false;
}
