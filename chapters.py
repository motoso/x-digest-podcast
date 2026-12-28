#!/usr/bin/env python3
"""Chapter helpers for the X Digest Podcast.

Reads timestamp lines from show notes, writes Podcasting 2.0 chapter JSON,
and embeds ID3v2.3 CHAP/CTOC frames into MP3 files without re-encoding audio.
"""
import json
import os
import re
import struct

CHAPTER_LINE_RE = re.compile(
    r"^\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\s+(\S.*?)\s*$"
)


def parse_timestamp(h, m, s):
    h = int(h or 0)
    m = int(m)
    s = int(s)
    if m >= 60 and h == 0:
        # MM:SS may exceed 59 minutes; allow it.
        pass
    if s >= 60:
        return None
    return h * 3600 + m * 60 + s


def parse_chapters(description):
    """Return [(start_seconds, title), ...] from leading timestamp lines.

    Only lines that start with MM:SS or H:MM:SS are treated as chapters.
    """
    if not description:
        return []
    found = []
    for line in description.splitlines():
        m = CHAPTER_LINE_RE.match(line)
        if not m:
            continue
        start = parse_timestamp(m.group(1), m.group(2), m.group(3))
        title = m.group(4).strip()
        if start is None or not title:
            continue
        found.append((start, title))
    # Need at least two marks, and the first should be at the start.
    if len(found) < 2:
        return []
    found.sort(key=lambda x: x[0])
    # drop duplicate starts
    dedup = []
    for start, title in found:
        if dedup and dedup[-1][0] == start:
            continue
        dedup.append((start, title))
    if len(dedup) < 2 or dedup[0][0] != 0:
        return []
    return dedup


def chapters_json_obj(chapters):
    return {
        "version": "1.2.0",
        "chapters": [
            {"startTime": int(start), "title": title}
            for start, title in chapters
        ],
    }


def write_chapters_json(path, chapters):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = json.dumps(chapters_json_obj(chapters), ensure_ascii=False, indent=2) + "\n"
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def _synchsafe_decode(b):
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def _synchsafe_encode(n):
    if n < 0 or n >= (1 << 28):
        raise ValueError(f"ID3 tag too large: {n}")
    return bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F])


def _tit2_utf16(title):
    payload = b"\x01\xff\xfe" + title.encode("utf-16-le") + b"\x00\x00"
    return b"TIT2" + len(payload).to_bytes(4, "big") + b"\x00\x00" + payload


def _frame(fid, body):
    return fid + len(body).to_bytes(4, "big") + b"\x00\x00" + body


def build_chapter_frames(chapters, duration):
    n = len(chapters)
    if n > 255:
        raise ValueError("too many chapters for one CTOC")
    children = b"".join(f"chp{i:02d}".encode("ascii") + b"\x00" for i in range(n))
    ctoc_body = b"toc\x00" + bytes([0x03, n]) + children
    frames = [_frame(b"CTOC", ctoc_body)]
    duration_ms = int(round(float(duration) * 1000))
    for i, (start, title) in enumerate(chapters):
        start_ms = int(round(start * 1000))
        if i + 1 < n:
            end_ms = int(round(chapters[i + 1][0] * 1000))
        else:
            end_ms = max(duration_ms, start_ms)
        eid = f"chp{i:02d}".encode("ascii") + b"\x00"
        body = (
            eid
            + start_ms.to_bytes(4, "big")
            + end_ms.to_bytes(4, "big")
            + b"\xff" * 8
            + _tit2_utf16(title)
        )
        frames.append(_frame(b"CHAP", body))
    return b"".join(frames)


