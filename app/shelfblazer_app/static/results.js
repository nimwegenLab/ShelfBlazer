// Search results: keys to move through them, and the copy buttons (design 6, "Keys and copying").
// Progressive enhancement: without this script the search, the links and the buttons' data are all still there.
// Keys work from the search box, focus stays there and only a highlight moves. Copy buttons carry what to copy (copylink.py);
// "{origin}" in it is replaced here by the address the person is using.
(function () {
  var form = document.querySelector("form[data-live]"), field = form && form.querySelector("input[type=search]");
  var box = document.getElementById("results"), cur = null, hint = null, flash = null, flashTimer = null;
  var mac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
  var OPT = mac ? "⌥" : "Alt+", CMD = mac ? "⌘" : "Ctrl+", ENTER = mac ? "↵" : "Enter";

  // ---- copying ----
  var status = document.createElement("div");
  status.className = "sr"; status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
  document.body.appendChild(status);

  function fallbackCopy(text, html) {
    // The older way, for pages where the clipboard interface is refused: copy from a hidden, selected element (rich when there is HTML).
    var was = document.activeElement, t = document.createElement("div"), ok = false;
    if (html) t.innerHTML = html; else t.textContent = text;
    t.style.cssText = "position:fixed;top:0;left:0;opacity:0;white-space:pre-wrap";
    document.body.appendChild(t);
    var range = document.createRange(), sel = window.getSelection(), kept = [];
    for (var i = 0; i < sel.rangeCount; i++) kept.push(sel.getRangeAt(i));
    range.selectNodeContents(t); sel.removeAllRanges(); sel.addRange(range);
    var onCopy = function (e) { e.clipboardData.setData("text/plain", text); if (html) e.clipboardData.setData("text/html", html); e.preventDefault(); };
    document.addEventListener("copy", onCopy);
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    document.removeEventListener("copy", onCopy);
    sel.removeAllRanges(); kept.forEach(function (r) { sel.addRange(r); });
    document.body.removeChild(t);
    if (was && was.focus) was.focus();
    return ok ? Promise.resolve() : Promise.reject(new Error("copy refused"));
  }
  function write(text, html) {
    var c = navigator.clipboard, again = function () { return fallbackCopy(text, html); };
    if (c && c.write && window.ClipboardItem && html) {
      var item = { "text/plain": new Blob([text], { type: "text/plain" }), "text/html": new Blob([html], { type: "text/html" }) };
      return c.write([new ClipboardItem(item)]).catch(function () { return c.writeText ? c.writeText(text) : Promise.reject(); }).catch(again);
    }
    if (c && c.writeText) return c.writeText(text).catch(again);
    return again();
  }
  function copy(btn) {
    var o = location.origin, text = (btn.getAttribute("data-copy-text") || "").split("{origin}").join(o);
    var html = (btn.getAttribute("data-copy-html") || "").split("{origin}").join(o), label = btn.getAttribute("data-copy-label") || "";
    write(text, html).then(function () {
      btn.setAttribute("data-state", "copied");
      setTimeout(function () { btn.removeAttribute("data-state"); }, 1600);
      status.textContent = ""; status.textContent = "Copied " + label;
      say("Copied " + label);
    }, function () {
      status.textContent = "Could not copy: select the link and copy it by hand.";
      say("Could not copy");
    });
  }
  document.addEventListener("click", function (e) {
    var btn = e.target.closest && e.target.closest(".copybtn");
    if (!btn) return;
    e.preventDefault(); e.stopPropagation();                    // a button inside a row must not also open the row
    copy(btn);
  });

  if (!form || !field || !box) return;                          // the rest is for pages with a live search

  // On Home the search button of the phone header (it stays in the same place on every page) puts the cursor in the box, as there is
  // nowhere else to go; elsewhere it is a link to Home.
  var headSearch = document.querySelector("a.headsearch");
  if (headSearch && form.classList.contains("homesearch")) headSearch.addEventListener("click", function (e) {
    e.preventDefault(); window.scrollTo(0, 0); field.focus(); field.select();
  });

  // ---- the highlight ----
  function items() { return Array.prototype.slice.call(box.querySelectorAll("tr[data-href], a[data-nav]")); }
  function setCur(el) {
    if (cur) { cur.classList.remove("kb-on"); cur.removeAttribute("aria-current"); }
    cur = el;
    if (cur) {
      if (!cur.id) cur.id = "kb-" + items().indexOf(cur);
      cur.classList.add("kb-on"); cur.setAttribute("aria-current", "true");
      field.setAttribute("aria-activedescendant", cur.id);
      if (cur.scrollIntoView) cur.scrollIntoView({ block: "nearest" });
    } else {
      field.removeAttribute("aria-activedescendant");
    }
    showHint();
  }
  function urlOf(el) { return el.tagName === "A" ? el.getAttribute("href") : el.getAttribute("data-href"); }
  function copyBtnOf(el) { return el && el.tagName === "TR" ? el.querySelector(".copybtn") : null; }
  function sectionOf(el) { return el.closest("section"); }
  function firstOfSection(list, sec) { for (var i = 0; i < list.length; i++) if (sectionOf(list[i]) === sec) return list[i]; return null; }
  function sections(list) {
    var out = [];
    list.forEach(function (el) { var s = sectionOf(el); if (s && out.indexOf(s) < 0) out.push(s); });
    return out;
  }

  function move(step) {
    var list = items();
    if (!list.length) return;
    var i = cur ? list.indexOf(cur) : -1;
    if (step > 0) setCur(list[Math.min(i + 1, list.length - 1)]);
    else if (i > 0) setCur(list[i - 1]);
    else setCur(null);                                           // up from the first result: back to just the box
  }
  function jump(step) {
    var list = items(), secs = sections(list);
    if (!list.length) return;
    if (!secs.length) { setCur(step > 0 ? list[list.length - 1] : list[0]); return; }      // one table: the ends
    var i = cur ? secs.indexOf(sectionOf(cur)) : -1;
    var next = step > 0 ? i + 1 : i - 1;
    if (next < 0 || next >= secs.length) { if (step < 0) setCur(null); return; }
    setCur(firstOfSection(list, secs[next]));
  }
  function whenSettled(fn) {
    if (!window.sbLiveBusy || !window.sbLiveBusy()) return fn();
    var once = function () { document.removeEventListener("results-settled", once); fn(); };
    document.addEventListener("results-settled", once);
  }
  function open(newTab) {
    var url = urlOf(cur);
    if (newTab) window.open(url, "_blank", "noopener"); else window.location.href = url;
  }
  function copyCurrent() {
    var target = cur || items().filter(function (el) { return el.tagName === "TR"; })[0];
    var btn = copyBtnOf(target);
    if (btn) copy(btn);
  }

  field.addEventListener("keydown", function (e) {
    if (e.isComposing || e.keyCode === 229) return;
    var alt = e.altKey, meta = e.metaKey || e.ctrlKey;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (e.shiftKey) return;
      e.preventDefault();
      var step = e.key === "ArrowDown" ? 1 : -1;
      if (alt) jump(step); else if (!meta) move(step);
    } else if (e.key === "Enter") {
      if (alt) { e.preventDefault(); whenSettled(copyCurrent); }
      else if (cur) { e.preventDefault(); open(meta); }
      // nothing highlighted: the form is sent as always (an exact ID opens, and so does a scanned code)
    } else if (e.key === "Escape") {
      if (cur) { e.preventDefault(); setCur(null); }
    }
  });
  field.addEventListener("input", function () { setCur(null); });
  document.addEventListener("results-updated", function () { cur = null; field.removeAttribute("aria-activedescendant"); showHint(); });

  // Esc anywhere else on the page goes back to the search box; coming back to the window selects what was typed, to type over it.
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape" || e.defaultPrevented || e.target === field) return;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable || document.querySelector("dialog[open]")) return;
    e.preventDefault(); field.focus(); field.select();
  });
  window.addEventListener("focus", function () { if (document.activeElement === field) field.select(); });

  // ---- the line of hints above the results (not on touch screens: the style sheet hides it) ----
  hint = document.createElement("p");
  hint.className = "keyhint"; hint.setAttribute("aria-hidden", "true");
  // In a narrow window the owner filter of a list has a line of its own (style sheet): the hints share it, on its left.
  var pick = form.querySelector(".ownerfilter"), narrow = window.matchMedia("(max-width: 640px)");
  function place() {
    if (pick && narrow.matches) pick.insertBefore(hint, pick.firstChild);
    else box.parentNode.insertBefore(hint, box);
  }
  place();
  if (narrow.addEventListener) narrow.addEventListener("change", place);
  function k(text) { var el = document.createElement("kbd"); el.textContent = text; return el; }
  function say(text) {
    flash = text; clearTimeout(flashTimer);
    flashTimer = setTimeout(function () { flash = null; showHint(); }, 2000);
    showHint();
  }
  function showHint() {
    if (!hint) return;
    hint.textContent = "";
    var list = items();
    if (flash) { hint.appendChild(document.createTextNode(flash)); hint.hidden = false; return; }
    if (!list.length) { hint.hidden = true; return; }
    hint.hidden = false;
    var parts = cur
      ? [[ENTER, "open"], [CMD + ENTER, "new tab"], [OPT + ENTER, "copy link"], [OPT + "↓", "next type"], ["Esc", "stop"]]
      : [["↓", "browse the results"], [OPT + ENTER, "copy the first link"]];
    if (cur && cur.tagName === "A") parts = [[ENTER, "open"], [CMD + ENTER, "new tab"], ["Esc", "stop"]];
    if (sections(list).length < 2) parts = parts.filter(function (p) { return p[1] !== "next type"; });
    parts.forEach(function (p, i) {
      if (i) hint.appendChild(document.createTextNode(" · "));
      hint.appendChild(k(p[0])); hint.appendChild(document.createTextNode(" " + p[1]));
    });
  }
  showHint();
})();
