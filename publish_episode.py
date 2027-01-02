#!/usr/bin/env python3
"""Publish (or update) one episode of the X Digest Podcast.

Example (daily 7 AM routine):
  python3 /workspace/x-digest-podcast/publish_episode.py \
      --date 2026-12-14 \
      --mp3 /workspace/x-digest-podcast-2026-12-14.mp3 \
      --title "2026/12/14 Xダイジェスト：..." \
      --description-file /workspace/x-digest-notes-2026-12-14.txt

Options:
  --date YYYY-MM-DD        episode date (also the MP3 file name)
  --mp3 PATH               source MP3
  --title TEXT             episode title
  --description-file PATH  plain-text show notes (blank line = new paragraph; URLs become links)
  --pub-time HH:MM         publication time in JST (default 07:00)
  --no-push                commit locally but do not push
  --no-commit              only update files, no git commit
"""
import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import build_feed  # noqa: E402

JST = dt.timezone(dt.timedelta(hours=9))


def run(cmd):
    print("$", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
        check=True, text=True, capture_output=True).stdout
    duration = float(json.loads(out)["format"]["duration"])
    return os.path.getsize(path), duration


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True)
    ap.add_argument("--mp3", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--description-file", required=True)
    ap.add_argument("--pub-time", default="07:00")
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--no-commit", action="store_true")
    a = ap.parse_args()

    date = dt.date.fromisoformat(a.date).isoformat()
    hh, mm = (int(x) for x in a.pub_time.split(":"))
    if not os.path.isfile(a.mp3):
        sys.exit(f"MP3 not found: {a.mp3}")
    with open(a.description_file, encoding="utf-8") as f:
        description = f.read().strip()

    if not a.no_commit and not os.environ.get("X_DIGEST_SYNCED"):
        # sync with remote first (ignore failure if there is no upstream yet)
        subprocess.run(["git", "pull", "--rebase", "--autostash", "origin", "main"], cwd=ROOT)
        # build_feed はもう読み込んであるので、取り込んだ版で作るために起動し直す
        sys.stdout.flush()
        os.execve(sys.executable, [sys.executable, os.path.abspath(__file__), *sys.argv[1:]],
                  {**os.environ, "X_DIGEST_SYNCED": "1"})

    os.makedirs(os.path.join(ROOT, "episodes"), exist_ok=True)
    dest = os.path.join(ROOT, "episodes", f"{date}.mp3")
    if os.path.abspath(a.mp3) != os.path.abspath(dest):
        shutil.copyfile(a.mp3, dest)
    size, duration = probe(dest)

    d = dt.date.fromisoformat(date)
    ep = {
        "date": date,
        "title": a.title,
        "description": description,
        "bytes": size,
        "duration": round(duration, 3),
        "pub_datetime": dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=JST).isoformat(),
        "guid": f"x-digest-podcast-{date}",
    }
    eps = [e for e in build_feed.load_episodes() if e["date"] != date]
    eps.append(ep)
    build_feed.save_episodes(eps)
    build_feed.build_all()
    # build_all embeds ID3 chapters when the show notes contain a timestamp TOC,
    # which changes the MP3 byte length. Re-read the published size.
    size = os.path.getsize(dest)
    print(f"episode {date}: {size} bytes, {duration:.3f} s ({build_feed.hms(duration)}); total {len(eps)} episodes")

    ET.parse(os.path.join(ROOT, "feed.xml"))  # validate

    if a.no_commit:
        return
    run(["git", "add", "-A"])
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode != 0:
        run(["git", "-c", "user.name=motoso", "-c", "user.email=motoso@users.noreply.github.com",
             "commit", "-m", f"Publish episode {date}"])
    else:
        print("nothing to commit")
    if not a.no_push:
        run(["git", "push", "origin", "main"])
        print("pushed to origin main")


if __name__ == "__main__":
    main()
