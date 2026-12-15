// A very small stand-in for a browser page, enough to run static/bookings.js and press its buttons with the events a browser sends.
// Used by test_bookings_script.py; it implements only what that script uses.
function parse(sel) {
  var m = /^([a-z]*)((?:\.[\w-]+)*)((?:\[[^\]]+\])*)$/.exec(sel);
  if (!m) { throw new Error("selector not supported: " + sel); }
  return {
    tag: m[1], classes: m[2].split(".").filter(Boolean),
    attrs: (m[3].match(/\[[^\]]+\]/g) || []).map(function (a) { var kv = a.slice(1, -1).split("="); return [kv[0], kv.length > 1 ? kv[1] : null]; })
  };
}
function El(tag, attrs) {
  this.tag = tag; this.attrs = attrs || {}; this.children = []; this.parent = null; this.listeners = {}; this.hidden = false;
  this.value = ""; this.readOnly = false; this.style = {}; this.offsetWidth = 240; this.action = "";
  var self = this, cls = (this.attrs["class"] || "").split(" ").filter(Boolean);
  this.classList = {
    add: function (c) { if (cls.indexOf(c) < 0) { cls.push(c); } }, remove: function (c) { cls = cls.filter(function (x) { return x !== c; }); },
    contains: function (c) { return cls.indexOf(c) >= 0; }
  };
  this.classes = function () { return cls; };
  this.closest = function (sel) { for (var e = self; e; e = e.parent) { if (e.matches(sel)) { return e; } } return null; };
}
El.prototype.matches = function (sel) {
  var p = parse(sel), cls = this.classes();
  if (p.tag && this.tag !== p.tag) { return false; }
  for (var i = 0; i < p.classes.length; i++) { if (cls.indexOf(p.classes[i]) < 0) { return false; } }
  for (var j = 0; j < p.attrs.length; j++) {
    var a = p.attrs[j];
    if (!(a[0] in this.attrs)) { return false; }
    if (a[1] !== null && this.attrs[a[0]] !== a[1]) { return false; }
  }
  return true;
};
El.prototype.add = function (child) { if (child.parent) { child.parent.children.splice(child.parent.children.indexOf(child), 1); } child.parent = this; this.children.push(child); return child; };
El.prototype.appendChild = El.prototype.add;
El.prototype.all = function (sel) { var out = []; (function walk(e) { e.children.forEach(function (c) { if (c.matches(sel)) { out.push(c); } walk(c); }); })(this); return out; };
El.prototype.querySelectorAll = El.prototype.all;
El.prototype.querySelector = function (sel) { return this.all(sel)[0] || null; };
El.prototype.getAttribute = function (n) { return n in this.attrs ? this.attrs[n] : null; };
El.prototype.hasAttribute = function (n) { return n in this.attrs; };
El.prototype.contains = function (n) { for (var e = n; e; e = e.parent) { if (e === this) { return true; } } return false; };
El.prototype.addEventListener = function (type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); };
El.prototype.getBoundingClientRect = function () { return { left: 100, right: 200, top: 50, bottom: 60 }; };
El.prototype.focus = function () { document.focused = this; };
El.prototype.scrollIntoView = function () {};
Object.defineProperty(El.prototype, "parentNode", { get: function () { return this.parent; } });

var body = new El("body"), document = { body: body, listeners: {}, focused: null };
document.getElementById = function (id) { return body.all("div").filter(function (d) { return d.attrs.id === id; })[0] || null; };
document.querySelector = function (sel) { return body.querySelector(sel); };
document.addEventListener = El.prototype.addEventListener.bind(document);
var window = { matchMedia: function () { return { matches: false }; }, innerWidth: 1280, pageXOffset: 0, pageYOffset: 0, location: { href: "" } };

// fetch(): the requests are kept so that a test can answer them, in any order (or fail them), as the network might.
function Later() { this.fns = []; this.bad = []; this.done = false; this.value = undefined; this.failed = false; }
Later.prototype.then = function (fn) {
  var next = new Later(), self = this;
  function run() { try { var v = fn(self.value); if (v && v.then) { v.then(function (x) { next.resolve(x); }); } else { next.resolve(v); } } catch (e) { next.reject(e); } }
  if (this.done && !this.failed) { run(); } else if (this.done) { next.reject(this.value); } else { this.fns.push(run); this.bad.push(function () { next.reject(self.value); }); }
  return next;
};
Later.prototype["catch"] = function (fn) {
  var next = new Later(), self = this;
  function run() { try { next.resolve(fn(self.value)); } catch (e) { next.reject(e); } }
  if (this.done && this.failed) { run(); } else if (this.done) { next.resolve(this.value); } else { this.fns.push(function () { next.resolve(self.value); }); this.bad.push(run); }
  return next;
};
Later.prototype.resolve = function (v) { if (this.done) { return; } this.done = true; this.value = v; this.fns.forEach(function (f) { f(); }); };
Later.prototype.reject = function (e) { if (this.done) { return; } this.done = true; this.failed = true; this.value = e; this.bad.forEach(function (f) { f(); }); };
var fetches = [];
function fetch(url) { var later = new Later(); fetches.push({ url: url, later: later }); return later; }
function reply(n, message) { fetches[n].later.resolve({ ok: true, json: function () { return { message: message }; } }); }

