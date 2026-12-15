// Booking: click an entry of one's own to change it in a small window; click a free quarter of an hour on the calendar, or drag over several, to book:
// on the page of an item the click fills in From and To of the form below it; on My bookings it opens a small window to choose the item.
// The pages work without this script (an entry's name is a link, and the item page has its form); the script saves clicks and typing.
(function () {
  var table = document.querySelector("table.cal"), form = document.querySelector("form.bookform");
  if (!table) { return; }
  var lastPick = 0;                                   // when a pick on the calendar last ended (see the click that follows it)
  var pop = document.getElementById("bookpop"), current = null;     // the small window, next to the entry or the free time
  var change = pop && pop.querySelector("form.popchange"), cancel = pop && pop.querySelector("form.popcancel"), fresh = pop && pop.querySelector("form.popnew");
  var phone = window.matchMedia ? window.matchMedia("(max-width: 640px)") : { matches: false };

  // What is in the way: once the window has an item, a start and an end it asks the server (GET /me/bookings/check), says what it is in red
  // and does not let the booking be sent. The server checks again when the booking is made, so this only saves a round trip.
  var warn = fresh && fresh.querySelector(".popwarn"), bookButton = fresh && fresh.querySelector("button.primary"), picker = fresh && fresh.querySelector("select[name=item]");
  var asked = 0, stopped = false;
  function say(text) {
    stopped = !!text;
    warn.textContent = text;
    warn.hidden = !text;
    bookButton.disabled = stopped;
  }
  function check() {
    if (!fresh || !warn) { return; }
    var item = picker ? picker.value : fresh.getAttribute("data-item");
    var start = fresh.querySelector("input[name=start]").value, end = fresh.querySelector("input[name=end]").value;
    var mine = ++asked;                                // an answer to an earlier question is not for this one
    if (!item || !start || !end || end <= start) { say(""); return; }
    fetch("/me/bookings/check?item=" + encodeURIComponent(item) + "&start=" + encodeURIComponent(start) + "&end=" + encodeURIComponent(end), { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : { message: "" }; })
      .then(function (d) { if (mine === asked) { say(d.message || ""); } })
      .catch(function () { if (mine === asked) { say(""); } });
  }
  if (fresh && warn) {
    [picker, fresh.querySelector("input[name=start]"), fresh.querySelector("input[name=end]")].forEach(function (el) {
      if (el) { ["change", "input"].forEach(function (type) { el.addEventListener(type, check); }); }
    });
    fresh.addEventListener("submit", function (e) { if (stopped) { e.preventDefault(); } });
  }

  function show(mode) {                               // the window has a part to change a booking and a part to make one
    if (change) { change.hidden = cancel.hidden = mode !== "change"; }
    if (fresh) { fresh.hidden = mode !== "new"; }
  }
  function place(rect) {
    var width = pop.offsetWidth;
    if (phone.matches) {                              // on a phone the window sits at the bottom of the screen (the stylesheet)
      pop.style.left = "";
      pop.style.top = "";
      return;
    }
    var left = rect.right + 8;
    if (left + width > window.innerWidth - 8) { left = Math.max(8, rect.left - 8 - width); }       // no room on the right: on the left
    pop.style.left = (left + window.pageXOffset) + "px";
    pop.style.top = (rect.top + window.pageYOffset) + "px";
  }
  function closePop() {
    if (!pop || pop.hidden) { return; }
    if (current) { current.classList.remove("open"); }
    current = null;
    pop.hidden = true;
  }
  function openPop(td) {                              // change or cancel the booking of this entry
    var base = "/r/" + td.getAttribute("data-rid") + "/book/" + td.getAttribute("data-id");
    change.action = base;
    cancel.action = base + "/cancel";
    change.querySelector("input[name=start]").value = td.getAttribute("data-start");
    change.querySelector("input[name=end]").value = td.getAttribute("data-end");
    change.querySelector("input[name=start]").readOnly = td.hasAttribute("data-begun");      // a booking that has begun keeps its start
    if (current) { current.classList.remove("open"); }
    current = td;
    td.classList.add("open");
    show("change");
    pop.hidden = false;
    place(td.getBoundingClientRect());
    change.querySelector("input[name=end]").focus();
  }
  function openNew(start, end, td) {                  // choose an item and book the time that was picked on the calendar
    if (current) { current.classList.remove("open"); }
    current = null;
    fresh.querySelector("input[name=start]").value = start;
    fresh.querySelector("input[name=end]").value = end;
    fresh.querySelector("input[name=note]").value = "";
    say("");
    show("new");
    pop.hidden = false;
    place(td.getBoundingClientRect());
    check();
    (picker || fresh.querySelector("input[name=note]")).focus();
  }
  if (pop) {
    document.body.appendChild(pop);
    pop.querySelectorAll(".popclose").forEach(function (a) { a.addEventListener("click", function (e) { e.preventDefault(); closePop(); }); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") { closePop(); } });
    document.addEventListener("click", function (e) {   // a click anywhere else closes it
      var t = e.target.closest ? e.target : e.target.parentNode;
      if (Date.now() - lastPick < 400) { return; }      // after a drag the click goes to the table, not to a free quarter: it is not a click elsewhere
      if (pop.hidden || pop.contains(t) || t.closest("td.bk[data-change]") || (fresh && t.closest("td.free[data-slot]"))) { return; }
      closePop();
    });
  }
  table.addEventListener("click", function (e) {      // a click on an entry that may be changed opens the window for it (without a script its name is a link to a page)
    var td = e.target.closest ? e.target.closest("td.bk[data-change]") : null;
    if (!td || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey) { return; }
    e.preventDefault();
    if (change) { if (current === td) { closePop(); } else { openPop(td); } } else { window.location.href = td.getAttribute("data-change"); }
  });
  if (!form && !fresh) { return; }

  var from = form && form.querySelector("input[name=start]"), to = form && form.querySelector("input[name=end]");
  var cells = {};                                     // slot ("2026-12-14T09:00") -> the free cells of that time that are not in the past (a day may have several columns)
  table.querySelectorAll("td.free[data-slot]").forEach(function (td) {
    if (!td.classList.contains("past")) { var s = td.getAttribute("data-slot"); (cells[s] = cells[s] || []).push(td); }
  });

  function plus(slot, minutes) {                      // wall-clock arithmetic on the text, so a change of clocks does not matter
    var m = /^(\d+)-(\d+)-(\d+)T(\d+):(\d+)$/.exec(slot);
    return new Date(Date.UTC(+m[1], m[2] - 1, +m[3], +m[4], +m[5] + minutes)).toISOString().slice(0, 16);
  }
  function freeCell(el) { var td = el && el.closest ? el.closest("td.free") : null; return td && cells[td.getAttribute("data-slot")] ? td : null; }

  var anchor = null, anchorCell = null, picked = [];
  function mark(slots) {
    picked.forEach(function (s) { cells[s].forEach(function (td) { td.classList.remove("pick"); }); });
    picked = slots;
    picked.forEach(function (s) { cells[s].forEach(function (td) { td.classList.add("pick"); }); });
  }
  var firstHour = +(table.getAttribute("data-first") || 0), lastHour = +(table.getAttribute("data-last") || 24);   // the hours the table shows
  function hidden(slot) { var h = +slot.slice(11, 13); return h < firstHour || h >= lastHour; }
  function reach(anchorSlot, slot) {                  // the free quarters from the first to the second, over several days if need be,
    var step = slot < anchorSlot ? -15 : 15, out = [anchorSlot], s = anchorSlot;       // stopping at a booking (or the past)
    while (s !== slot) {
      s = plus(s, step);
      if (hidden(s)) { continue; }                    // the hours that are not shown (night): nothing to see; the server and the question say if something is there
      if (!cells[s]) { break; }
      out.push(s);
    }
    return out;
  }
  function finish() {
    if (!anchor) { return; }
    var slots = picked.slice().sort(), first = slots[0], last = slots[slots.length - 1];
    var start = first, end = slots.length > 1 ? plus(last, 15) : plus(first, 60), td = anchorCell;
    anchor = null;
    mark([]);
    lastPick = Date.now();
    if (fresh) { openNew(start, end, td); return; }
    from.value = start;
    to.value = end;
    from.scrollIntoView({ block: "nearest" });
    form.querySelector("input[name=note]").focus();
  }

  table.addEventListener("mousedown", function (e) {
    var td = e.button === 0 ? freeCell(e.target) : null;
    if (!td) { return; }
    e.preventDefault();                               // no text selection while dragging
    closePop();
    anchor = td.getAttribute("data-slot");
    anchorCell = td;
    mark([anchor]);
  });
  table.addEventListener("mouseover", function (e) {
    var td = anchor ? freeCell(e.target) : null;
    if (td) { mark(reach(anchor, td.getAttribute("data-slot"))); }
  });
  document.addEventListener("mouseup", finish);
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && anchor) { anchor = null; mark([]); }
  });
})();
