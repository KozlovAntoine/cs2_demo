// Hands a tab's comments (or its error) to social_comments.py's local server, then closes the tab it opened.
chrome.runtime.onMessage.addListener((message, sender) => {
  const { run, platform, type, body } = message;
  fetch(`http://127.0.0.1:${run.port}/${type}/${platform}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Run-Token": run.token },
    body: JSON.stringify(body),
  }).catch(() => {}).finally(() => {
    if (type !== "retry" && sender.tab?.id !== undefined) chrome.tabs.remove(sender.tab.id);
  });
});
