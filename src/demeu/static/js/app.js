(function () {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));

  const header = $(".site-header");
  const onScroll = () => header && header.classList.toggle("scrolled", window.scrollY > 8);
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  const side = $(".admin-side");
  if (side) {
    try {
      const y = sessionStorage.getItem("adminSide");
      if (y) side.scrollTop = +y;
    } catch (e) {}
    window.addEventListener("pagehide", () => {
      try { sessionStorage.setItem("adminSide", side.scrollTop); } catch (e) {}
    });
  }

  $$("[data-toggle]").forEach((btn) => {
    btn.dataset.bound = "1";
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const target = document.getElementById(btn.dataset.toggle);
      const open = target.classList.toggle("open");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });
  document.addEventListener("click", (e) => {
    $$(".dropdown.open").forEach((d) => { if (!d.contains(e.target)) d.classList.remove("open"); });
  });

  $$(".flash").forEach((f) => {
    const close = () => { f.style.transition = "opacity .3s"; f.style.opacity = "0"; setTimeout(() => f.remove(), 300); };
    const b = $("button", f);
    if (b) b.addEventListener("click", close);
    if (!f.classList.contains("error")) setTimeout(close, 6000);
  });

  $$("form[data-autosubmit]").forEach((form) => {
    if (form.closest("[data-live]")) return;
    form.addEventListener("change", (e) => {
      if (e.target.matches("select, input[type=radio], input[type=checkbox]")) form.submit();
    });
  });

  const dlg = $("#confirm-dialog");
  $$("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (form.dataset.confirmed === "1" || !dlg || !dlg.showModal) return;
      e.preventDefault();
      $("#confirm-text", dlg).textContent = form.dataset.confirm;
      dlg.showModal();
      $("#confirm-yes", dlg).onclick = () => { dlg.close(); form.dataset.confirmed = "1"; form.requestSubmit ? form.requestSubmit() : form.submit(); };
      $("#confirm-no", dlg).onclick = () => dlg.close();
    });
  });

  $$("[data-dialog]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const d = document.getElementById(btn.dataset.dialog);
      if (d && d.showModal) d.showModal();
    });
  });
  $$("dialog [data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));

  $$("[data-demo]").forEach((b) => {
    b.addEventListener("click", () => {
      $("#email").value = b.dataset.demo;
      $("#password").value = b.dataset.pw;
      $("#email").form.requestSubmit();
    });
  });

  $$("[data-fill]").forEach((b) => {
    b.addEventListener("click", () => {
      const form = b.closest("form");
      if (!form) return;
      Object.entries(JSON.parse(b.dataset.fill)).forEach(([name, value]) => {
        const values = (Array.isArray(value) ? value : [value]).map(String);
        form.querySelectorAll(`[name="${name}"]`).forEach((el) => {
          if (el.type === "checkbox" || el.type === "radio") el.checked = values.includes(el.value);
          else el.value = values[0];
          el.dispatchEvent(new Event("input", { bubbles: true }));
          el.dispatchEvent(new Event("change", { bubbles: true }));
        });
      });
    });
  });

  $$("[data-attendance-row]").forEach((row) => {
    const hours = $("input[type=number]", row);
    const sync = () => {
      const no = $("input[value=no_show]", row);
      if (hours && no) hours.disabled = no.checked;
    };
    row.addEventListener("change", sync);
    sync();
  });

  $$("[data-show-pw]").forEach((b) => {
    b.addEventListener("click", () => {
      const inp = document.getElementById(b.dataset.showPw);
      inp.type = inp.type === "password" ? "text" : "password";
    });
  });

  $$("textarea[maxlength]").forEach((t) => {
    const c = document.createElement("div");
    c.className = "hint";
    c.style.textAlign = "right";
    const upd = () => (c.textContent = `${t.value.length} / ${t.maxLength}`);
    t.after(c);
    t.addEventListener("input", upd);
    upd();
  });
})();

