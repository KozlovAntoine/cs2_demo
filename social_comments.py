"""Comments of @mbablyat_cs on YouTube, Instagram and TikTok, gathered in one list for a date-time range.

YouTube is read by its API. Instagram and TikTok have no API for this: their pages open in the running Chrome, in
the profile signed in to the account, where the comments extension (comments_extension/, installed once) reads
every comment of every post with that profile's sessions and sends them back. Each read is kept in .local/comments/;
with --no-collect, the newest kept read of each platform is used instead.

A comment counts when it was written inside the range, whatever the date of its post. The account's own comments
and replies are kept but marked "owner", so a draw can leave them out.

    python social_comments.py --from "2026-12-01" --to "2026-12-23 23:59"

Times without a zone are the computer's local time. The list is written to exports/comments/ as JSON and CSV.
"""
import argparse
import csv
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from utility_video import ROOT

ACCOUNT = "mbablyat_cs"
YOUTUBE_CHANNEL = "UCRWVha9rLdm5vgti_C5lsTg"
PLATFORMS = ("youtube", "instagram", "tiktok")
OUTPUT = ROOT / "exports" / "comments"
COLLECTED = ROOT / ".local" / "comments"
YOUTUBE_KEY_FILE = ROOT / ".local" / "youtube" / "api_key.txt"
YOUTUBE_API = "https://www.googleapis.com/youtube/v3/"
PAGES = {"instagram": f"https://www.instagram.com/{ACCOUNT}/", "tiktok": f"https://www.tiktok.com/@{ACCOUNT}"}
# Instagram and TikTok are read in the Chrome profile signed in to this Google account.
CHROME_ACCOUNT = "mbablyat"
CHROME_STATE = Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "User Data" / "Local State"
CHROMES = [Path(os.environ.get(name, "")) / "Google" / "Chrome" / "Application" / "chrome.exe"
           for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
FIELDS = ("platform", "created_at", "author_handle", "author_name", "author_id", "text", "is_reply", "owner",
          "post_url", "post_published_at", "comment_id", "parent_id")


def parse_moment(text, end=False):
    """A date or a date and time; a bare date is the start of that day, or its last second for the range's end."""
    text = text.strip().replace("T", " ")
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            moment = datetime.strptime(text, pattern)
        except ValueError:
            continue
        if pattern == "%Y-%m-%d" and end:
            moment = moment.replace(hour=23, minute=59, second=59)
        return moment.astimezone()
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"Date illisible : {text} (exemple : 2026-12-23 23:59)") from None
    return moment if moment.tzinfo else moment.astimezone()


