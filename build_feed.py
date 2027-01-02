#!/usr/bin/env python3
"""Generate feed.xml (RSS 2.0 + iTunes), index.html and subscribe.html from episodes.json.

Usage: python3 build_feed.py
"""
import datetime as dt
import html
import json
import os
import re
from email.utils import format_datetime
from urllib.parse import quote
from xml.sax.saxutils import escape, quoteattr

import chapters as chapterlib

ROOT = os.path.dirname(os.path.abspath(__file__))
BASE_URL = "https://motoso.github.io/x-digest-podcast/"
FEED_URL = BASE_URL + "feed.xml"
COVER_URL = BASE_URL + "cover.png"
# 再生数を数える OP3 の接頭辞（https://op3.dev/setup）。RSS の音声のURLにだけ付ける。空にすると元に戻る。
OP3_PREFIX = "https://op3.dev/e/"
JST = dt.timezone(dt.timedelta(hours=9))

SHOW = {
    "title": "もとそのTL読んどいた（10分でわかる今日のAIニュース）",
    "description": "もとそ（@motoso）のXのタイムラインとブックマークから、AI・テクノロジー・数学の大事な話題を選び、一次情報で裏を取って、毎朝10分前後で届けます。台本と音声はAIで作っています。",
    "author": "motoso",
    "language": "ja",
    # Spotify が確認コードを送る宛先。RSS に載って誰でも読める。None の間は出さない。
    "owner_email": "motosonomoto+podcast@gmail.com",
    # Spotify の番組ページ（https://open.spotify.com/show/…）。None の間は subscribe.html に出さない。
    "spotify_url": None,
}

# AI で作っている事は、音声では言わず、番組と各回の説明に書く。
AI_NOTE = "この回の台本と音声はAIで作っています。"

STYLE = """  :root { --bg:#0a0d1a; --card:#121729; --line:#232b45; --text:#e8ecf7; --muted:#9aa6c4; --accent:#5aaaff; }
  * { box-sizing:border-box; }
  body { margin:0; min-height:100vh; background:radial-gradient(1200px 600px at 10% -10%, #1a2450 0%, transparent 60%), radial-gradient(900px 500px at 110% 20%, #2a1640 0%, transparent 60%), var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Hiragino Sans","Noto Sans JP","Segoe UI",sans-serif; line-height:1.7; }
  main { max-width:860px; margin:0 auto; padding:40px 20px 80px; }
  header { display:flex; gap:24px; align-items:center; flex-wrap:wrap; margin-bottom:28px; }
  header img { width:160px; height:160px; border-radius:24px; box-shadow:0 10px 40px rgba(0,0,0,.5); }
  h1 { font-size:1.7rem; margin:0 0 6px; }
  .sub { color:var(--muted); margin:0; }
  section, article { background:rgba(18,23,41,.85); border:1px solid var(--line); border-radius:18px; padding:22px 24px; margin-bottom:20px; }
  h2 { font-size:1.3rem; margin:4px 0 12px; }
  .notes h3 { font-size:1.15rem; line-height:1.5; margin:32px 0 8px; }
  .notes h4 { font-size:.95rem; color:var(--muted); margin:16px 0 4px; }
  .notes ul { margin:0; padding-left:1.3em; }
  .notes .seek { display:inline-block; padding:4px 0; }
  .feedrow { display:flex; gap:10px; flex-wrap:wrap; align-items:center; }
  code.feed { flex:1 1 320px; background:#0b0f1e; border:1px solid var(--line); border-radius:10px; padding:10px 14px; font-size:.95rem; word-break:break-all; color:#bfe0ff; }
  button, .btn { background:#e6e6e6; color:#141414; border:0; border-radius:10px; padding:10px 16px; font-weight:700; cursor:pointer; font-size:.95rem; text-decoration:none; }
  button:active { transform:translateY(1px); }
  .actions { margin:16px 0 0; }
  .actions .btn { display:inline-block; }
  .apps { display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:12px; margin-bottom:20px; }
  .apps .btn:first-child:nth-last-child(odd) { grid-column:1 / -1; }
  .apps .btn { padding:16px; text-align:center; font-size:1.05rem; }
  .hint { color:var(--muted); font-size:.9rem; margin:14px 0 0; }
  .meta { color:var(--muted); font-size:.9rem; }
  audio { width:100%; margin:6px 0 12px; }
  details summary { cursor:pointer; color:var(--accent); }
  .notes a { color:var(--accent); word-break:break-all; }
  .dl { display:inline-block; margin-top:10px; color:var(--muted); font-size:.9rem; }
  footer { color:var(--muted); font-size:.85rem; text-align:center; margin-top:30px; }
  footer a { color:var(--muted); }
"""

