// Застосовує збережену тему до першого малювання (запобігає «мерехтінню»).
(function () {
  try {
    var saved = localStorage.getItem("mirrorbox-theme");
    if (saved === "dark" || saved === "light") {
      document.documentElement.setAttribute("data-theme", saved);
    }
  } catch (e) { /* localStorage недоступний — лишається тема з конфігурації */ }
})();