def _parse_id3(data):
    """Return (version, frames, audio_offset) or (None, [], 0) if no ID3v2."""
    if len(data) < 10 or data[:3] != b"ID3":
        return None, [], 0
    version = data[3]
    flags = data[5]
    if version not in (3, 4):
        raise ValueError(f"unsupported ID3v2.{version}")
    if flags & 0x80:
        raise ValueError("unsynchronised ID3 tags are not supported")
    if flags & 0x40:
        raise ValueError("ID3 extended headers are not supported")
    if version == 4 and (flags & 0x10):
        raise ValueError("ID3v2.4 footer is not supported")
    tag_size = _synchsafe_decode(data[6:10])
    end = 10 + tag_size
    if end > len(data):
        raise ValueError("truncated ID3 tag")
    frames = []
    pos = 10
    while pos + 10 <= end:
        fid = data[pos:pos + 4]
        if fid == b"\x00\x00\x00\x00":
            break
        if not re.fullmatch(rb"[A-Z0-9]{4}", fid):
            break
        raw = data[pos + 4:pos + 8]
        fsize = _synchsafe_decode(raw) if version == 4 else int.from_bytes(raw, "big")
        fflags = data[pos + 8:pos + 10]
        if fflags != b"\x00\x00":
            raise ValueError(f"unsupported frame flags on {fid!r}: {fflags!r}")
        body_start = pos + 10
        body_end = body_start + fsize
        if fsize < 0 or body_end > end:
            raise ValueError("invalid ID3 frame size")
        frames.append((fid, data[body_start:body_end]))
        pos = body_end
    return version, frames, end


def read_embedded_chapters(path):
    data = open(path, "rb").read()
    version, frames, _ = _parse_id3(data)
    out = []
    for fid, body in frames:
        if fid != b"CHAP":
            continue
        nul = body.find(b"\x00")
        if nul < 0 or len(body) < nul + 1 + 16:
            continue
        start_ms = int.from_bytes(body[nul + 1:nul + 5], "big")
        rest = body[nul + 1 + 16:]
        title = ""
        if rest[:4] == b"TIT2" and len(rest) >= 10:
            tsize = int.from_bytes(rest[4:8], "big")
            payload = rest[10:10 + tsize]
            if payload[:1] == b"\x01":
                raw = payload[1:]
                if raw.startswith(b"\xff\xfe"):
                    title = raw[2:].decode("utf-16-le", "replace").rstrip("\x00")
                elif raw.startswith(b"\xfe\xff"):
                    title = raw[2:].decode("utf-16-be", "replace").rstrip("\x00")
                else:
                    title = raw.decode("utf-16", "replace").rstrip("\x00")
            elif payload[:1] == b"\x03":
                title = payload[1:].decode("utf-8", "replace").rstrip("\x00")
            else:
                title = payload[1:].decode("latin1", "replace").rstrip("\x00")
        out.append((start_ms / 1000.0, title))
    return out


def embed_chapters(path, chapters, duration):
    """Embed ID3v2.3 CHAP/CTOC. Returns True if the file changed.

    Audio frames are copied byte-for-byte. Existing non-chapter ID3 frames
    (including C2PA GEOB) are preserved. The tag is written as ID3v2.3,
    matching Rebuild.fm.
    """
    data = open(path, "rb").read()
    version, frames, audio_offset = _parse_id3(data)
    audio = data[audio_offset:]
    kept = [(fid, body) for fid, body in frames if fid not in (b"CHAP", b"CTOC")]
    chapter_blob = build_chapter_frames(chapters, duration)
    body = b"".join(_frame(fid, fbody) for fid, fbody in kept) + chapter_blob
    # small padding so later tag edits have room, matching common ID3 practice
    padding = b"\x00" * 256
    tag = b"ID3\x03\x00\x00" + _synchsafe_encode(len(body) + len(padding)) + body + padding
    new = tag + audio
    if new == data:
        return False
    tmp = path + ".chapters.tmp"
    with open(tmp, "wb") as f:
        f.write(new)
    os.replace(tmp, path)
    # verify audio unchanged
    written = open(path, "rb").read()
    _, _, new_off = _parse_id3(written)
    if written[new_off:] != audio:
        raise RuntimeError(f"audio payload changed while embedding chapters: {path}")
    return True


def chapters_match(path, chapters):
    embedded = read_embedded_chapters(path)
    if len(embedded) != len(chapters):
        return False
    for (es, et), (cs, ct) in zip(embedded, chapters):
        if abs(es - cs) > 0.001 or et != ct:
            return False
    return True
