// Every comment and reply on every video of @mbablyat_cs, read in the account's TikTok tab with its own session,
// through TikTok's web endpoints. Read only. content.js runs it; social_comments.py filters the dates.
globalThis.collectComments = async () => {
  const ACCOUNT = "mbablyat_cs";
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const get = async (path) => {
    const response = await fetch(path, { credentials: "include" });
    const text = await response.text();
    await pause(500);
    try {
      const data = JSON.parse(text);
      if (data.status_code === 0) return data;
    } catch (error) { /* an HTML page: a puzzle or a sign-in wall */ }
    throw new Error(`TikTok a refusé ${path.split("?")[0]} (${response.status}) : résous le puzzle s’il y en a un, puis relance.`);
  };
  const iso = (seconds) => new Date(seconds * 1000).toISOString().replace(".000Z", "Z");

  if (!location.pathname.startsWith(`/@${ACCOUNT}`)) throw new Error(`Ouvre https://www.tiktok.com/@${ACCOUNT} d’abord.`);
  // The video grid loads as it scrolls: scroll until no new video shows up.
  let ids = [];
  for (let still = 0; still < 3; ) {
    window.scrollTo(0, document.body.scrollHeight);
    await pause(1500);
    const found = [...new Set([...document.querySelectorAll(`a[href*="/@${ACCOUNT}/video/"]`)]
      .map((a) => a.href.match(/\/video\/(\d+)/)?.[1]).filter(Boolean))];
    still = found.length > ids.length ? 0 : still + 1;
    ids = found;
  }
  window.scrollTo(0, 0);
  // The grid had not loaded yet (or a puzzle hides it): fail so the tab reloads and tries again.
  if (!ids.length) throw new Error("Aucune vidéo sur la page du compte pour l’instant.");

  const posts = [], comments = [];
  const comment = (c, post, parent) => ({
    platform: "tiktok", comment_id: String(c.cid), parent_id: parent, is_reply: parent !== null,
    created_at: iso(c.create_time), text: c.text || "",
    author_id: String(c.user?.uid || ""), author_handle: c.user?.unique_id || "",
    author_name: c.user?.nickname || c.user?.unique_id || "", owner: c.user?.unique_id === ACCOUNT,
    post_id: post.id, post_url: post.url, post_published_at: post.published_at,
  });
  for (const id of ids) {
    // A TikTok id starts with the video's Unix time.
    const post = { id, url: `https://www.tiktok.com/@${ACCOUNT}/video/${id}`,
                   published_at: iso(Number(BigInt(id) >> 32n)), comment_count: 0 };
    posts.push(post);
    let cursor = 0, more = true;
    while (more) {
      const page = await get(`/api/comment/list/?aid=1988&aweme_id=${id}&count=50&cursor=${cursor}`);
      post.comment_count = page.total || post.comment_count;
      for (const top of page.comments || []) {
        comments.push(comment(top, post, null));
        let replyCursor = 0, replyMore = top.reply_comment_total > 0;
        while (replyMore) {
          const replies = await get(`/api/comment/list/reply/?aid=1988&item_id=${id}&comment_id=${top.cid}` +
                                    `&count=50&cursor=${replyCursor}`);
          for (const reply of replies.comments || []) comments.push(comment(reply, post, String(top.cid)));
          replyMore = Boolean(replies.has_more) && replies.cursor > replyCursor;
          replyCursor = replies.cursor;
        }
      }
      more = Boolean(page.has_more) && page.cursor > cursor;
      cursor = page.cursor;
    }
  }

  const data = { platform: "tiktok", account: ACCOUNT, collected_at: new Date().toISOString(), posts, comments };
  return data;
};
