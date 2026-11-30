"""Giveaway draw among the people who commented on @mbablyat_cs during a date-time range, on every platform.

Each account that commented in the range is one participant, once, whatever its number of comments: one chance per
account and per platform (the same person on two platforms is two accounts). The account's own comments, and the
accounts given to --exclude, are left out.

The draw is made to be filmed: a page opens in the browser with every participant, and the click on "Lancer le
tirage" draws. The draw is checkable by anyone: the participant list is fixed first (its SHA-256 is shown), the
click makes a random seed, and each participant's score is SHA-256("<seed>:<participant>"); the lowest score wins,
the next ones are the reserves, in order. The whole draw is saved in exports/giveaways/, and

    python giveaway_draw.py --verify "exports/giveaways/<draw>.json"

computes it again from the saved list and seed.

    python giveaway_draw.py --from 2026-11-30 --to 2026-12-30 --posted-from 2026-11-30 --posted-to 2026-12-30 \
        --prize "Desert Eagle | Starcade"
"""
import argparse
import hashlib
import json
import mimetypes
import secrets
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import social_comments
from utility_video import ROOT

OUTPUT = ROOT / "exports" / "giveaways"
PAGE = ROOT / "giveaway_page"
FONTS = ROOT / "fonts"


def participant_key(comment):
    return f"{comment['platform']}:{comment['author_id'] or comment['author_handle'].lower()}"


def participants_of(comments, excluded):
    """One entry per account that commented, oldest first comment first; the account's own and excluded left out."""
    excluded = {name.lower().lstrip("@") for name in excluded}
    people = {}
    for comment in sorted(comments, key=lambda c: c["created_at"]):
        if comment["owner"] or comment["author_handle"].lower().lstrip("@") in excluded:
            continue
        key = participant_key(comment)
        person = people.setdefault(key, {
            "key": key, "platform": comment["platform"], "handle": comment["author_handle"].lstrip("@"),
            "name": comment["author_name"], "comments": 0, "first_comment": comment["text"],
            "first_comment_at": comment["created_at"], "post_url": comment["post_url"]})
        person["comments"] += 1
    return sorted(people.values(), key=lambda person: person["key"])


def list_hash(participants):
    return hashlib.sha256("\n".join(person["key"] for person in participants).encode("utf-8")).hexdigest()


def ranking(participants, seed):
    """Participants from winner to last: by SHA-256 of "<seed>:<key>", lowest first."""
    scored = [(hashlib.sha256(f"{seed}:{person['key']}".encode("utf-8")).hexdigest(), person)
              for person in participants]
    return [dict(person, score=score) for score, person in sorted(scored, key=lambda pair: pair[0])]


def draw(participants, reserves, seed=None):
    seed = seed or secrets.token_hex(16)
    ranked = ranking(participants, seed)
    return {"seed": seed, "drawn_at": social_comments.iso(datetime.now()), "winner": ranked[0],
            "reserves": ranked[1:1 + reserves], "ranking": [person["key"] for person in ranked]}


def save(record):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
    path = OUTPUT / f"draw {stamp}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def verify(path):
    record = json.loads(path.read_text(encoding="utf-8"))
    participants = record["participants"]
    problems = []
    if list_hash(participants) != record["list_hash"]:
        problems.append("l’empreinte de la liste ne correspond pas à la liste enregistrée")
    if not record.get("draw"):
        problems.append("aucun tirage dans ce fichier")
    else:
        again = [person["key"] for person in ranking(participants, record["draw"]["seed"])]
        if again != record["draw"]["ranking"]:
            problems.append("le classement recalculé à partir de la graine est différent")
        if again[0] != record["draw"]["winner"]["key"]:
            problems.append("le gagnant recalculé est différent")
    if problems:
        print("✗ Tirage NON vérifié : " + " ; ".join(problems))
        return False
    winner = record["draw"]["winner"]
    print(f"✓ Tirage vérifié · {len(participants)} participants · liste sha256 {record['list_hash'][:16]}… · "
          f"graine {record['draw']['seed']}")
    print(f"  Gagnant : @{winner['handle']} ({winner['platform']})")
    for place, person in enumerate(record["draw"]["reserves"], 1):
        print(f"  Suppléant {place} : @{person['handle']} ({person['platform']})")
    return True


