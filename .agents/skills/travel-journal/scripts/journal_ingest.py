#!/usr/bin/env python3
"""구글맵 타임라인 내보내기 + 사진 폴더 → 여행기 데이터(journal_data.js).

계획서의 "📖 여행기" 탭은 파일을 직접 골라 브라우저에서 파싱할 수도 있다.
이 스크립트는 그 경로가 버거운 경우를 위한 것이다.

  · 사진이 수백 장 (브라우저 localStorage 한도를 넘는다)
  · 썸네일이 아니라 원본 사본을 저장소에 함께 두고 싶다
  · HEIC가 섞여 있다 (pillow-heif가 있으면 처리)
  · 매번 손으로 고르지 않고 반복 실행하고 싶다

네트워크를 쓰지 않는다. 역지오코딩도 하지 않는다 — 장소 이름은 계획서가 가진
좌표와 브라우저에서 반경 매칭해 얻는다. 좌표가 외부로 나가지 않게 하려는 선택이다.

사용법:
  python3 journal_ingest.py --plan ../../../202608_동유럽3국/index.html \\
      --timeline ~/다운로드/Timeline.json --photos ~/사진/동유럽 \\
      --out ../../../202608_동유럽3국/journal_data.js

의존성: 표준 라이브러리만. Pillow가 있으면 썸네일을 만들고, 없으면 원본을 복사한다.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import struct
import sys
from datetime import datetime, timedelta, timezone
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
JPEG_EXT = {".jpg", ".jpeg"}


# ────────────────────────── 계획서에서 날짜 축 읽기 ──────────────────────────
def read_plan_days(plan: Path) -> list[tuple[str, str]]:
    """계획서 HTML의 DAYS에서 (dayId, iso) 쌍을 순서대로 뽑는다."""
    html = plan.read_text(encoding="utf-8")
    pairs = re.findall(r"id:'(d\d+)'\s*,\s*iso:'(\d{4}-\d{2}-\d{2})'", html)
    if not pairs:
        raise SystemExit(f"계획서에서 DAYS를 찾지 못했습니다: {plan}")
    return pairs


# ────────────────────────── 좌표·시각 정규화 ──────────────────────────
_LL = re.compile(r"(-?\d+(?:\.\d+)?)\s*°?\s*,\s*(-?\d+(?:\.\d+)?)")


def latlng(v):
    """4가지 표기를 모두 [lat, lon]으로. 못 읽으면 None."""
    if v is None:
        return None
    if isinstance(v, dict):
        if "latitudeE7" in v:
            return [v["latitudeE7"] / 1e7, v["longitudeE7"] / 1e7]
        if "latE7" in v:
            return [v["latE7"] / 1e7, v["lngE7"] / 1e7]
        if "latitude" in v:
            return [float(v["latitude"]), float(v["longitude"])]
        for k in ("latLng", "point"):
            if k in v:
                return latlng(v[k])
        return None
    m = _LL.search(str(v))
    return [float(m.group(1)), float(m.group(2))] if m else None


def local_dt(s, tz_min: int):
    """타임스탬프를 '여행지 벽시계' naive datetime으로.

    문자열의 오프셋은 절대 시각을 정하는 데만 쓰고 표시 기준으로는 쓰지 않는다.
    귀국 후 휴대폰에서 내보내면 유럽에서 남은 기록에도 내보낸 기기의 오프셋(+09:00)이
    붙어 나오므로, 그 값을 믿으면 여행 전체가 한국 시각으로 찍힌다.
    오프셋이 없는 문자열은 이미 현지 벽시계라는 뜻이므로 그대로 둔다.
    """
    if not s:
        return None
    raw = str(s).strip()
    txt = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(txt)
    except ValueError:
        try:
            dt = datetime.fromisoformat(txt[:19] + txt[-6:])
        except ValueError:
            return None
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone(timedelta(minutes=tz_min))).replace(tzinfo=None)


def km_between(a, b) -> float:
    p = radians
    dlat, dlon = p(b[0] - a[0]), p(b[1] - a[1])
    x = sin(dlat / 2) ** 2 + cos(p(a[0])) * cos(p(b[0])) * sin(dlon / 2) ** 2
    return 2 * 6371 * asin(min(1.0, sqrt(x)))


# ────────────────────────── 타임라인 파싱 ──────────────────────────
def parse_timeline(root, tz_min: int):
    """구글 타임라인 4형식 → [{'kind','t','e',...}] 평면 리스트."""
    if isinstance(root, list):
        segs = root
    else:
        segs = root.get("semanticSegments") or root.get("timelineObjects")
    out = []
    if segs:
        for s in segs:
            if "placeVisit" in s:  # ③ 레거시 Takeout
                pv, d = s["placeVisit"], s["placeVisit"].get("duration", {})
                out.append({"kind": "visit", "t": d.get("startTimestamp"), "e": d.get("endTimestamp"),
                            "c": latlng(pv.get("location")), "name": (pv.get("location") or {}).get("name", ""),
                            "pid": (pv.get("location") or {}).get("placeId", "")})
            elif "activitySegment" in s:
                a = s["activitySegment"]
                d = a.get("duration", {})
                wps = ((a.get("waypointPath") or {}).get("waypoints") or [])
                out.append({"kind": "move", "t": d.get("startTimestamp"), "e": d.get("endTimestamp"),
                            "mode": str(a.get("activityType", "")).lower(), "m": float(a.get("distance") or 0),
                            "path": [c for c in (latlng(w) for w in wps) if c]})
            elif "visit" in s:  # ①② 기기 내보내기 / iOS — 이름 필드가 없다(placeId + 좌표뿐)
                tc = (s["visit"].get("topCandidate") or {})
                out.append({"kind": "visit", "t": s.get("startTime"), "e": s.get("endTime"),
                            "c": latlng(tc.get("placeLocation")), "name": tc.get("name", ""),
                            "pid": str(tc.get("placeId", "")).replace("places/", "")})
            elif "activity" in s:
                a = s["activity"]
                out.append({"kind": "move", "t": s.get("startTime"), "e": s.get("endTime"),
                            "mode": str((a.get("topCandidate") or {}).get("type", "")).lower(),
                            "m": float(a.get("distanceMeters") or 0),
                            "path": [c for c in (latlng(a.get("start")), latlng(a.get("end"))) if c]})
            elif "timelinePath" in s:
                out.append({"kind": "move", "t": s.get("startTime"), "e": s.get("endTime"), "mode": "", "m": 0.0,
                            "path": [c for c in (latlng(p) for p in s["timelinePath"]) if c]})
    elif isinstance(root, dict) and root.get("locations"):  # ④ Records.json
        for p in root["locations"]:
            c = latlng(p)
            t = p.get("timestamp") or (
                datetime.fromtimestamp(int(p["timestampMs"]) / 1000, timezone.utc).isoformat()
                if p.get("timestampMs") else None)
            if c and t:
                out.append({"kind": "pt", "t": t, "c": c})
    return [o for o in out if o.get("t")]


def bucket_by_day(flat, days, tz_min: int):
    """여행 기간 안의 기록만 날짜별로 담는다. 기간 밖은 통째로 버린다."""
    by_iso = {iso: did for did, iso in days}
    out = {did: {"visits": [], "moves": [], "photos": []} for did, _ in days}
    dropped = 0
    for o in flat:
        st = local_dt(o["t"], tz_min)
        if not st:
            continue
        did = by_iso.get(st.date().isoformat())
        if not did:
            dropped += 1
            continue
        en = local_dt(o.get("e"), tz_min)
        minutes = max(0, round((en - st).total_seconds() / 60)) if en else 0
        hhmm = st.strftime("%H:%M")
        if o["kind"] == "visit" and o["c"]:
            out[did]["visits"].append({"t": hhmm, "min": minutes,
                                       "c": [round(o["c"][0], 5), round(o["c"][1], 5)], "name": o.get("name") or "",
                                       "pid": o.get("pid") or ""})
        elif o["kind"] == "move":
            out[did]["moves"].append({"t": hhmm, "min": minutes, "mode": o.get("mode") or "",
                                      "km": round(o.get("m", 0) / 1000, 2),
                                      "path": [[round(c[0], 5), round(c[1], 5)] for c in o.get("path", [])]})
        elif o["kind"] == "pt":
            mv = out[did]["moves"]
            pt = [round(o["c"][0], 5), round(o["c"][1], 5)]
            if mv and mv[-1].get("raw"):
                mv[-1]["path"].append(pt)
            else:
                mv.append({"t": hhmm, "min": 0, "mode": "", "km": 0, "raw": True, "path": [pt]})
    for d in out.values():
        for m in d["moves"]:
            if m.get("raw") and len(m["path"]) > 1:
                m["km"] = round(sum(km_between(m["path"][i], p) for i, p in enumerate(m["path"][1:])), 2)
        d["visits"].sort(key=lambda x: x["t"])
        d["moves"].sort(key=lambda x: x["t"])
    return out, dropped


# ────────────────────────── EXIF (표준 라이브러리) ──────────────────────────
def read_exif(path: Path):
    """JPEG의 APP1에서 촬영시각과 GPS만 읽는다. → (datetime|None, [lat,lon]|None)"""
    try:
        buf = path.open("rb").read(262144)
    except OSError:
        return None, None
    if len(buf) < 12 or buf[0:2] != b"\xff\xd8":
        return None, None
    off = 2
    while off + 4 <= len(buf):
        if buf[off] != 0xFF:
            return None, None
        marker = buf[off + 1]
        if marker == 0xDA:                      # 이미지 데이터 시작 — EXIF 없음
            return None, None
        seg_len = struct.unpack_from(">H", buf, off + 2)[0]
        if marker == 0xE1 and buf[off + 4:off + 10] == b"Exif\x00\x00":
            return _parse_tiff(buf, off + 10)
        off += 2 + seg_len
    return None, None


def _parse_tiff(buf, t):
    if t + 8 > len(buf):
        return None, None
    end = "<" if buf[t:t + 2] == b"II" else ">"
    u16 = lambda p: struct.unpack_from(end + "H", buf, p)[0]
    u32 = lambda p: struct.unpack_from(end + "I", buf, p)[0]
    try:
        if u16(t + 2) != 42:
            return None, None

        def ifd(p):
            entries = {}
            if p + 2 > len(buf):
                return entries
            for i in range(u16(p)):
                e = p + 2 + i * 12
                if e + 12 > len(buf):
                    break
                entries[u16(e)] = {"cnt": u32(e + 4), "val": e + 8}
            return entries

        def ascii_at(f):
            p = t + u32(f["val"]) if f["cnt"] > 4 else f["val"]
            raw = buf[p:p + f["cnt"]]
            return raw.split(b"\x00")[0].decode("latin1").strip()

        def rational(f, i):
            p = t + u32(f["val"]) + i * 8
            if p + 8 > len(buf):
                return 0.0
            num, den = u32(p), u32(p + 4)
            return num / den if den else 0.0

        i0 = ifd(t + u32(t + 4))
        shot = None
        if 0x8769 in i0:
            ex = ifd(t + u32(i0[0x8769]["val"]))
            f = ex.get(0x9003) or ex.get(0x9004)
            if f:
                shot = ascii_at(f)
        if not shot and 0x0132 in i0:
            shot = ascii_at(i0[0x0132])
        dt = None
        if shot:
            m = re.match(r"(\d{4})\D(\d{2})\D(\d{2})\D+(\d{2})\D(\d{2})\D(\d{2})", shot)
            if m:
                dt = datetime(*(int(x) for x in m.groups()))
        coord = None
        if 0x8825 in i0:
            g = ifd(t + u32(i0[0x8825]["val"]))
            if 2 in g and 4 in g and g[2]["cnt"] >= 3:
                lat = rational(g[2], 0) + rational(g[2], 1) / 60 + rational(g[2], 2) / 3600
                lon = rational(g[4], 0) + rational(g[4], 1) / 60 + rational(g[4], 2) / 3600
                if 1 in g and ascii_at(g[1])[:1].upper() == "S":
                    lat = -lat
                if 3 in g and ascii_at(g[3])[:1].upper() == "W":
                    lon = -lon
                coord = [round(lat, 5), round(lon, 5)]
        return dt, coord
    except (struct.error, IndexError, UnicodeDecodeError):
        return None, None


# ────────────────────────── 사진 처리 ──────────────────────────
def load_pillow(verbose=True):
    try:
        from PIL import Image
    except ImportError:
        if verbose:
            print("  ℹ Pillow 없음 → 리사이즈 없이 원본을 복사합니다 (python3 -m pip install pillow)")
        return None
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    return Image


def ingest_photos(photo_dir: Path, days, out_dir: Path, max_px: int, copy: bool, tz_min: int = 0):
    by_iso = {iso: did for did, iso in days}
    Image = load_pillow() if copy else None
    result = {did: [] for did, _ in days}
    stats = {"ok": 0, "outside": 0, "notime": 0, "heic": 0}
    files = sorted(p for p in photo_dir.rglob("*") if p.is_file() and p.suffix.lower() in PHOTO_EXT)
    for f in files:
        dt, coord = (read_exif(f) if f.suffix.lower() in JPEG_EXT else (None, None))
        if dt is None and Image is not None and f.suffix.lower() not in JPEG_EXT:
            dt, coord = _exif_via_pillow(Image, f)
        if dt is None:
            # EXIF가 없으면 파일 수정시각 — 절대 시각이므로 여행지 벽시계로 환산한다
            # (이 컴퓨터의 시간대로 읽으면 귀국 후 돌리는 사람의 KST가 찍힌다).
            dt = (datetime.fromtimestamp(f.stat().st_mtime, timezone.utc)
                  .astimezone(timezone(timedelta(minutes=tz_min))).replace(tzinfo=None))
            stats["notime"] += 1
        did = by_iso.get(dt.date().isoformat())
        if not did:
            stats["outside"] += 1
            continue
        entry = {"t": dt.strftime("%H:%M"), "c": coord, "name": f.name}
        if copy:
            rel = _write_copy(Image, f, out_dir, did, max_px)
            if rel:
                entry["src"] = rel
        result[did].append(entry)
        if f.suffix.lower() in {".heic", ".heif"}:
            stats["heic"] += 1
        stats["ok"] += 1
    for v in result.values():
        v.sort(key=lambda x: x["t"])
    return result, stats


def _exif_via_pillow(Image, f: Path):
    try:
        with Image.open(f) as im:
            ex = im.getexif()
        raw = ex.get(0x9003) or ex.get(0x0132)
        if not raw:
            return None, None
        m = re.match(r"(\d{4})\D(\d{2})\D(\d{2})\D+(\d{2})\D(\d{2})\D(\d{2})", str(raw))
        return (datetime(*(int(x) for x in m.groups())) if m else None), None
    except Exception:
        return None, None


def _write_copy(Image, src: Path, out_dir: Path, did: str, max_px: int):
    dest_dir = out_dir / did
    dest_dir.mkdir(parents=True, exist_ok=True)
    if Image is not None:
        dest = dest_dir / (src.stem + ".jpg")
        try:
            with Image.open(src) as im:
                im = im.convert("RGB")
                im.thumbnail((max_px, max_px))
                im.save(dest, "JPEG", quality=82, optimize=True)
            return f"{out_dir.name}/{did}/{dest.name}"
        except Exception as e:  # 리사이즈 실패는 원본 복사로 강등 — 사진 하나가 전체를 멈추지 않게
            print(f"  ⚠ 리사이즈 실패({src.name}) → 원본을 복사합니다: {e}")
    dest = dest_dir / src.name
    try:
        shutil.copy2(src, dest)
    except OSError as e:
        print(f"  ⚠ 사진 복사 실패({src.name}): {e}")
        return None
    return f"{out_dir.name}/{did}/{dest.name}"


# ────────────────────────── 출력 ──────────────────────────
BANNER = ("/* 여행기 데이터 — journal_ingest.py 생성. index.html 옆에 두면 자동 로드된다.\n"
          "   실제 방문 좌표와 사진 경로가 들어 있으니 공개 저장소에 올리지 말 것. */\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="구글맵 타임라인 + 사진 → journal_data.js")
    ap.add_argument("--plan", required=True, type=Path, help="계획서 index.html (DAYS의 날짜 축을 읽는다)")
    ap.add_argument("--timeline", type=Path, help="Timeline.json / 위치 기록.json / Records.json")
    ap.add_argument("--photos", type=Path, help="사진 폴더 (하위 폴더까지 훑는다)")
    ap.add_argument("--out", type=Path, help="출력 journal_data.js (기본: 계획서와 같은 폴더)")
    ap.add_argument("--photo-out", type=Path, help="사진 사본 폴더 (기본: <out과 같은 폴더>/journal_photos)")
    ap.add_argument("--tz", type=int, default=120, metavar="MIN",
                    help="타임스탬프에 오프셋이 없을 때 적용할 현지 오프셋(분). 기본 120=CEST")
    ap.add_argument("--max-px", type=int, default=1280, help="사진 긴 변 최대 픽셀 (기본 1280)")
    ap.add_argument("--no-photo-copy", action="store_true", help="사진을 복사하지 않고 시각·GPS만 기록")
    args = ap.parse_args(argv)

    if not args.timeline and not args.photos:
        ap.error("--timeline 또는 --photos 중 하나는 필요합니다")

    days = read_plan_days(args.plan)
    out_path = args.out or args.plan.with_name("journal_data.js")
    photo_out = args.photo_out or out_path.with_name("journal_photos")
    print(f"📅 여행 날짜 {len(days)}일: {days[0][1]} ~ {days[-1][1]}")

    payload = {"tzMin": args.tz, "days": {did: {"visits": [], "moves": [], "photos": []} for did, _ in days}}

    if args.timeline:
        flat = parse_timeline(json.loads(args.timeline.read_text(encoding="utf-8")), args.tz)
        buckets, dropped = bucket_by_day(flat, days, args.tz)
        for did in payload["days"]:
            payload["days"][did]["visits"] = buckets[did]["visits"]
            payload["days"][did]["moves"] = buckets[did]["moves"]
        v = sum(len(d["visits"]) for d in buckets.values())
        m = sum(len(d["moves"]) for d in buckets.values())
        print(f"🗺️  타임라인: 구간 {len(flat)}개 읽음 → 방문 {v}곳 · 이동 {m}건 (여행 기간 밖 {dropped}건 버림)")
        if not v and not m:
            print("   ⚠ 여행 기간에 해당하는 기록이 없습니다. 다른 내보내기 파일인지 확인하세요.")

    if args.photos:
        photos, st = ingest_photos(args.photos, days, photo_out, args.max_px, not args.no_photo_copy, args.tz)
        for did in payload["days"]:
            payload["days"][did]["photos"] = photos[did]
        print(f"🖼️  사진: {st['ok']}장 반영 (기간 밖 {st['outside']}장 제외 · 촬영시각 없어 수정시각 사용 {st['notime']}장"
              + (f" · HEIC {st['heic']}장" if st["heic"] else "") + ")")
        if not args.no_photo_copy:
            print(f"    사본 위치: {photo_out}")

    payload["meta"] = {"generatedAt": datetime.now().strftime("%Y-%m-%d"), "tzMin": args.tz,
                       "note": "journal_ingest.py 생성 · 좌표는 소수 5자리로 절단 · 네트워크 미사용"}
    out_path.write_text(BANNER + "var JOURNAL = " + json.dumps(payload, ensure_ascii=False) + ";\n", encoding="utf-8")
    print(f"✅ {out_path} ({out_path.stat().st_size / 1024:.0f} KB) — 계획서를 새로 고치면 여행기 탭에 나타납니다")
    print("⚠️  journal_data.js와 사진 사본은 개인 위치 기록입니다. 공개 저장소에 올리지 마세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
