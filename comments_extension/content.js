// Runs the page's collector when social_comments.py opened this tab: its address ends with
// #cs2-comments=<port>-<token>-<minutes>. The run is kept in the tab's sessionStorage, so when the collector fails
// (signed out, a TikTok puzzle) the tab reloads every 10 s and tries again until the minutes are up.
(() => {
  const KEY = "cs2-comments-run";
  const match = location.hash.match(/cs2-comments=(\d+)-(\w+)-(\d+)/);
  if (match) {
    const run = { port: match[1], token: match[2], deadline: Date.now() + Number(match[3]) * 60_000 };
    sessionStorage.setItem(KEY, JSON.stringify(run));
    history.replaceState(null, "", location.pathname + location.search);
  }
  const run = JSON.parse(sessionStorage.getItem(KEY) || "null");
  if (!run) return;
  const platform = location.hostname.includes("tiktok") ? "tiktok" : "instagram";
  const send = (type, body) => chrome.runtime.sendMessage({ type, run, platform, body });

  const start = async () => {
    await new Promise((resolve) => setTimeout(resolve, 4000));
    try {
      const data = await globalThis.collectComments();
      sessionStorage.removeItem(KEY);
      send("done", data);
    } catch (error) {
      const last = Date.now() > run.deadline;
      if (last) sessionStorage.removeItem(KEY);
      send(last ? "failed" : "retry", { error: error.message });
      if (!last) setTimeout(() => location.reload(), 10_000);
    }
  };
  document.readyState === "complete" ? start() : window.addEventListener("load", start, { once: true });
})();