(function () {
  var box = document.querySelector("[data-shifts]");
  if (!box) return;
  var toggle = box.querySelector("[data-shifts-toggle]");
  var area = box.querySelector("[data-shifts-box]");
  var rows = box.querySelector("[data-shift-rows]");
  var sum = box.querySelector("[data-shift-sum]");
  var cap = document.getElementById("max_volunteers");
  function update() {
    var total = 0;
    rows.querySelectorAll("input[name=shift_need]").forEach(function (i) { total += parseInt(i.value, 10) || 0; });
    sum.textContent = sum.dataset.template.replace("{n}", total).replace("{m}", cap ? cap.value || 0 : 0);
  }
  toggle.addEventListener("change", function () { area.hidden = !toggle.checked; });
  box.querySelector("[data-shift-add]").addEventListener("click", function () {
    var all = rows.querySelectorAll("[data-shift-row]");
    if (all.length >= 6) return;
    var copy = all[all.length - 1].cloneNode(true);
    copy.querySelectorAll("input").forEach(function (i) { i.value = ""; });
    rows.appendChild(copy);
    update();
  });
  rows.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-shift-remove]");
    if (!btn) return;
    var all = rows.querySelectorAll("[data-shift-row]");
    var row = btn.closest("[data-shift-row]");
    if (all.length > 1) { row.remove(); } else { row.querySelectorAll("input").forEach(function (i) { i.value = ""; }); }
    update();
  });
  rows.addEventListener("input", update);
  if (cap) cap.addEventListener("input", update);
  update();
})();

(function () {
  var start = document.getElementById("starts_at");
  var deadline = document.getElementById("registration_deadline");
  if (!start || !deadline || !deadline.dataset.auto) return;
  var touched = false;
  deadline.addEventListener("input", function () { touched = true; });
  start.addEventListener("change", function () {
    if (touched || !start.value) return;
    var d = new Date(start.value);
    if (isNaN(d)) return;
    d.setHours(d.getHours() - 24);
    if (d < new Date()) { d = new Date(start.value); d.setHours(d.getHours() - 1); }
    var pad = function (n) { return String(n).padStart(2, "0"); };
    deadline.value = d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + "T" + pad(d.getHours()) + ":" + pad(d.getMinutes());
  });
})();

(function () {
  document.querySelectorAll("form[data-ann-hide]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.fetch) return;
      e.preventDefault();
      var box = form.closest("[data-ann]");
      fetch(form.action, {method: "POST", body: new FormData(form), headers: {"X-Requested-With": "fetch"},
                          credentials: "same-origin"}).catch(function () {});
      if (box) {
        box.classList.add("ann-gone");
        setTimeout(function () { var stack = box.parentNode; box.remove(); if (stack && !stack.children.length) stack.remove(); }, 220);
      }
    });
  });
})();

(function () {
  var dlg = document.getElementById("photo-dlg");
  if (!dlg) return;
  var items = Array.prototype.slice.call(document.querySelectorAll("[data-photo]"));
  var img = dlg.querySelector("[data-photo-img]"), cap = dlg.querySelector("[data-photo-cap]");
  var count = dlg.querySelector("[data-photo-count]"), tools = dlg.querySelector("[data-photo-tools]");
  var idx = 0;
  function show(i) {
    idx = (i + items.length) % items.length;
    var it = items[idx];
    img.src = it.dataset.full; img.alt = it.dataset.caption || "";
    cap.textContent = it.dataset.caption || "";
    count.textContent = (idx + 1) + " / " + items.length;
    tools.innerHTML = "";
    var t = document.getElementById("photo-tools-" + it.dataset.photo);
    if (t) tools.appendChild(t.content.cloneNode(true));
  }
  items.forEach(function (it, i) {
    it.addEventListener("click", function (e) { e.preventDefault(); show(i); if (dlg.showModal) dlg.showModal(); });
  });
  dlg.querySelector("[data-photo-prev]").addEventListener("click", function () { show(idx - 1); });
  dlg.querySelector("[data-photo-next]").addEventListener("click", function () { show(idx + 1); });
  dlg.addEventListener("keydown", function (e) {
    if (e.key === "ArrowLeft") show(idx - 1);
    if (e.key === "ArrowRight") show(idx + 1);
  });
  dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
  var input = document.querySelector("[data-photo-input]"), label = document.querySelector("[data-photo-picked]");
  if (input && label) input.addEventListener("change", function () {
    label.textContent = input.files.length ? label.dataset.template.replace("{n}", input.files.length) : label.dataset.empty;
  });
})();

