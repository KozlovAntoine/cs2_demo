// Every comment and reply on every post of @mbablyat_cs, read in the account's Instagram tab with its own
// session, through Instagram's web endpoints. Read only. content.js runs it; social_comments.py filters the dates.
globalThis.collectComments = async () => {
  const ACCOUNT = "mbablyat_cs";
  const ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
  const csrf = document.cookie.match(/csrftoken=([^;]+)/)?.[1] || "";
  const headers = { "X-IG-App-ID": "936619743392459", "X-Requested-With": "XMLHttpRequest", "X-CSRFToken": csrf };
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const get = async (path) => {
    const response = await fetch(path, { headers, credentials: "include" });
    if (!response.ok) throw new Error(`Instagram a répondu ${response.status} pour ${path.split("?")[0]}`);
    await pause(400);
    return response.json();
  };
  const iso = (seconds) => new Date(seconds * 1000).toISOString().replace(".000Z", "Z");
  const mediaId = (code) => [...code].reduce((n, c) => n * 64n + BigInt(ALPHABET.indexOf(c)), 0n).toString();

  if (!location.pathname.startsWith(`/${ACCOUNT}`)) throw new Error(`Ouvre https://www.instagram.com/${ACCOUNT}/ d’abord.`);
  // The profile grid loads as it scrolls: scroll until no new post shows up.
  let codes = [];
  for (let still = 0; still < 3; ) {
    window.scrollTo(0, document.body.scrollHeight);
    await pause(1500);
    const found = [...new Set([...document.querySelectorAll("a[href]")]
      .map((a) => a.getAttribute("href").match(/\/(?:p|reel)\/([\w-]+)/)?.[1]).filter(Boolean))];
    still = found.length > codes.length ? 0 : still + 1;
    codes = found;
  }
  window.scrollTo(0, 0);
  // The grid had not loaded yet (or a puzzle hides it): fail so the tab reloads and tries again.
  if (!codes.length) throw new Error("Aucun post sur la page du compte pour l’instant.");

  const posts = [], comments = [];
  const comment = (c, post, parent) => ({
    platform: "instagram", comment_id: String(c.pk), parent_id: parent, is_reply: parent !== null,
    created_at: iso(c.created_at_utc || c.created_at), text: c.text || "",
    author_id: String(c.user?.pk || c.user?.id || ""), author_handle: c.user?.username || "",
    author_name: c.user?.full_name || c.user?.username || "", owner: c.user?.username === ACCOUNT,
    post_id: post.id, post_url: post.url, post_published_at: post.published_at,
  });
  for (const code of codes) {
    const id = mediaId(code);
    const item = (await get(`/api/v1/media/${id}/info/`)).items?.[0];
    if (!item) continue;
    const post = { id, code, url: `https://www.instagram.com/p/${code}/`, published_at: iso(item.taken_at),
                   comment_count: item.comment_count || 0 };
    posts.push(post);
    if (!post.comment_count) continue;
    let cursor = null;
    do {
      const page = await get(`/api/v1/media/${id}/comments/?can_support_threading=true&permalink_enabled=false` +
                             (cursor ? `&min_id=${encodeURIComponent(cursor)}` : ""));
      for (const top of page.comments || []) {
        comments.push(comment(top, post, null));
        let replyCursor = null, more = top.child_comment_count > 0;
        while (more) {
          const replies = await get(`/api/v1/media/${id}/comments/${top.pk}/child_comments/` +
                                    (replyCursor ? `?max_id=${encodeURIComponent(replyCursor)}` : ""));
          for (const reply of replies.child_comments || []) comments.push(comment(reply, post, String(top.pk)));
          replyCursor = replies.next_max_child_cursor;
          more = Boolean(replies.has_more_tail_child_comments && replyCursor);
        }
      }
      cursor = page.has_more_headload_comments || page.has_more_comments ? page.next_min_id : null;
    } while (cursor);
  }

  const data = { platform: "instagram", account: ACCOUNT, collected_at: new Date().toISOString(), posts, comments };
  return data;
};
