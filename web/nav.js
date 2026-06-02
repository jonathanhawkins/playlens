/* PlayLens shared top nav — ONE reusable header, injected on every page (DRY).
 *
 * Usage on a page:
 *   <script src="/nav.js" data-sub="review · saved sessions"></script>
 * Optional page-specific controls (Start button, status badge, etc.): put them in
 *   <div id="nav-actions"> ... </div>
 * anywhere in the body and this component hoists them into the header's right side,
 * preserving their ids/JS wiring.
 *
 * Active link is highlighted from location.pathname. Edit NAV below in ONE place to
 * change the nav on every page.
 */
(function () {
  var NAV = [
    { href: "/live", label: "Live" },
    { href: "/review", label: "Review" },
    { href: "/survey", label: "Surveys" },
    { href: "/train", label: "Training" },
    { href: "/hud", label: "HUD" },
    { href: "/debug", label: "Debug" },
  ];

  var script = document.currentScript;
  var sub = (script && script.getAttribute("data-sub")) || "";
  var path = (location.pathname.replace(/\/+$/, "") || "/");

  var CSS = [
    "header.plnav{position:sticky;top:0;z-index:50;height:52px;display:flex;align-items:center;",
    "justify-content:space-between;padding:0 22px;background:rgba(13,13,22,.82);border-bottom:1px solid #1c1c28;",
    "backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);",
    "font:14px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Inter,system-ui,sans-serif}",
    ".plnav .plnav-brand{display:flex;align-items:baseline;gap:13px;min-width:0}",
    ".plnav-home{text-decoration:none;display:inline-flex;align-items:baseline}",
    ".plnav-mark{font-weight:700;letter-spacing:.24em;font-size:16px;color:#e8e8f0}",
    ".plnav-home:hover .plnav-mark{color:#fff}",
    ".plnav-sub{font-size:12px;color:#6b6b80;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
    ".plnav-right{display:flex;align-items:center;gap:14px}",
    ".plnav-link{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:#9a9ab0;text-decoration:none;",
    "padding:6px 13px;border-radius:999px;border:1px solid #2a2a3a;transition:color .2s,border-color .2s;white-space:nowrap}",
    ".plnav-link:hover{color:#e8e8f0;border-color:#4a4a60}",
    ".plnav-link.on{color:#39d98a;border-color:#2a6b4a;background:#112a1e}",
    ".plnav-actions{display:flex;align-items:center;gap:12px}",
    "@media (max-width:760px){.plnav-sub{display:none}.plnav-right{gap:7px}.plnav-link{padding:5px 9px;letter-spacing:.04em}}",
  ].join("");

  function links() {
    return NAV.map(function (n) {
      var on = (n.href === path) ? " on" : "";
      return '<a class="plnav-link' + on + '" href="' + n.href + '">' + n.label + "</a>";
    }).join("");
  }

  function mount() {
    if (document.querySelector("header.plnav")) return;
    var style = document.createElement("style");
    style.textContent = CSS;
    document.head.appendChild(style);

    var header = document.createElement("header");
    header.className = "plnav";
    header.innerHTML =
      '<div class="plnav-brand"><a class="plnav-home" href="/"><span class="plnav-mark">PLAYLENS</span></a>' +
      (sub ? '<span class="plnav-sub">' + sub + "</span>" : "") +
      "</div>" +
      '<nav class="plnav-right">' + links() + '<span class="plnav-actions" id="plnav-actions"></span></nav>';
    document.body.insertBefore(header, document.body.firstChild);

    // Hoist any page-specific controls into the header's actions slot (keeps ids + JS wiring).
    var slot = document.getElementById("nav-actions");
    if (slot) {
      var dest = header.querySelector("#plnav-actions");
      while (slot.firstChild) dest.appendChild(slot.firstChild);
      slot.parentNode.removeChild(slot);
    }
  }

  if (document.body) mount();
  else document.addEventListener("DOMContentLoaded", mount);
})();
