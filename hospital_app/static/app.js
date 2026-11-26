// theme (light / dark), saved on this phone
(function () {
  var root = document.documentElement, t = null;
  try { t = localStorage.getItem("theme"); } catch (e) {}
  if (!t && window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches) t = "dark";
  if (t === "dark") root.setAttribute("data-theme", "dark");
  window.toggleTheme = function () {
    var d = root.getAttribute("data-theme") === "dark";
    if (d) root.removeAttribute("data-theme"); else root.setAttribute("data-theme", "dark");
    try { localStorage.setItem("theme", d ? "light" : "dark"); } catch (e) {}
    var m = document.querySelector('meta[name=theme-color]');
  };
})();
document.addEventListener("DOMContentLoaded", function () {
  // confirm before dangerous buttons
  document.querySelectorAll("form[data-confirm]").forEach(function (f) {
    f.addEventListener("submit", function (e) { if (!confirm(f.getAttribute("data-confirm"))) e.preventDefault(); });
  });
  // show birthday while the IC is typed (YYMMDD)
  var ic = document.getElementById("ic"), out = document.getElementById("dobout");
  if (ic && out) ic.addEventListener("input", function () {
    var d = ic.value.replace(/\D/g, ""); if (d.length < 6) { out.textContent = ""; return; }
    var yy = +d.slice(0, 2), mm = d.slice(2, 4), dd = d.slice(4, 6), cur = new Date().getFullYear() % 100;
    var y = yy <= cur ? 2000 + yy : 1900 + yy, dt = new Date(y + "-" + mm + "-" + dd);
    if (dt > new Date()) y -= 100;
    out.textContent = out.dataset.label + ": " + y + "-" + mm + "-" + dd;
  });
  // password rule ticks
  var pw = document.getElementById("pw");
  if (pw) pw.addEventListener("input", function () {
    var v = pw.value, ok = [v.length >= 8, /[A-Z]/.test(v), /[!-\/:-@\[-`{-~]/.test(v)];
    document.querySelectorAll(".rules li").forEach(function (li, i) { li.classList.toggle("ok", ok[i]); });
  });
  // pick a picture: show it straight away
  document.querySelectorAll("input[type=file][data-auto]").forEach(function (i) {
    i.addEventListener("change", function () { if (i.files.length) i.form.submit(); });
  });
});
if ("serviceWorker" in navigator) window.addEventListener("load", function () { navigator.serviceWorker.register("/sw.js").catch(function () {}); });
