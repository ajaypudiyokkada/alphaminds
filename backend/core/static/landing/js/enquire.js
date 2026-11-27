/* Enquire page: live validation, parent block for under-18s, "Other sport" box, Turnstile.
 * Limits, patterns and messages come from the server (#enquire-rules, built by frontend/validation.py),
 * so the page and the server enforce the same rules. The server re-checks everything on submit. */
(function () {
  "use strict";

  var rules = null;
  var turnstileTries = 0;

  document.addEventListener("htmx:beforeSwap", function (e) {
    var s = e.detail.xhr.status;
    if (s === 400 || s === 429) { e.detail.shouldSwap = true; e.detail.isError = false; }
  });

  // ── helpers (each mirrors a function in frontend/validation.py) ──────────────
  function squash(v) { return (v || "").replace(/\s+/g, " ").trim(); }
  function letters(v) { return (v.match(/[\p{L}\p{M}]/gu) || []).length; }
  function ageFrom(value) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
    if (!m) return null;
    var now = new Date(), age = now.getFullYear() - Number(m[1]);
    var mo = now.getMonth() + 1, d = now.getDate();
    if (mo < Number(m[2]) || (mo === Number(m[2]) && d < Number(m[3]))) age--;
    return age;
  }
  function isFuture(value) {
    var now = new Date();
    var today = now.getFullYear() + "-" + String(now.getMonth() + 1).padStart(2, "0") + "-" + String(now.getDate()).padStart(2, "0");
    return value > today;
  }
  function normalizeMobile(raw) {
    var s = (raw || "").replace(/[\s\-().]/g, "");
    if (s.indexOf("+91") === 0) s = s.slice(3);
    else if (s.indexOf("91") === 0 && s.length === 12) s = s.slice(2);
    return /^[6-9]\d{9}$/.test(s) ? s : null;
  }

  var OK = { ok: true };
  function err(m) { return { ok: false, m: m }; }
  function pending(m) { return { ok: false, pending: true, m: m }; } // incomplete: error only after blur

  var M = function () { return rules.messages; };

  var validators = {
    name: function (raw) {
      var v = squash(raw);
      if (v.length > rules.nameMax || !/^[\p{L}\p{M} .'’]*$/u.test(v)) return err(M().name);
      if (v.length < rules.nameMin || letters(v) < 2) return pending(M().name);
      return OK;
    },
    city: function (raw) {
      var v = squash(raw);
      if (v.length > rules.cityMax || !/^[\p{L}\p{M} .'’-]*$/u.test(v)) return err(M().city);
      if (v.length < rules.cityMin) return pending(M().city);
      return OK;
    },
    text: function (raw) {
      var v = squash(raw);
      if (v.length > rules.textMax || /[<>]/.test(v)) return err(M().text);
      if (v.length < rules.textMin) return pending(M().text);
      return OK;
    },
    mobile: function (raw) {
      if (normalizeMobile(raw)) return OK;
      var s = (raw || "").replace(/[\s\-().]/g, "");
      if (!/^\+?\d*$/.test(s)) return err(M().mobile);
      var prefixed = s.indexOf("+91") === 0, ninety = !prefixed && s.indexOf("91") === 0;
      var max = prefixed ? 13 : ninety ? 12 : 10;
      if (s.length > max) return err(M().mobile);
      if (!prefixed && !ninety && !/^[6-9]/.test(s)) return err(M().mobile);
      return pending(M().mobile);
    },
    email: function (raw) {
      var t = (raw || "").trim().toLowerCase();
      if (new RegExp(rules.emailPattern).test(t)) return OK;
      if (/\s/.test(t)) return err(M().email);
      return pending(M().email);
    },
    dob: function (raw) {
      if (ageFrom(raw) === null) return err(M().dob_required);
      if (isFuture(raw)) return err(M().dob_future);
      var age = ageFrom(raw);
      if (age < rules.ageMin) return err(M().dob_young);
      if (age > rules.ageMax) return err(M().dob_old);
      return OK;
    },
    sport: function (raw) { return raw ? OK : err(M().sport); },
    sport_other: function (raw) {
      var v = squash(raw);
      if (v.length > rules.otherMax || !/^[\p{L}\p{M} ]*$/u.test(v)) return err(M().sport_other);
      if (v.length < 2) return pending(M().sport_other);
      return OK;
    },
    count: function (raw) {
      var v = (raw || "").trim();
      if (!/^\d+$/.test(v)) return err(M().count);
      var n = Number(v);
      return n >= rules.athletesMin && n <= rules.athletesMax ? OK : err(M().count);
    },
    message: function (raw) {
      return (raw || "").replace(/\r\n/g, "\n").trim().length > rules.messageMax ? err(M().message) : OK;
    }
  };
  validators.parent_mobile = function (raw, form) {
    var r = validators.mobile(raw);
    if (!r.ok) return r;
    var own = form.querySelector("[name=mobile_number]");
    if (own && normalizeMobile(own.value) === normalizeMobile(raw)) return err(M().mobile_same);
    return OK;
  };

  // ── per-field state ──────────────────────────────────────────────────────────
  function controls(form) {
    return Array.prototype.filter.call(form.querySelectorAll("input, select, textarea"), function (el) {
      if (el.type === "hidden" || el.name === "hp_contact" || el.type === "radio" || el.disabled) return false;
      return !el.closest("[hidden]");
    });
  }

  function isRequired(el) { return el.required || el.hasAttribute("required"); }

  /* {valid, show: "ok"|"err"|"none", m} for one control. `final` = the user has left the field. */
  function check(el, form, final) {
    if (el.type === "checkbox") return { valid: !isRequired(el) || el.checked, show: "none", m: "" };
    var val = el.value, rule = el.dataset.rule;
    if (rule !== "message" && val.trim() === "") {
      if (!isRequired(el)) return { valid: true, show: "none", m: "" };
      return { valid: false, show: final ? "err" : "none", m: M().required };
    }
    var r = rule && validators[rule] ? validators[rule](val, form) : OK;
    if (r.ok) return { valid: true, show: rule === "message" ? "none" : "ok", m: "" };
    return { valid: false, show: r.pending && !final ? "none" : "err", m: r.m };
  }

  function liveEl(el) {
    var field = el.closest(".field");
    if (!field) return null;
    var live = field.querySelector(".field-live");
    if (!live) {
      live = document.createElement("p");
      live.className = "field-live";
      live.setAttribute("aria-live", "polite");
      live.id = (el.id || el.name) + "-live";
      el.insertAdjacentElement("afterend", live);
      el.setAttribute("aria-describedby", live.id);
    }
    return live;
  }

  function typoSuggestion(el) {
    if (el.dataset.rule !== "email") return null;
    var t = el.value.trim().toLowerCase(), at = t.lastIndexOf("@");
    if (at < 1) return null;
    var fix = rules.typos[t.slice(at + 1)];
    return fix ? t.slice(0, at + 1) + fix : null;
  }

  function render(el, form, final) {
    var res = check(el, form, final);
    var field = el.closest(".field");
    if (field) {
      field.classList.toggle("is-valid", res.show === "ok");
      field.classList.toggle("has-error", res.show === "err");
      var live = liveEl(el);
      live.textContent = "";
      live.className = "field-live";
      if (res.show === "err") {
        field.querySelectorAll(".field-error:not(.field-live)").forEach(function (n) { n.remove(); }); // avoid a duplicate server message
        live.textContent = res.m;
        live.classList.add("field-error");
        el.setAttribute("aria-invalid", "true");
      } else {
        el.removeAttribute("aria-invalid");
        var fix = res.show === "ok" ? typoSuggestion(el) : null;
        if (fix) {
          live.classList.add("field-suggest");
          live.appendChild(document.createTextNode("Did you mean " + fix + "? "));
          var b = document.createElement("button");
          b.type = "button"; b.className = "suggest-btn"; b.textContent = "Use it";
          b.addEventListener("click", function () { el.value = fix; render(el, form, true); updateButton(form); });
          live.appendChild(b);
        }
      }
      if (el.dataset.rule === "message") {
        var counter = field.querySelector(".field-count");
        if (!counter) {
          counter = document.createElement("p");
          counter.className = "field-count";
          field.appendChild(counter);
        }
        var n = el.value.replace(/\r\n/g, "\n").length;
        counter.textContent = n + " / " + rules.messageMax;
        counter.classList.toggle("is-over", n > rules.messageMax);
      }
    }
    return res;
  }

  function formValid(form) {
    var ok = controls(form).every(function (el) { return check(el, form, true).valid; });
    var tokenField = form.querySelector(".turnstile-slot");
    if (tokenField) {
      var t = form.querySelector("[name='cf-turnstile-response']");
      ok = ok && !!(t && t.value);
    }
    return ok;
  }

  function updateButton(form) {
    var btn = form.querySelector(".enquire-submit");
    if (!btn) return;
    var ok = formValid(form);
    btn.disabled = !ok;
    btn.setAttribute("aria-disabled", ok ? "false" : "true");
  }

  // ── conditional blocks ───────────────────────────────────────────────────────
  function setRequired(root, names, on) {
    names.forEach(function (n) {
      root.querySelectorAll("[name=" + n + "]").forEach(function (i) {
        if (on) i.setAttribute("required", ""); else i.removeAttribute("required");
      });
    });
  }

  function syncConditional(form) {
    var dob = form.querySelector("[name=date_of_birth]");
    if (dob) {
      var age = ageFrom(dob.value);
      var minor = age !== null && age < 18 && !isFuture(dob.value);
      form.querySelectorAll("[data-minor]").forEach(function (el) {
        el.hidden = !minor;
        setRequired(el, ["parent_name", "parent_mobile", "guardian_consent"], minor);
      });
    }
    var sport = form.querySelector("[name=athlete_sport]");
    if (sport) {
      var other = sport.value === rules.other;
      form.querySelectorAll("[data-other]").forEach(function (el) {
        el.hidden = !other;
        setRequired(el, ["sport_other"], other);
      });
    }
  }

  // ── Turnstile (explicit render, because HTMX swaps the form in and out) ──────
  function initTurnstile(form) {
    var slot = form.querySelector(".turnstile-slot");
    if (!slot || slot.dataset.rendered) return;
    if (!window.turnstile) {
      if (turnstileTries++ < 50) setTimeout(function () { initTurnstile(form); }, 200);
      return;
    }
    slot.dataset.rendered = "1";
    var refresh = function () { updateButton(form); };
    window.turnstile.render(slot, { sitekey: slot.dataset.sitekey, callback: refresh,
      "expired-callback": refresh, "error-callback": refresh });
  }

  // ── wiring ───────────────────────────────────────────────────────────────────
  function readRules() {
    var el = document.getElementById("enquire-rules");
    if (el) rules = JSON.parse(el.textContent);
    return !!rules;
  }

  function initForm() {
    var form = document.querySelector("#enquire-panel .enquire-form");
    if (!form || !readRules()) return;
    syncConditional(form);
    controls(form).forEach(function (el) {
      if (el.type !== "checkbox" && el.value.trim() !== "") render(el, form, false);
      else if (el.dataset.rule === "message") render(el, form, false);
    });
    updateButton(form);
    initTurnstile(form);
  }

  function formOf(el) { return el && el.closest ? el.closest(".enquire-form") : null; }

  document.addEventListener("input", function (e) {
    var el = e.target, form = formOf(el);
    if (!form || !rules) return;
    var f = el.closest(".field");
    if (f) f.querySelectorAll(".field-error:not(.field-live)").forEach(function (n) { n.remove(); });
    if (el.name === "date_of_birth" || el.name === "athlete_sport") syncConditional(form);
    if (el.dataset && el.dataset.rule) render(el, form, el.tagName === "SELECT");
    // a changed athlete mobile can make the parent mobile a duplicate (or stop being one)
    if (el.name === "mobile_number") {
      var pm = form.querySelector("[name=parent_mobile]");
      if (pm && pm.value.trim()) render(pm, form, true);
    }
    if (el.name === "date_of_birth" || el.name === "athlete_sport") {
      controls(form).forEach(function (c) { if (c.value && c !== el) render(c, form, false); });
    }
    updateButton(form);
  });

  document.addEventListener("change", function (e) {
    var form = formOf(e.target);
    if (form && rules) updateButton(form);
  });

  document.addEventListener("focusout", function (e) {
    var el = e.target, form = formOf(el);
    if (!form || !rules || !el.dataset || !el.dataset.rule) return;
    if (/mobile/.test(el.dataset.rule)) {
      var n = normalizeMobile(el.value);
      if (n && el.value !== n) el.value = n; // tidy "+91 98765 43210" into 9876543210
    }
    render(el, form, true);
    updateButton(form);
  });

  document.addEventListener("paste", function (e) {
    var el = e.target;
    if (!el || !el.dataset || !/mobile/.test(el.dataset.rule || "")) return;
    setTimeout(function () {
      var n = normalizeMobile(el.value);
      if (n) { el.value = n; el.dispatchEvent(new Event("input", { bubbles: true })); }
    }, 0);
  });

  document.addEventListener("submit", function (e) {
    var form = formOf(e.target) || (e.target.classList && e.target.classList.contains("enquire-form") ? e.target : null);
    if (!form || !rules) return;
    if (!formValid(form)) {
      e.preventDefault(); e.stopImmediatePropagation();
      controls(form).forEach(function (el) { render(el, form, true); });
      var bad = form.querySelector(".has-error input, .has-error select, .has-error textarea");
      if (bad) bad.focus();
    }
  }, true);

  document.addEventListener("htmx:afterSwap", function () {
    initForm();
    var panel = document.getElementById("enquire-panel");
    if (panel) panel.scrollIntoView({ behavior: "smooth", block: "start" });
  });
  document.addEventListener("DOMContentLoaded", initForm);
})();