(function () {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  $$("[data-combo]").forEach((combo) => {
    const input = $("[data-combo-input]", combo);
    const list = $("[data-combo-list]", combo);
    const chips = $("[data-combo-chips]", combo);
    const empty = $(".combo-empty", combo);
    const opts = $$(".combo-opt", combo);
    combo.classList.add("js");
    const render = () => {
      chips.innerHTML = "";
      opts.forEach((opt) => {
        const box = $("input", opt);
        opt.classList.toggle("on", box.checked);
        if (!box.checked) return;
        const chip = document.createElement("span");
        chip.className = "combo-chip" + (box.disabled ? " locked" : "");
        chip.appendChild($(".avatar", opt).cloneNode(true));
        chip.appendChild(document.createTextNode($(".combo-name", opt).textContent));
        if (!box.disabled) {
          const x = document.createElement("button");
          x.type = "button";
          x.setAttribute("aria-label", "×");
          x.textContent = "×";
          x.addEventListener("click", () => { box.checked = false; render(); });
          chip.appendChild(x);
        }
        chips.appendChild(chip);
      });
    };
    const filter = () => {
      const q = input.value.trim().toLowerCase();
      let shown = 0;
      opts.forEach((opt) => {
        const ok = !q || opt.dataset.search.includes(q);
        opt.hidden = !ok;
        if (ok) shown += 1;
      });
      empty.hidden = shown > 0;
    };
    const open = () => { combo.classList.add("open"); filter(); };
    input.addEventListener("focus", open);
    input.addEventListener("click", open);
    input.addEventListener("input", open);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { combo.classList.remove("open"); input.blur(); }
      if (e.key === "Enter") {
        e.preventDefault();
        const first = opts.find((o) => !o.hidden && !$("input", o).disabled);
        if (first) { $("input", first).checked = !$("input", first).checked; render(); input.value = ""; filter(); }
      }
    });
    opts.forEach((opt) => $("input", opt).addEventListener("change", () => { render(); input.value = ""; filter(); input.focus(); }));
    document.addEventListener("click", (e) => { if (!combo.contains(e.target)) combo.classList.remove("open"); });
    render();
  });
})();

(function () {
  "use strict";
  document.querySelectorAll("select[data-insert]").forEach((sel) => {
    sel.addEventListener("change", () => {
      const target = document.querySelector(sel.dataset.insert);
      if (!target || !sel.value) return;
      target.value = target.value.trim() ? target.value.trim() + "\n\n" + sel.value : sel.value;
      sel.value = "";
      target.focus();
    });
  });
})();

(function () {
  "use strict";
  const root = document.documentElement;
  const media = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  if (media && media.addEventListener) {
    media.addEventListener("change", (e) => {
      if (root.dataset.theme === "system") root.classList.toggle("dark", e.matches);
    });
  }
  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => btn.addEventListener("click", (e) => {
    e.preventDefault();
    const mode = root.classList.contains("dark") ? "light" : "dark";
    root.classList.toggle("dark", mode === "dark");
    root.dataset.theme = mode;
    const meta = document.querySelector('meta[name="color-scheme"]');
    if (meta) meta.content = mode;
    const token = document.querySelector('meta[name="csrf-token"]');
    fetch(btn.dataset.url.replace("MODE", mode), {
      method: "POST", credentials: "same-origin",
      headers: token ? { "X-CSRF-Token": token.content } : {},
    }).catch(() => {});
  }));
})();

(function () {
  "use strict";
  document.querySelectorAll("form[data-autosubmit]").forEach((form) => {
    if (form.closest("[data-live]")) return;
    form.addEventListener("change", () => form.submit());
  });
})();

