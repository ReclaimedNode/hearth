// ?drill=<turn>: drill.py (and preflight) open the page this way to prove the page itself stays on the LAN.
// The page reports every URL it fetched (resource timing) into that turn, once at load and again after start-up calls.
(function () {
  "use strict";
  const turn = new URLSearchParams(location.search).get("drill");
  if (!turn) return;
  function report() {
    const entries = [{ name: location.href, initiatorType: "document", startTime: 0 }].concat(
      performance.getEntriesByType("resource").map((e) => ({ name: e.name, initiatorType: e.initiatorType, startTime: Math.round(e.startTime) })));
    fetch("/drill/browser", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ turn, entries }) }).catch(() => {});
  }
  const go = () => { report(); setTimeout(report, 2500); setTimeout(report, 6000); };
  if (document.readyState === "complete") go(); else addEventListener("load", go);
})();
