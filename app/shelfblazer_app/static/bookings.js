// Booking: click an entry of one's own to change it; click a free quarter of an hour on the week, or drag over several, to fill in From and To of the form below.
// The form works without this script; the script only saves typing. A click on one quarter gives an hour.
(function () {
  var table = document.querySelector("table.cal"), form = document.querySelector("form.bookform");
  if (!table) { return; }
  table.addEventListener("click", function (e) {      // a click on an entry that may be changed opens the page for it (its name is a link too)
    var td = e.target.closest ? e.target.closest("td.bk[data-change]") : null;
    if (td && !e.target.closest("a")) { window.location.href = td.getAttribute("data-change"); }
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