def serve(record, open_page=True, report=print):
    """The draw page on a local port; the first click draws, saves and answers the result; later clicks get it again."""
    lock, done = threading.Lock(), threading.Event()
    state = {"path": None}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body, kind):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/":
                return self.reply(200, (PAGE / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/data.json":
                public = {key: value for key, value in record.items() if key != "token"}
                return self.reply(200, json.dumps(public, ensure_ascii=False).encode("utf-8"), "application/json")
            for prefix, folder in (("/page/", PAGE), ("/fonts/", FONTS)):
                name = path[len(prefix):]
                if path.startswith(prefix) and "/" not in name and "\\" not in name and (folder / name).is_file():
                    kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
                    return self.reply(200, (folder / name).read_bytes(), kind)
            self.reply(404, b"", "text/plain")

        def do_POST(self):
            if self.path != "/draw" or self.headers.get("X-Draw-Token") != record["token"]:
                return self.reply(403, b"", "text/plain")
            with lock:
                if not record.get("draw"):
                    record["draw"] = draw(record["participants"], record["reserves_count"])
                    state["path"] = save({key: value for key, value in record.items() if key != "token"})
                    report_draw(record, state["path"], report)
                    done.set()
            self.reply(200, json.dumps(record["draw"], ensure_ascii=False).encode("utf-8"), "application/json")

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/#{record['token']}"
    report(f"\nPage du tirage : {url}\n(Ctrl+C pour arrêter sans tirer)")
    if open_page:
        webbrowser.open(url)
    try:
        while not done.is_set():
            time.sleep(0.3)
        # Leave the page time to fetch what it still needs (fonts) before the server goes.
        time.sleep(5)
    except KeyboardInterrupt:
        report("Arrêté sans tirage.")
    server.shutdown()
    return state["path"]


def report_draw(record, path, report=print):
    result = record["draw"]
    report(f"\nTirage · graine {result['seed']} · liste sha256 {record['list_hash'][:16]}…")
    report(f"  Gagnant : @{result['winner']['handle']} ({result['winner']['platform']})")
    for place, person in enumerate(result["reserves"], 1):
        report(f"  Suppléant {place} : @{person['handle']} ({person['platform']})")
    report(f"→ {path}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if "--verify" in sys.argv:
        parser = argparse.ArgumentParser(description="Vérifie un tirage enregistré.")
        parser.add_argument("--verify", required=True, type=lambda text: __import__("pathlib").Path(text))
        sys.exit(0 if verify(parser.parse_args().verify) else 1)
    parser = argparse.ArgumentParser(description="Tirage au sort parmi les commentaires de @mbablyat_cs.")
    social_comments.add_range_options(parser)
    parser.add_argument("--prize", default="", help="lot affiché sur la page, ex. \"AK-47 | Redline\"")
    parser.add_argument("--exclude", nargs="+", default=[], metavar="PSEUDO",
                        help="comptes à écarter (tes autres comptes, proches…)")
    parser.add_argument("--reserves", type=int, default=3, help="nombre de suppléants (3 par défaut)")
    parser.add_argument("--no-page", action="store_true", help="tirer tout de suite dans le terminal, sans page")
    parser.add_argument("--no-open", action="store_true",
                        help="ne pas ouvrir la page : seulement afficher son adresse (pour l’ouvrir où tu filmes)")
    args = parser.parse_args()
    try:
        comments, sources, comments_path = social_comments.comments_for(args)
    except ValueError as error:
        parser.error(str(error))
    participants = participants_of(comments, args.exclude)
    if not participants:
        sys.exit("\nAucun participant sur cette période : pas de tirage.")
    record = {
        "account": social_comments.ACCOUNT, "prize": args.prize, "from": social_comments.iso(args.since),
        "to": social_comments.iso(args.until),
        "posted_from": social_comments.iso(args.posted_from) if args.posted_from else None,
        "posted_to": social_comments.iso(args.posted_to) if args.posted_to else None, "sources": sources, "comments_file": comments_path.name,
        "excluded": args.exclude, "reserves_count": args.reserves, "participants": participants,
        "list_hash": list_hash(participants), "draw": None, "token": secrets.token_hex(16),
    }
    by_platform = {}
    for person in participants:
        by_platform[person["platform"]] = by_platform.get(person["platform"], 0) + 1
    print(f"\n{len(participants)} participants (" + ", ".join(f"{n} {p}" for p, n in by_platform.items()) +
          f") · liste sha256 {record['list_hash'][:16]}…")
    if args.no_page:
        record["draw"] = draw(participants, args.reserves)
        report_draw(record, save({k: v for k, v in record.items() if k != "token"}))
    else:
        serve(record, open_page=not args.no_open)


if __name__ == "__main__":
    main()