COPY_SCRIPT = """<script>
document.getElementById('copybtn').addEventListener('click', async function () {
  var url = document.getElementById('feedurl').textContent.trim();
  try { await navigator.clipboard.writeText(url); }
  catch (e) {
    var t = document.createElement('textarea'); t.value = url; document.body.appendChild(t);
    t.select(); document.execCommand('copy'); document.body.removeChild(t);
  }
  var b = this, old = b.textContent; b.textContent = 'コピーしました ✓';
  setTimeout(function () { b.textContent = old; }, 1800);
});
</script>
"""

TITLE_RE = re.compile(r"^(\d{4})[/年](\d{1,2})[/月](\d{1,2})日?\s*(?:Xダイジェスト|もとそのTL読んどいた)\s*[：:]\s*")


def episode_title(ep):
    return TITLE_RE.sub(lambda m: f"{m[1]}/{int(m[2]):02}/{int(m[3]):02}：", ep["title"])


URL_RE = re.compile(r"https?://[^\s<>\"'）)]+")


def load_episodes():
    path = os.path.join(ROOT, "episodes.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        eps = json.load(f)
    eps.sort(key=lambda e: e["date"], reverse=True)
    return eps


def save_episodes(eps):
    eps.sort(key=lambda e: e["date"], reverse=True)
    with open(os.path.join(ROOT, "episodes.json"), "w", encoding="utf-8") as f:
        json.dump(eps, f, ensure_ascii=False, indent=2)
        f.write("\n")


def hms(seconds):
    s = int(round(float(seconds)))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def pub_datetime(ep):
    if ep.get("pub_datetime"):
        d = dt.datetime.fromisoformat(ep["pub_datetime"])
        return d if d.tzinfo else d.replace(tzinfo=JST)
    d = dt.date.fromisoformat(ep["date"])
    return dt.datetime(d.year, d.month, d.day, 7, 0, 0, tzinfo=JST)


def rfc2822_jst(d):
    return format_datetime(d.astimezone(JST))


def notes_to_html(text):
    """Plain-text show notes -> HTML (blank line = paragraph, URLs become links)."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    out = []
    for b in blocks:
        esc = html.escape(b, quote=False)
        esc = URL_RE.sub(lambda m: f'<a href="{m.group(0)}">{m.group(0)}</a>', esc)
        esc = esc.replace("\n", "<br/>")
        out.append(f"<p>{esc}</p>")
    return "\n".join(out)


def cdata(s):
    return "<![CDATA[" + s.replace("]]>", "]]]]><![CDATA[>") + "]]>"


def episode_url(ep):
    return f"{BASE_URL}episodes/{ep['date']}.mp3"


def feed_audio_url(ep):
    url = episode_url(ep)
    return OP3_PREFIX + url.removeprefix("https://") if OP3_PREFIX else url


def chapters_url(ep):
    return f"{BASE_URL}chapters/{ep['date']}.json"


def episode_chapters(ep):
    return chapterlib.parse_chapters(ep.get('description', ''))


def psc_start(seconds):
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def chapter_tags(ep):
    ch = episode_chapters(ep)
    if not ch:
        return ""
    lines = [
        f'      <podcast:chapters url="{escape(chapters_url(ep))}" type="application/json+chapters"/>',
        '      <psc:chapters version="1.2">',
    ]
    for start, title in ch:
        lines.append(
            f'        <psc:chapter start="{psc_start(start)}" title={quoteattr(title)}/>'
        )
    lines.append('      </psc:chapters>')
    return "\n" + "\n".join(lines)


def apply_chapters(eps):
    """Write chapter JSON and embed ID3 chapters for episodes that have a timestamp TOC.

    Updates ep['bytes'] when the MP3 grows. Safe to call repeatedly.
    """
    changed_bytes = False
    chapters_dir = os.path.join(ROOT, 'chapters')
    for ep in eps:
        ch = episode_chapters(ep)
        if not ch:
            continue
        chapterlib.write_chapters_json(os.path.join(chapters_dir, f"{ep['date']}.json"), ch)
        mp3 = os.path.join(ROOT, 'episodes', f"{ep['date']}.mp3")
        if not os.path.isfile(mp3):
            continue
        if not chapterlib.chapters_match(mp3, ch):
            chapterlib.embed_chapters(mp3, ch, ep['duration'])
        size = os.path.getsize(mp3)
        if int(ep.get('bytes') or 0) != size:
            ep['bytes'] = size
            changed_bytes = True
        if not chapterlib.chapters_match(mp3, ch):
            raise RuntimeError(f"ID3 chapters missing after embed: {mp3}")
    return changed_bytes


def owner_tag():
    if not SHOW["owner_email"]:
        return ""
    return f"""
    <itunes:owner>
      <itunes:name>{escape(SHOW['author'])}</itunes:name>
      <itunes:email>{escape(SHOW['owner_email'])}</itunes:email>
    </itunes:owner>"""


def episode_html(ep):
    body = ep.get("description_html") or notes_to_html(ep.get("description", ""))
    return f"{body}\n<p>{AI_NOTE}</p>"


def build_feed(eps):
    items = []
    for ep in eps:
        desc_html = episode_html(ep)
        items.append(f"""    <item>
      <title>{escape(episode_title(ep))}</title>
      <link>{BASE_URL}#{escape(ep['date'])}</link>
      <guid isPermaLink="false">{escape(ep.get('guid') or 'x-digest-podcast-' + ep['date'])}</guid>
      <pubDate>{rfc2822_jst(pub_datetime(ep))}</pubDate>
      <description>{cdata(desc_html)}</description>
      <content:encoded>{cdata(desc_html)}</content:encoded>
      <enclosure url="{escape(feed_audio_url(ep))}" length="{int(ep['bytes'])}" type="audio/mpeg"/>
      <itunes:title>{escape(episode_title(ep))}</itunes:title>
      <itunes:duration>{hms(ep['duration'])}</itunes:duration>
      <itunes:episodeType>full</itunes:episodeType>
      <itunes:explicit>false</itunes:explicit>
      <itunes:image href="{COVER_URL}"/>{chapter_tags(ep)}
    </item>""")
    last_build = rfc2822_jst(pub_datetime(eps[0])) if eps else rfc2822_jst(dt.datetime.now(JST))
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
     xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
     xmlns:atom="http://www.w3.org/2005/Atom"
     xmlns:content="http://purl.org/rss/1.0/modules/content/"
     xmlns:podcast="https://podcastindex.org/namespace/1.0"
     xmlns:psc="http://podlove.org/simple-chapters">
  <channel>
    <title>{escape(SHOW['title'])}</title>
    <link>{BASE_URL}</link>
    <atom:link href="{FEED_URL}" rel="self" type="application/rss+xml"/>
    <description>{escape(SHOW['description'])}</description>
    <language>{SHOW['language']}</language>
    <lastBuildDate>{last_build}</lastBuildDate>
    <generator>build_feed.py</generator>
    <itunes:author>{escape(SHOW['author'])}</itunes:author>
    <itunes:summary>{escape(SHOW['description'])}</itunes:summary>{owner_tag()}
    <itunes:type>episodic</itunes:type>
    <itunes:explicit>false</itunes:explicit>
    <itunes:image href="{COVER_URL}"/>
    <itunes:category text="Technology"/>
    <image>
      <url>{COVER_URL}</url>
      <title>{escape(SHOW['title'])}</title>
      <link>{BASE_URL}</link>
    </image>
{chr(10).join(items)}
  </channel>
</rss>
"""
    with open(os.path.join(ROOT, "feed.xml"), "w", encoding="utf-8") as f:
        f.write(xml)


# 番組ページだけの見せ方。RSS は文字のまま。
TOC_RE = re.compile(r"(?<=>)((?:\d+:)?\d+:\d\d) [^<]+")
TOPIC_RE = re.compile(r"<p>(?:■ *)?(?:【(\d+)】|(\d+)\. )([^<]+)(</p>|<br/>)")
SEEK_SCRIPT = """<script>
document.addEventListener('click', function (e) {
  var a = e.target.closest('a.seek');
  if (!a || e.metaKey || e.ctrlKey || e.shiftKey) return;
  e.preventDefault();
  var p = a.closest('article').querySelector('audio');
  function go() { p.currentTime = a.hash.slice(3); }
  document.querySelectorAll('audio').forEach(function (o) { if (o !== p) o.pause(); });
  if (p.readyState) go(); else p.addEventListener('loadedmetadata', go, { once: true });
  p.play();
});
</script>
"""


def group_sources(text):
    """話題ごとに出典の行を集め、小見出しとリンクの一覧にする。形が合わない話題はそのまま。"""
    lists = []

    def pack(sec):
        if not re.search(r"(?m)^(出典X|一次ソース)", sec):
            return sec
        groups = {"出典X": [], "一次ソース": [], "一次ソース・報道": [], "参考": []}
        keep, label = [], ""
        for line in map(str.strip, sec.split("\n")):
            head, http, tail = line.partition("http")
            tail = http + tail
            only = http and not re.sub(URL_RE.pattern + r"|（[^）]*）|[\s／/、]", "", tail)
            if re.fullmatch("(出典X|一次ソース)[:：]", line):
                label = line[:-1]
            elif only and (re.search("[:：] *$", head) or label and not head):
                label = head.rstrip(" :：") or label
                kind, note = re.match("(出典X|一次ソース(?:・報道)?|参考|)(?:投稿)?(.*)", label).groups()
                note = f"（{note}）" if note and note[0] != "（" else note
                for url, own in re.findall(rf"({URL_RE.pattern})\s*(（[^）]*）)?", tail):
                    u, n = html.escape(url), html.escape(own or note)
                    groups[kind or "参考"].append(f'<li><a href="{u}">{u}</a>{n}</li>')
                if "\0" not in keep:
                    keep += ["", "\0", ""]
            else:
                keep.append(line)
                label = "" if line else label
        lists.append("\n".join(f"<h4>{k}</h4>\n<ul>{''.join(v)}</ul>" for k, v in groups.items() if v))
        return "\n".join(keep)
    text = "".join(map(pack, re.split(r"(?m)^(?=(?:■ *)?(?:【\d+】|\d+\. ))", text)))
    return re.sub("<p>\0</p>", lambda m: lists.pop(0), notes_to_html(text))


def page_notes(ep):
    def toc(m):
        t = sum(int(n) * 60 ** i for i, n in enumerate(reversed(m[1].split(":"))))
        return f'<a class="seek" href="episodes/{ep["date"]}.mp3#t={t}">{m[1]}</a>{m[0][len(m[1]):]}'
    body = group_sources(ep["description"]) + f"\n<p>{AI_NOTE}</p>"
    if episode_chapters(ep):
        body = TOC_RE.sub(toc, body)
    return TOPIC_RE.sub(lambda m: f"<h3>{m[1] or m[2]}. {m[3]}</h3>" + ("<p>" if m[4] == "<br/>" else ""), body)


def build_index(eps):
    cards = []
    for i, ep in enumerate(eps):
        desc_html = page_notes(ep)
        d = pub_datetime(ep).astimezone(JST)
        cards.append(f"""    <article class="episode" id="{html.escape(ep['date'])}">
      <div class="meta">{d:%Y/%m/%d} ・ {hms(ep['duration'])} ・ {int(ep['bytes']) / 1048576:.1f} MB</div>
      <h2>{html.escape(episode_title(ep))}</h2>
      <audio controls preload="{'metadata' if i == 0 else 'none'}" src="episodes/{html.escape(ep['date'])}.mp3"></audio>
      <details {'open' if i == 0 else ''}>
        <summary>ショーノート</summary>
        <div class="notes">{desc_html}</div>
      </details>
      <a class="dl" href="episodes/{html.escape(ep['date'])}.mp3" download>MP3をダウンロード</a>
    </article>""")
    if not cards:
        cards.append('    <p class="empty">エピソードはまだありません。</p>')
    page = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(SHOW['title'])}</title>
