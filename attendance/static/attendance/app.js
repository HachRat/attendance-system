// Scripts used on every page.


// 1. Add a show/hide "eye" button to every password box.
document.querySelectorAll("input[type=password]").forEach(function (input) {
  const wrapper = document.createElement("div");
  wrapper.className = "pw";
  input.replaceWith(wrapper);
  wrapper.append(input);

  const eye = document.createElement("button");
  eye.type = "button";
  eye.className = "eye";
  eye.textContent = "👁";
  eye.setAttribute("aria-label", "Show or hide password");

  eye.addEventListener("click", function () {
    const isHidden = input.type === "password";
    input.type = isHidden ? "text" : "password";
    eye.textContent = isHidden ? "🙈" : "👁";
  });

  wrapper.append(eye);
});


// 2. Ask "are you sure?" before submitting any form that has a data-confirm message.
//    Example: <form method="post" data-confirm="Delete this class?">
document.addEventListener("submit", function (event) {
  const message = event.target.dataset.confirm;
  if (message && !window.confirm(message)) {
    event.preventDefault();
  }
});
