(function () {
  "use strict";

  var STRINGS = {
    en: {
      "nav.root": "Root", "nav.up": "Up", "col.name": "Name", "col.type": "Type",
      "col.size": "Size", "col.date": "Modified", "empty": "This directory is empty.",
      "items": "items", "theme.toggle": "Toggle theme",
      "type.dir": "Folder", "type.image": "Image", "type.video": "Video", "type.audio": "Audio",
      "type.archive": "Archive", "type.document": "Document", "type.text": "Text",
      "type.code": "Code", "type.file": "File",
      "error.400": "Bad request", "error.403": "Access denied", "error.404": "Not found",
      "error.405": "Method not allowed", "error.416": "Requested range not satisfiable",
      "error.500": "Internal server error", "error.home": "Back to the root directory"
    },
    uk: {
      "nav.root": "Корінь", "nav.up": "Вгору", "col.name": "Назва", "col.type": "Тип",
      "col.size": "Розмір", "col.date": "Змінено", "empty": "Цей каталог порожній.",
      "items": "елементів", "theme.toggle": "Перемкнути тему",
      "type.dir": "Папка", "type.image": "Зображення", "type.video": "Відео", "type.audio": "Аудіо",
      "type.archive": "Архів", "type.document": "Документ", "type.text": "Текст",
      "type.code": "Код", "type.file": "Файл",
      "error.400": "Некоректний запит", "error.403": "Доступ заборонено", "error.404": "Не знайдено",
      "error.405": "Метод не дозволено", "error.416": "Некоректний діапазон запиту",
      "error.500": "Внутрішня помилка сервера", "error.home": "Повернутися до кореня"
    }
  };

  var root = document.documentElement;

  function pickLanguage() {
    var configured = root.getAttribute("data-lang");
    if (configured === "uk" || configured === "en") return configured;
    var langs = navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language || "en"];
    for (var i = 0; i < langs.length; i++) {
      var l = String(langs[i]).toLowerCase();
      if (l.indexOf("uk") === 0) return "uk";
      if (l.indexOf("en") === 0) return "en";
    }
    return "en";
  }

  var lang = pickLanguage();
  var dict = STRINGS[lang];
  root.setAttribute("lang", lang);

  document.querySelectorAll("[data-i18n]").forEach(function (el) {
    var text = dict[el.getAttribute("data-i18n")];
    if (text) el.textContent = text;
  });
  document.querySelectorAll("[data-i18n-title]").forEach(function (el) {
    var text = dict[el.getAttribute("data-i18n-title")];
    if (text) { el.setAttribute("title", text); el.setAttribute("aria-label", text); }
  });

  // Дати показуємо в часовому поясі браузера.
  document.querySelectorAll("time[datetime]").forEach(function (el) {
    var d = new Date(el.getAttribute("datetime"));
    if (!isNaN(d.getTime())) {
      try {
        el.textContent = d.toLocaleString(lang === "uk" ? "uk-UA" : "en-GB",
          { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
      } catch (e) { /* лишаємо серверний формат */ }
    }
  });

  var toggle = document.getElementById("theme-toggle");
  if (toggle) {
    toggle.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("mirrorbox-theme", next); } catch (e) { /* ігноруємо */ }
    });
  }
})();
