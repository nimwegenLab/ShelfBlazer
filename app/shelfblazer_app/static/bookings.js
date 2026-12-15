// Booking: click an entry of one's own to change it in a small window; click a free quarter of an hour on the week, or drag over several, to fill in From and To of the form below.
// The form works without this script; the script only saves typing. A click on one quarter gives an hour.
(function () {
  var table = document.querySelector("table.cal"), form = document.querySelector("form.bookform");
  if (!table) { return; }
  var pop = document.getElementById("bookpop"), current = null;     // the small window: From, To and a cancel button, next to the entry
  var phone = window.matchMedia ? window.matchMedia("(max-width: 640px)") : { matches: false };
  function closePop() {
    if (!pop || !current) { return; }
    current.classList.remove("open");
    current = null;
    pop.hidden = true;
  }
  function openPop(td) {
    var change = pop.querySelector("form.popchange"), cancel = pop.querySelector("form.popcancel");
    var base = "/r/" + td.getAttribute("data-rid") + "/book/" + td.getAttribute("data-id");
    change.action = base;
    cancel.action = base + "/cancel";
    change.querySelector("input[name=start]").value = td.getAttribute("data-start");
    change.querySelector("input[name=end]").value = td.getAttribute("data-end");
    change.querySelector("input[name=start]").readOnly = td.hasAttribute("data-begun");      // a booking that has begun keeps its start
    if (current) { current.classList.remove("open"); }
    current = td;
    td.classList.add("open");
    pop.hidden = false;
    var rect = td.getBoundingClientRect(), width = pop.offsetWidth;
    if (phone.matches) {                                // on a phone the window sits at the bottom of the screen (the stylesheet)
      pop.style.left = "";
      pop.style.top = "";
    } else {
      var left = rect.right + 8;
      if (left + width > window.innerWidth - 8) { left = Math.max(8, rect.left - 8 - width); }       // no room on the right: on the left
      pop.style.left = (left + window.pageXOffset) + "px";
      pop.style.top = (rect.top + window.pageYOffset) + "px";
    }
    change.querySelector("input[name=end]").focus();
  }
  if (pop) {
    document.body.appendChild(pop);
    pop.querySelector(".popclose").addEventListener("click", function (e) { e.preventDefault(); closePop(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") { closePop(); } });
    document.addEventListener("click", function (e) {   // a click anywhere else closes it
      if (current && !pop.contains(e.target) && !(e.target.closest && e.target.closest("td.bk[data-change]"))) { closePop(); }
    });
  }
  table.addEventListener("click", function (e) {      // a click on an entry that may be changed opens the window for it (without a script its name is a link to a page)
    var td = e.target.closest ? e.target.closest("td.bk[data-change]") : null;
    if (!td || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey) { return; }
    e.preventDefault();
    if (pop) { if (current === td) { closePop(); } else { openPop(td); } } else { window.location.href = td.getAttribute("data-change"); }
  });
  if (!form) { return; }
  var from = form.querySelector("input[name=start]"), to = form.querySelector("input[name=end]");
  var cells = {};                                     // slot ("2026-12-14T09:00") -> the free cell that is not in the past
  table.querySelectorAll("td.free[data-slot]").forEach(function (td) {
    if (!td.classList.contains("past")) { cells[td.getAttribute("data-slot")] = td; }
  });

  function plus(slot, minutes) {                      // wall-clock arithmetic on the text, so a change of clocks does not matter
    var m = /^(\d+)-(\d+)-(\d+)T(\d+):(\d+)$/.exec(slot);
    return new Date(Date.UTC(+m[1], m[2] - 1, +m[3], +m[4], +m[5] + minutes)).toISOString().slice(0, 16);
  }
  function freeCell(el) { var td = el && el.closest ? el.closest("td.free") : null; return td && cells[td.getAttribute("data-slot")] === td ? td : null; }

  var anchor = null, picked = [];
  function mark(slots) {
    picked.forEach(function (s) { cells[s].classList.remove("pick"); });
    picked = slots;
    picked.forEach(function (s) { cells[s].classList.add("pick"); });
  }
  function reach(anchorSlot, slot) {                  // the free quarters from the first to the second, stopping at a booking or at midnight
    var step = slot < anchorSlot ? -15 : 15, out = [anchorSlot], s = anchorSlot;
    while (s !== slot) {
      s = plus(s, step);
      if (!cells[s] || s.slice(0, 10) !== anchorSlot.slice(0, 10)) { break; }
      out.push(s);
    }
    return out;
  }
  function finish() {
    if (!anchor) { return; }
    var slots = picked.slice().sort(), first = slots[0], last = slots[slots.length - 1];
    from.value = first;
    to.value = slots.length > 1 ? plus(last, 15) : plus(first, 60);
    anchor = null;
    mark([]);
    from.scrollIntoView({ block: "nearest" });
    form.querySelector("input[name=note]").focus();
  }

  table.addEventListener("mousedown", function (e) {
    var td = e.button === 0 ? freeCell(e.target) : null;
    if (!td) { return; }
    e.preventDefault();                               // no text selection while dragging
    anchor = td.getAttribute("data-slot");
    mark([anchor]);
  });
  table.addEventListener("mouseover", function (e) {
    var td = anchor ? freeCell(e.target) : null;
    if (td && td.getAttribute("data-slot").slice(0, 10) === anchor.slice(0, 10)) { mark(reach(anchor, td.getAttribute("data-slot"))); }     // a drag stays in its day
  });
  document.addEventListener("mouseup", finish);
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && anchor) { anchor = null; mark([]); }
  });
})();