(function () {
  "use strict";
  const root = document.querySelector("[data-live]");
  if (!root || !window.fetch || !window.DOMParser) return;
  const path = window.location.pathname;
  let ctrl = null;
  let timer = null;

  function urlFor(form) {
    const u = new URL(form.getAttribute("action") || path, window.location.href);
    u.search = "";
    new FormData(form).forEach((v, k) => { if (v !== "") u.searchParams.append(k, v); });
    return u;
  }

  const onMap = () => !!document.getElementById("ev-map");

  function isLive(u) {
    if (u.origin !== window.location.origin || u.pathname !== path) return false;
    return (u.searchParams.get("view") === "map") === onMap() && (!onMap() || window.evMap);
  }

  function load(u, push) {
    if (!isLive(u)) { window.location.href = u.toString(); return; }
    if (ctrl) ctrl.abort();
    ctrl = new AbortController();
    const box = document.querySelector("[data-live]");
    box.classList.add("is-loading");
    fetch(u.toString(), { signal: ctrl.signal, credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.text(); })
      .then((html) => {
        const doc = new DOMParser().parseFromString(html, "text/html");
        const fresh = doc.querySelector("[data-live]");
        if (!fresh) { window.location.href = u.toString(); return; }
        const active = document.activeElement;
        const keep = active && active.name && box.contains(active) && active.matches("input[type=text], input:not([type])")
          ? { name: active.name, start: active.selectionStart, end: active.selectionEnd } : null;
        const filtersOpen = !!box.querySelector("#filters.open");
        const oldMap = box.querySelector(".ev-map");
        const newMap = fresh.querySelector(".ev-map");
        const mapData = newMap ? newMap.querySelector("#ev-map") : null;
        if (oldMap && newMap) newMap.replaceWith(oldMap);
        box.replaceChildren(...Array.from(fresh.childNodes));
        if (oldMap && mapData && window.evMap) window.evMap.update(mapData);
        if (filtersOpen) { const f = box.querySelector("#filters"); if (f) f.classList.add("open"); }
        if (keep) {
          const el = box.querySelector('[name="' + keep.name + '"]');
          if (el) { el.focus(); try { el.setSelectionRange(keep.start, keep.end); } catch (e) {} }
        }
        if (push) history.pushState({ live: true }, "", u.toString());
        else history.replaceState({ live: true }, "", u.toString());
        box.classList.remove("is-loading");
        if (push && box.getBoundingClientRect().top < 0) box.scrollIntoView({ behavior: "smooth", block: "start" });
      })
      .catch((err) => { if (err.name !== "AbortError") window.location.href = u.toString(); });
  }

  root.addEventListener("change", (e) => {
    const form = e.target.closest("form");
    if (!form || form.method.toLowerCase() !== "get") return;
    if (!e.target.matches("select, input[type=radio], input[type=checkbox]")) return;
    e.stopPropagation();
    if (onMap() && window.evMap && e.target.name === "city") {
      const id = parseInt(e.target.value || "0", 10);
      window.evMap.focusCity(id);
      const cu = new URL(window.location.href);
      if (id) cu.searchParams.set("city", id); else cu.searchParams.delete("city");
      history.replaceState({ live: true }, "", cu.toString());
      return;
    }
    const u = urlFor(form);
    u.searchParams.delete("page");
    load(u, true);
  });

  root.addEventListener("input", (e) => {
    if (!e.target.matches('input[name="q"]')) return;
    const form = e.target.closest("form");
    clearTimeout(timer);
    timer = setTimeout(() => { const u = urlFor(form); u.searchParams.delete("page"); load(u, false); }, 350);
  });

  root.addEventListener("submit", (e) => {
    const form = e.target;
    if (form.method.toLowerCase() !== "get") return;
    e.preventDefault();
    clearTimeout(timer);
    const u = urlFor(form);
    u.searchParams.delete("page");
    load(u, true);
  });

  root.addEventListener("click", (e) => {
    const toggle = e.target.closest("[data-toggle]");
    if (toggle && root.contains(toggle) && !toggle.dataset.bound) {
      const t = document.getElementById(toggle.dataset.toggle);
      if (t) { const open = t.classList.toggle("open"); toggle.setAttribute("aria-expanded", open ? "true" : "false"); }
      e.stopPropagation();
      return;
    }
    const a = e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || a.target) return;
    const u = new URL(a.href, window.location.href);
    if (!isLive(u)) return;
    e.preventDefault();
    load(u, true);
  });

  window.addEventListener("popstate", () => {
    const u = new URL(window.location.href);
    if (u.pathname === path) load(u, false);
  });
})();