<meta name="description" content="{html.escape(SHOW['description'], quote=True)}">
<link rel="alternate" type="application/rss+xml" title="{html.escape(SHOW['title'], quote=True)}" href="feed.xml">
<link rel="icon" href="cover.png">
<style>
{STYLE}</style>
</head>
<body>
<main>
  <header>
    <img src="cover.png" alt="もとそのTL読んどいた" width="160" height="160">
    <div>
      <h1>{html.escape(SHOW['title'])}</h1>
      <p class="sub">{html.escape(SHOW['description'])}</p>
      <p class="actions"><a class="btn" href="subscribe.html">サブスクする</a></p>
    </div>
  </header>

  <h2 style="margin:0 4px 14px">エピソード一覧（{len(eps)}件）</h2>
{chr(10).join(cards)}

  <footer>RSS: <a href="feed.xml">{FEED_URL}</a><br>カバーの絵のもと：アバター「imiut」（YOYOGI MORI）</footer>
</main>
{SEEK_SCRIPT}</body>
</html>
"""
    with open(os.path.join(ROOT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


def subscribe_links():
    """(名前, RSS をそのアプリで開くURL)。形の出典は各サービスの案内。"""
    bare = FEED_URL.removeprefix("https://")
    encoded = quote(FEED_URL, safe="")
    links = [
        # Apple の公式の案内には無い形。開かない時は RSS のURLを貼ってもらう。
        ("Apple Podcasts", f"podcast://{bare}"),
        # https://overcast.fm/podcasterinfo
        ("Overcast", f"overcast://x-callback-url/add?url={encoded}"),
        # https://support.pocketcasts.com/knowledge-base/linking-to-my-show/
        ("Pocket Casts", f"https://pocketcasts.com/follow/{encoded}"),
        # https://www.subscribeonandroid.com/developers/
        ("Android", f"https://subscribeonandroid.com/{bare}"),
    ]
    if SHOW["spotify_url"]:
        links.insert(0, ("Spotify", SHOW["spotify_url"]))
    return links


def build_subscribe():
    title = html.escape(SHOW["title"])
    buttons = "\n".join(
        f'    <a class="btn" href="{html.escape(url)}">{html.escape(name)}</a>'
        for name, url in subscribe_links())
    page = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>サブスクする | {title}</title>
<link rel="alternate" type="application/rss+xml" title="{title}" href="feed.xml">
<link rel="icon" href="cover.png">
<style>
{STYLE}</style>
</head>
<body>
<main>
  <header>
    <a href="./"><img src="cover.png" alt="{title}" width="160" height="160"></a>
    <h1>サブスクする</h1>
  </header>

  <div class="apps">
{buttons}
  </div>

  <section>
    <div class="feedrow">
      <code class="feed" id="feedurl">{FEED_URL}</code>
      <button id="copybtn" type="button">RSS URLをコピー</button>
    </div>
    <p class="hint">アプリが開かない時は、このURLをアプリの「URLで番組を追加」に貼り付けます。</p>
  </section>
</main>
{COPY_SCRIPT}</body>
</html>
"""
    with open(os.path.join(ROOT, "subscribe.html"), "w", encoding="utf-8") as f:
        f.write(page)


def build_all():
    eps = load_episodes()
    if apply_chapters(eps):
        save_episodes(eps)
    build_feed(eps)
    build_index(eps)
    build_subscribe()
    return eps


if __name__ == "__main__":
    eps = build_all()
    print(f"built feed.xml, index.html and subscribe.html ({len(eps)} episodes)")