def iso(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def moment_of(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# --- YouTube -------------------------------------------------------------------------------------------------


def youtube_get(path, params):
    """A Data API read: with the API key when there is one, else with the app's OAuth connection."""
    import youtube_publish

    key = YOUTUBE_KEY_FILE.read_text(encoding="utf-8").strip() if YOUTUBE_KEY_FILE.exists() else ""
    url = YOUTUBE_API + path + "?" + urllib.parse.urlencode({**params, **({"key": key} if key else {})})
    if not key:
        return youtube_publish.api_get(url)
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise ValueError(youtube_publish.google_error(error)) from None


def youtube_comment(snippet, comment_id, video_id, parent_id=None):
    author = snippet.get("authorDisplayName") or ""
    author_id = (snippet.get("authorChannelId") or {}).get("value") or ""
    return {
        "platform": "youtube", "comment_id": comment_id, "parent_id": parent_id, "is_reply": parent_id is not None,
        "created_at": snippet["publishedAt"], "text": snippet.get("textOriginal") or snippet.get("textDisplay") or "",
        "author_id": author_id, "author_handle": author.lstrip("@"), "author_name": author,
        "owner": author_id == YOUTUBE_CHANNEL, "post_url": f"https://youtube.com/shorts/{video_id}",
        "post_id": video_id, "post_published_at": None,
    }


def youtube_comments():
    """Every comment and reply on the channel's videos: a reply inside the range can sit under an old thread."""
    comments, token = [], None
    while True:
        page = youtube_get("commentThreads", {
            "part": "snippet,replies", "allThreadsRelatedToChannelId": YOUTUBE_CHANNEL, "maxResults": 100,
            "textFormat": "plainText", **({"pageToken": token} if token else {})})
        for thread in page.get("items", ()):
            top, video = thread["snippet"]["topLevelComment"], thread["snippet"]["videoId"]
            comments.append(youtube_comment(top["snippet"], top["id"], video))
            replies = (thread.get("replies") or {}).get("comments") or []
            if thread["snippet"].get("totalReplyCount", 0) > len(replies):
                replies = youtube_replies(top["id"])
            comments += [youtube_comment(reply["snippet"], reply["id"], video, top["id"]) for reply in replies]
        token = page.get("nextPageToken")
        if not token:
            break
    published = youtube_published({comment["post_id"] for comment in comments})
    for comment in comments:
        comment["post_published_at"] = published.get(comment["post_id"])
    return comments


def youtube_published(video_ids):
    """Each video's publish time, read 50 at a time."""
    ids, published = sorted(video_ids), {}
    for start in range(0, len(ids), 50):
        page = youtube_get("videos", {"part": "snippet", "id": ",".join(ids[start:start + 50]), "maxResults": 50})
        for video in page.get("items", ()):
            published[video["id"]] = video["snippet"]["publishedAt"]
    return published


def youtube_replies(parent_id):
    replies, token = [], None
    while True:
        page = youtube_get("comments", {"part": "snippet", "parentId": parent_id, "maxResults": 100,
                                        "textFormat": "plainText", **({"pageToken": token} if token else {})})
        replies += page.get("items", [])
        token = page.get("nextPageToken")
        if not token:
            return replies


# --- Instagram and TikTok: read in Chrome by the comments extension ------------------------------------------


def chrome_profile():
    """The folder of the Chrome profile signed in to the account's Google address."""
    try:
        profiles = json.loads(CHROME_STATE.read_text(encoding="utf-8"))["profile"]["info_cache"]
    except (OSError, ValueError, KeyError):
        return None
    return next((folder for folder, info in profiles.items()
                 if (info.get("user_name") or "").lower().startswith(f"{CHROME_ACCOUNT}@")), None)


def collect_in_chrome(platforms, wait, profile=None, report=print):
    """Instagram and TikTok read now, in the running Chrome's account profile. Returns the platforms read.

    A local server waits for the extension: each platform's tab opens on a link carrying the server's port and a
    one-time token, the extension reads the comments there, posts them here and closes the tab."""
    profile = profile or chrome_profile()
    chrome = next((path for path in CHROMES if path.exists()), None)
    if not chrome:
        raise ValueError("Chrome introuvable.")
    if not profile:
        raise ValueError(f"Aucun profil Chrome connecté à {CHROME_ACCOUNT}@… : donne-le avec --chrome-profile.")
    token, results, warned, lock = secrets.token_hex(16), {}, set(), threading.Lock()
    COLLECTED.mkdir(parents=True, exist_ok=True)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            parts = self.path.strip("/").split("/")
            if (self.headers.get("X-Run-Token") != token or len(parts) != 2
                    or parts[0] not in ("done", "retry", "failed") or parts[1] not in platforms):
                self.send_response(403)
                self.end_headers()
                return
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            self.send_response(204)
            self.end_headers()
            kind, platform = parts
            with lock:
                if platform in results:
                    return
                if kind == "done" and body.get("platform") == platform:
                    stamp = body["collected_at"][:16].replace(":", "-").replace("T", "-")
                    path = COLLECTED / f"comments-{platform}-{stamp}.json"
                    path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
                    results[platform] = True
                    report(f"  {platform} : {len(body['posts'])} posts, {len(body['comments'])} commentaires lus")
                elif kind == "failed":
                    results[platform] = False
                    report(f"  {platform} : abandon · {body.get('error')}")
                elif platform not in warned:
                    warned.add(platform)
                    report(f"  {platform} : {body.get('error')}\n    → nouvel essai toutes les 10 s pendant {wait:g} min "
                           "(si l’onglet demande une connexion ou un puzzle, fais-le dans Chrome).")

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    run = f"#cs2-comments={server.server_port}-{token}-{max(1, round(wait))}"
    subprocess.Popen([str(chrome), f"--profile-directory={profile}", *(PAGES[p] + run for p in platforms)])
    deadline = time.time() + max(1, round(wait)) * 60 + 90
    while time.time() < deadline and len(results) < len(platforms):
        time.sleep(0.5)
    server.shutdown()
    for platform in platforms:
        if platform not in results:
            report(f"  {platform} : pas de réponse. L’extension « CS2 Utilities · commentaires » est-elle installée "
                   "dans ce profil ? (voir comments_extension/README.md)")
    return [platform for platform, ok in results.items() if ok]


def newest_read(platform):
    files = sorted(COLLECTED.glob(f"comments-{platform}-*.json"), key=lambda path: path.stat().st_mtime)
    return files[-1] if files else None


# --- Gathering -----------------------------------------------------------------------------------------------


def on_posts(comments, posted_from, posted_to, report=print):
    """The comments under a post published inside [posted_from, posted_to]; either end may be None (open)."""
    if not posted_from and not posted_to:
        return comments
    kept, unknown = [], 0
    for comment in comments:
        if not comment.get("post_published_at"):
            unknown += 1
            continue
        published = moment_of(comment["post_published_at"])
        if (not posted_from or published >= posted_from) and (not posted_to or published <= posted_to):
            kept.append(comment)
    if unknown:
        report(f"  {unknown} commentaire(s) sous un post dont la date de publication est inconnue : écartés.")
    return kept


def gather(since, until, platforms, report=print, posted_from=None, posted_to=None):
    """The comments written in [since, until], under posts published in [posted_from, posted_to] when given."""
    comments, sources = [], {}
    for platform in platforms:
        if platform == "youtube":
            try:
                found = youtube_comments()
                sources["youtube"] = "API YouTube"
            except ValueError as error:
                report(f"YouTube : {error}")
                continue
        else:
            path = newest_read(platform)
            if not path:
                report(f"{platform} : aucune lecture enregistrée.")
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            collected = moment_of(data["collected_at"])
            if collected < until < datetime.now().astimezone():
                report(f"{platform} : lu le {collected.astimezone():%d/%m %H:%M}, avant la fin de la période : "
                       "les commentaires plus récents n’y sont pas.")
            found = data["comments"]
            sources[platform] = f"lu le {collected.astimezone():%d/%m/%Y %H:%M}"
        comments += [comment for comment in found if since <= moment_of(comment["created_at"]) <= until]
    unique = {(comment["platform"], comment["comment_id"]): comment for comment in comments}
    comments = on_posts(list(unique.values()), posted_from, posted_to, report)
    return sorted(comments, key=lambda comment: comment["created_at"]), sources


def write(comments, sources, since, until, posted_from=None, posted_to=None):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    name = f"comments {since:%Y-%m-%d %H-%M} to {until:%Y-%m-%d %H-%M}"
    data = {"account": ACCOUNT, "from": iso(since), "to": iso(until),
            "posted_from": iso(posted_from) if posted_from else None,
            "posted_to": iso(posted_to) if posted_to else None, "generated_at": iso(datetime.now()),
            "sources": sources, "comments": comments}
    json_path = OUTPUT / f"{name}.json"
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    with (OUTPUT / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, FIELDS, extrasaction="ignore", delimiter=";")
        writer.writeheader()
        for comment in comments:
            local = moment_of(comment["created_at"]).astimezone()
            writer.writerow({**comment, "created_at": f"{local:%Y-%m-%d %H:%M:%S}"})
    return json_path


def add_range_options(parser):
    """The command-line options shared with giveaway_draw.py: the range and how Instagram / TikTok are read."""
    parser.add_argument("--from", dest="since", required=True, type=parse_moment, help="début, ex. 2026-12-01")
    parser.add_argument("--to", dest="until", required=True, type=lambda text: parse_moment(text, end=True),
                        help="fin, ex. \"2026-12-23 23:59\" (une date seule va jusqu’à 23:59:59)")
    parser.add_argument("--posted-from", type=parse_moment,
                        help="ne garder que les posts publiés à partir de cette date (ex. 2026-12-01)")
    parser.add_argument("--posted-to", type=lambda text: parse_moment(text, end=True),
                        help="ne garder que les posts publiés jusqu’à cette date (ex. 2026-12-30)")
    parser.add_argument("--platforms", nargs="+", choices=PLATFORMS, default=list(PLATFORMS))
    parser.add_argument("--no-collect", action="store_true",
                        help="ne pas ouvrir Chrome : utiliser les dernières lectures Instagram / TikTok enregistrées")
    parser.add_argument("--chrome-profile", help="dossier du profil Chrome (par défaut : celui connecté au compte)")
    parser.add_argument("--wait", type=float, default=5,
                        help="minutes laissées pour se connecter ou résoudre un puzzle dans Chrome (5 par défaut)")


def comments_for(args, report=print):
    """The range's comments from the parsed options: Instagram / TikTok read now unless --no-collect, then all
    platforms gathered and written to exports/comments/. Returns (comments, sources, path)."""
    if args.until < args.since:
        raise ValueError("la fin de la période est avant son début")
    browser = [platform for platform in args.platforms if platform != "youtube"]
    if browser and not args.no_collect:
        report("Lecture dans Chrome : " + ", ".join(browser))
        try:
            read = collect_in_chrome(browser, args.wait, args.chrome_profile, report)
        except ValueError as error:
            report(f"  {error}")
            read = []
        if len(read) < len(browser):
            report("  Pour une plateforme non lue, la dernière lecture enregistrée est utilisée s’il y en a une.")
    if args.posted_from and args.posted_to and args.posted_to < args.posted_from:
        raise ValueError("--posted-to est avant --posted-from")
    comments, sources = gather(args.since, args.until, args.platforms, report, args.posted_from, args.posted_to)
    path = write(comments, sources, args.since, args.until, args.posted_from, args.posted_to)
    report(f"\nCommentaires du {args.since:%d/%m/%Y %H:%M} au {args.until:%d/%m/%Y %H:%M}")
    if args.posted_from or args.posted_to:
        start = f"{args.posted_from:%d/%m/%Y %H:%M}" if args.posted_from else "…"
        end = f"{args.posted_to:%d/%m/%Y %H:%M}" if args.posted_to else "…"
        report(f"sous les posts publiés du {start} au {end}")
    for platform in PLATFORMS:
        if platform in sources:
            own = [c for c in comments if c["platform"] == platform]
            others = [c for c in own if not c["owner"]]
            people = {c["author_id"] or c["author_handle"] for c in others}
            report(f"  {platform:<10} {len(others):>4} commentaires · {len(people):>3} personnes "
                   f"(+{len(own) - len(others)} de toi) · {sources[platform]}")
    report(f"→ {path}")
    return comments, sources, path


def main():
    parser = argparse.ArgumentParser(description="Commentaires de @mbablyat_cs sur une période, toutes plateformes.")
    add_range_options(parser)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        comments_for(args)
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
