/* Enquire page: let HTMX swap validation errors (400/429), and show the parent block for under-18s. */
(function () {
  document.addEventListener("htmx:beforeSwap", function (e) {
    var s = e.detail.xhr.status;
    if (s === 400 || s === 429) { e.detail.shouldSwap = true; e.detail.isError = false; }
  });

  function ageFrom(value) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
    if (!m) return null;
    var now = new Date(), age = now.getFullYear() - +m[1];
    if (now.getMonth() + 1 < +m[2] || (now.getMonth() + 1 === +m[2] && now.getDate() < +m[3])) age--;
    return age;
  }

  function syncMinor() {
    var dob = document.querySelector("#enquire-panel [name=date_of_birth]");
    if (!dob) return;
    var age = ageFrom(dob.value);
    var minor = age !== null && age < 18;
    document.querySelectorAll("#enquire-panel [data-minor]").forEach(function (el) {
      el.hidden = !minor;
      el.querySelectorAll("input[name=parent_name], input[name=parent_mobile], input[name=guardian_consent]")
        .forEach(function (i) { if (minor) i.setAttribute("required", ""); else i.removeAttribute("required"); });
    });
  }

  document.addEventListener("input", function (e) {
    if (e.target && e.target.name === "date_of_birth") syncMinor();
  });
  document.addEventListener("htmx:afterSwap", function () {
    syncMinor();
    var panel = document.getElementById("enquire-panel");
    if (panel) panel.scrollIntoView({ behavior: "smooth", block: "start" });
  });
  document.addEventListener("DOMContentLoaded", syncMinor);
})();
