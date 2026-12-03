// Chat niceties. The page works without this: forms post and the page reloads.
(function () {
  const log = document.getElementById("chat-log");
  if (log) log.scrollTop = log.scrollHeight;

  function bubble(kind, text, who) {
    const wrap = document.createElement("div");
    wrap.className = "msg " + kind;
    const name = document.createElement("p");
    name.className = "who";
    name.textContent = who;
    const box = document.createElement("div");
    box.className = "bubble";
    const p = document.createElement("p");
    p.textContent = text;
    box.appendChild(p);
    wrap.append(name, box);
    log.appendChild(wrap);
    return p;
  }

  document.querySelectorAll("#composer, .suggest-form").forEach(function (form) {
    form.addEventListener("submit", function () {
      const field = form.querySelector('[name="question"]');
      const question = field.value.trim();
      if (question.length < 3 || !log) return;
      const suggest = document.querySelector(".suggest");
      if (suggest) suggest.remove();
      bubble("you", question, "You");
      const typing = bubble("bot typing", "Searching MedlinePlus…", "DiabetesSourced");
      typing.setAttribute("aria-busy", "true");
      log.scrollTop = log.scrollHeight;
      document.querySelectorAll("button[type=submit]").forEach(function (b) { b.disabled = true; });
    });
  });
})();
