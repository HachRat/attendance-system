// Opens and closes the left menu on small screens.
(function () {
  var button = document.getElementById("menu-toggle");
  var sidebar = document.getElementById("sidebar");
  var scrim = document.getElementById("scrim");
  if (!button || !sidebar) return;

  function setOpen(open) {
    sidebar.classList.toggle("open", open);
    if (scrim) scrim.classList.toggle("show", open);
    button.setAttribute("aria-expanded", open ? "true" : "false");
  }

  button.addEventListener("click", function () { setOpen(!sidebar.classList.contains("open")); });
  if (scrim) scrim.addEventListener("click", function () { setOpen(false); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") setOpen(false); });
})();