// What a browser does: an event goes to the target and then up through its parents to the document.
function fire(target, type, props) {
  var ev = { type: type, target: target, button: 0, key: "", defaultPrevented: false, preventDefault: function () { this.defaultPrevented = true; } };
  for (var k in props || {}) { ev[k] = props[k]; }
  for (var e = target; e; e = e.parent) { (e.listeners[type] || []).forEach(function (fn) { fn(ev); }); }
  (document.listeners[type] || []).forEach(function (fn) { fn(ev); });
  return ev;
}
function td(cls, attrs) { return new El("td", Object.assign({ "class": cls }, attrs)); }
// A table with one column of free quarters from 09:00 and, optionally, a booking, plus the small window as the page has it.
// With opts.shown = [9, 11] the table shows only 09:00 to 10:45 of each day (as the page shows only the working hours), and with opts.days = 2 it has a
// second day, 2026-12-16, in p.cells2.
function page(opts) {
  var tattrs = { "class": "cal" };
  if (opts.shown) { tattrs["data-first"] = String(opts.shown[0]); tattrs["data-last"] = String(opts.shown[1]); }
  var table = body.add(new El("table", tattrs)), tbody = table.add(new El("tbody")), cells = {}, cells2 = {};
  var times = opts.shown ? ["09:00", "09:15", "09:30", "09:45", "10:00", "10:15", "10:30", "10:45"] : ["09:00", "09:15", "09:30", "09:45", "10:00", "10:15"];
  times.forEach(function (t) {
    var row = tbody.add(new El("tr"));
    cells[t] = row.add(td("free", { "data-slot": "2026-12-15T" + t }));
    if (opts.days === 2 && (opts.booked2 || []).indexOf(t) < 0) { cells2[t] = row.add(td("free", { "data-slot": "2026-12-16T" + t })); }   // a booked quarter has no free cell
  });
  var entry = tbody.add(new El("tr")).add(td("bk mine", { "data-change": "/r/KT-1/book/abc?week=2026-12-14", "data-rid": "KT-1", "data-id": "abc",
                                                          "data-start": "2026-12-15T11:00", "data-end": "2026-12-15T12:00" }));
  var pop = body.add(new El("div", { id: "bookpop", "class": "bookpop" }));
  pop.hidden = true;
  var change = pop.add(new El("form", { "class": "popchange" })), cancel = pop.add(new El("form", { "class": "popcancel" }));
  ["start", "end"].forEach(function (n) { change.add(new El("input", { name: n })); });
  var fresh = null;
  if (opts.fresh) {
    fresh = pop.add(new El("form", opts.dataItem ? { "class": "popnew", "data-item": opts.dataItem } : { "class": "popnew" })); fresh.hidden = true;
    if (opts.item) { fresh.add(new El("select", { name: "item" })); }
    ["start", "end", "note"].forEach(function (n) { fresh.add(new El("input", { name: n })); });
    fresh.add(new El("p", { "class": "err popwarn" })).hidden = true;
    fresh.add(new El("button", { "class": "primary" }));
    fresh.add(new El("a", { "class": "popclose" }));
  }
  change.add(new El("a", { "class": "popclose" }));
  var form = null;
  if (opts.form) { form = body.add(new El("form", { "class": "bookform" })); ["start", "end", "note"].forEach(function (n) { form.add(new El("input", { name: n })); }); }
  return { table: table, tbody: tbody, cells: cells, cells2: cells2, entry: entry, pop: pop, change: change, cancel: cancel, fresh: fresh, form: form,
           warn: fresh && fresh.querySelector(".popwarn"), book: fresh && fresh.querySelector("button.primary"), picker: fresh && fresh.querySelector("select[name=item]") };
}
function field(form, name) { return form.querySelector("input[name=" + name + "]").value; }
