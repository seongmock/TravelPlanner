#!/usr/bin/env python3
"""journal_ingest.py 단위 테스트 — 네트워크·Pillow·실제 사진 없이 동작한다.

  python3 -m unittest .agents/skills/travel-journal/scripts/test_journal_ingest.py
"""
import json
import struct
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import journal_ingest as ji  # noqa: E402

DAYS = [("d1", "2026-08-08"), ("d2", "2026-08-09"), ("d5", "2026-08-12")]


# ────────────────────────── 합성 JPEG (EXIF 테스트용) ──────────────────────────
def fake_jpeg(date_str="2026:08:12 18:00:00", lat_ref=b"N", lon_ref=b"E"):
    """DateTimeOriginal + GPS(47.5072, 19.0455)만 담은 178바이트 TIFF를 JPEG로 감싼다."""
    def entry(tag, typ, cnt, val_bytes):
        return struct.pack("<HHI", tag, typ, cnt) + val_bytes

    tiff = bytearray(b"II" + struct.pack("<HI", 42, 8))
    # IFD0 @8: ExifIFD→38, GPS IFD→76
    tiff += struct.pack("<H", 2)
    tiff += entry(0x8769, 4, 1, struct.pack("<I", 38))
    tiff += entry(0x8825, 4, 1, struct.pack("<I", 76))
    tiff += struct.pack("<I", 0)
    assert len(tiff) == 38, len(tiff)
    # ExifIFD @38: DateTimeOriginal(ASCII 20) → 56
    tiff += struct.pack("<H", 1)
    tiff += entry(0x9003, 2, 20, struct.pack("<I", 56))
    tiff += struct.pack("<I", 0)
    assert len(tiff) == 56, len(tiff)
    tiff += date_str.encode("ascii")[:19].ljust(19, b" ") + b"\x00"
    assert len(tiff) == 76, len(tiff)
    # GPS IFD @76: Ref는 인라인, 좌표 RATIONAL은 130 / 154
    tiff += struct.pack("<H", 4)
    tiff += entry(1, 2, 2, lat_ref + b"\x00\x00\x00")
    tiff += entry(2, 5, 3, struct.pack("<I", 130))
    tiff += entry(3, 2, 2, lon_ref + b"\x00\x00\x00")
    tiff += entry(4, 5, 3, struct.pack("<I", 154))
    tiff += struct.pack("<I", 0)
    assert len(tiff) == 130, len(tiff)
    tiff += struct.pack("<IIIIII", 47, 1, 30, 1, 2592, 100)     # 47°30'25.92"
    tiff += struct.pack("<IIIIII", 19, 1, 2, 1, 438, 10)    # 19°2'43.8"
    assert len(tiff) == 178, len(tiff)
    app1 = b"\xff\xe1" + struct.pack(">H", 2 + 6 + len(tiff)) + b"Exif\x00\x00" + bytes(tiff)
    return b"\xff\xd8" + app1 + b"\xff\xd9"


class 좌표표기(unittest.TestCase):
    def test_기기내보내기_도(self):
        self.assertEqual(ji.latlng("50.0865°, 14.4114°"), [50.0865, 14.4114])

    def test_ios_geo(self):
        self.assertEqual(ji.latlng("geo:50.08,14.41"), [50.08, 14.41])

    def test_레거시_e7(self):
        self.assertEqual(ji.latlng({"latitudeE7": 500865000, "longitudeE7": 144114000}), [50.0865, 14.4114])
        self.assertEqual(ji.latlng({"latE7": -338688000, "lngE7": 1512093000}), [-33.8688, 151.2093])

    def test_못읽으면_None(self):
        self.assertIsNone(ji.latlng(None))
        self.assertIsNone(ji.latlng({"foo": 1}))


class 시각변환(unittest.TestCase):
    def test_같은_오프셋이면_그대로(self):
        self.assertEqual(ji.local_dt("2026-08-12T18:00:00+02:00", 120), datetime(2026, 8, 12, 18, 0))

    def test_귀국후_내보낸_KST표기를_여행지_시각으로(self):
        # 휴대폰이 유럽 기록에 +09:00을 붙여 내보내도 표시는 여행지(+02:00) 기준이어야 한다
        self.assertEqual(ji.local_dt("2026-08-13T01:00:00+09:00", 120), datetime(2026, 8, 12, 18, 0))

    def test_Z는_여행지_오프셋_적용(self):
        self.assertEqual(ji.local_dt("2026-08-12T05:00:00Z", 120), datetime(2026, 8, 12, 7, 0))

    def test_오프셋_없으면_그대로(self):
        self.assertEqual(ji.local_dt("2026-08-12T18:00:00", 120), datetime(2026, 8, 12, 18, 0))

    def test_쓰레기값은_None(self):
        self.assertIsNone(ji.local_dt("어제", 120))
        self.assertIsNone(ji.local_dt(None, 120))


class 타임라인_4형식(unittest.TestCase):
    def test_기기내보내기_semanticSegments(self):
        raw = {"semanticSegments": [
            {"startTime": "2026-08-12T09:00:00.000+02:00", "endTime": "2026-08-12T09:50:00.000+02:00",
             "visit": {"topCandidate": {"placeLocation": {"latLng": "47.5072°, 19.0455°"}, "name": "국회의사당",
                                        "placeId": "places/ChIJTESTTESTTEST"}}},
            {"startTime": "2026-08-12T10:00:00.000+02:00", "endTime": "2026-08-12T10:20:00.000+02:00",
             "activity": {"start": {"latLng": "47.49°, 19.05°"}, "end": {"latLng": "47.50°, 19.06°"},
                          "distanceMeters": 1230, "topCandidate": {"type": "walking"}}},
        ]}
        days, dropped = ji.bucket_by_day(ji.parse_timeline(raw, 120), DAYS, 120)
        d5 = days["d5"]
        self.assertEqual(dropped, 0)
        # placeId는 'places/' 접두어를 떼고 담긴다 — 지도 링크가 좌표가 아니라 그 장소로 열리게 하려고
        self.assertEqual(d5["visits"][0], {"t": "09:00", "min": 50, "c": [47.5072, 19.0455], "name": "국회의사당",
                                           "pid": "ChIJTESTTESTTEST"})
        self.assertEqual((d5["moves"][0]["km"], d5["moves"][0]["mode"], len(d5["moves"][0]["path"])),
                         (1.23, "walking", 2))

    def test_ios_최상위배열(self):
        raw = [{"startTime": "2026-08-09T14:00:00+02:00", "endTime": "2026-08-09T14:30:00+02:00",
                "visit": {"topCandidate": {"placeLocation": {"latLng": "geo:50.0865,14.4114"}}}}]
        days, _ = ji.bucket_by_day(ji.parse_timeline(raw, 120), DAYS, 120)
        self.assertEqual(days["d2"]["visits"][0]["c"], [50.0865, 14.4114])
        self.assertEqual(days["d2"]["visits"][0]["min"], 30)

    def test_레거시_timelineObjects(self):
        raw = {"timelineObjects": [
            {"placeVisit": {"location": {"latitudeE7": 500865000, "longitudeE7": 144114000, "name": "구시가 광장"},
                            "duration": {"startTimestamp": "2026-08-08T05:00:00Z",
                                         "endTimestamp": "2026-08-08T06:00:00Z"}}},
            {"activitySegment": {"activityType": "IN_TRAM", "distance": 2400,
                                 "duration": {"startTimestamp": "2026-08-08T07:00:00Z",
                                              "endTimestamp": "2026-08-08T07:15:00Z"},
                                 "waypointPath": {"waypoints": [{"latE7": 500800000, "lngE7": 144000000},
                                                                {"latE7": 500900000, "lngE7": 144200000}]}}},
        ]}
        days, _ = ji.bucket_by_day(ji.parse_timeline(raw, 120), DAYS, 120)
        d1 = days["d1"]
        self.assertEqual(d1["visits"][0]["t"], "07:00")          # Z + 폴백 2시간
        self.assertEqual(d1["visits"][0]["name"], "구시가 광장")
        self.assertEqual(d1["moves"][0]["mode"], "in_tram")
        self.assertEqual(d1["moves"][0]["km"], 2.4)
        self.assertEqual(len(d1["moves"][0]["path"]), 2)

    def test_records_원시좌표는_하나로_합쳐지고_거리계산(self):
        raw = {"locations": [
            {"latitudeE7": 500865000, "longitudeE7": 144114000, "timestamp": "2026-08-08T10:00:00+02:00"},
            {"latitudeE7": 500900000, "longitudeE7": 144200000, "timestamp": "2026-08-08T10:05:00+02:00"},
            {"latitudeE7": 500950000, "longitudeE7": 144300000, "timestamp": "2026-08-08T10:10:00+02:00"},
        ]}
        days, _ = ji.bucket_by_day(ji.parse_timeline(raw, 120), DAYS, 120)
        moves = days["d1"]["moves"]
        self.assertEqual(len(moves), 1)
        self.assertEqual(len(moves[0]["path"]), 3)
        self.assertGreater(moves[0]["km"], 0)

    def test_timestampMs_구형식(self):
        raw = {"locations": [{"latitudeE7": 500865000, "longitudeE7": 144114000,
                              "timestampMs": "1786269600000"}]}
        self.assertEqual(len(ji.parse_timeline(raw, 120)), 1)

    def test_여행기간_밖은_버린다(self):
        raw = {"semanticSegments": [
            {"startTime": "2026-07-01T09:00:00+02:00", "endTime": "2026-07-01T09:10:00+02:00",
             "visit": {"topCandidate": {"placeLocation": {"latLng": "37.5°, 127.0°"}}}},
            {"startTime": "2026-08-12T09:00:00+02:00", "endTime": "2026-08-12T09:10:00+02:00",
             "visit": {"topCandidate": {"placeLocation": {"latLng": "47.5°, 19.05°"}}}},
        ]}
        days, dropped = ji.bucket_by_day(ji.parse_timeline(raw, 120), DAYS, 120)
        self.assertEqual(dropped, 1)
        self.assertEqual(len(days["d5"]["visits"]), 1)
        self.assertEqual(len(days["d1"]["visits"]), 0)

    def test_좌표는_소수5자리로_절단(self):
        raw = {"semanticSegments": [{"startTime": "2026-08-12T09:00:00+02:00", "endTime": "2026-08-12T09:01:00+02:00",
                                     "visit": {"topCandidate": {"placeLocation": {"latLng": "47.50721234°, 19.04559876°"}}}}]}
        days, _ = ji.bucket_by_day(ji.parse_timeline(raw, 120), DAYS, 120)
        self.assertEqual(days["d5"]["visits"][0]["c"], [47.50721, 19.0456])


class EXIF(unittest.TestCase):
    def _write(self, data, name="a.jpg"):
        d = Path(tempfile.mkdtemp())
        p = d / name
        p.write_bytes(data)
        return p

    def test_촬영시각과_GPS(self):
        dt, c = ji.read_exif(self._write(fake_jpeg()))
        self.assertEqual(dt, datetime(2026, 8, 12, 18, 0, 0))
        self.assertAlmostEqual(c[0], 47.5072, places=4)
        self.assertAlmostEqual(c[1], 19.0455, places=4)

    def test_남반구_서경_부호(self):
        _, c = ji.read_exif(self._write(fake_jpeg(lat_ref=b"S", lon_ref=b"W")))
        self.assertLess(c[0], 0)
        self.assertLess(c[1], 0)

    def test_EXIF없는_JPEG는_None(self):
        self.assertEqual(ji.read_exif(self._write(b"\xff\xd8\xff\xda" + b"\x00" * 20)), (None, None))

    def test_잘린파일도_예외없음(self):
        self.assertEqual(ji.read_exif(self._write(b"\xff\xd8")), (None, None))

    def test_JPEG가_아니면_None(self):
        self.assertEqual(ji.read_exif(self._write(b"not an image at all")), (None, None))


class 사진수집(unittest.TestCase):
    def setUp(self):
        self.src = Path(tempfile.mkdtemp())
        (self.src / "in.jpg").write_bytes(fake_jpeg("2026:08:12 18:00:00"))
        (self.src / "sub").mkdir()
        (self.src / "sub" / "also.jpg").write_bytes(fake_jpeg("2026:08:09 07:30:00"))
        (self.src / "before.jpg").write_bytes(fake_jpeg("2026:01:01 12:00:00"))
        (self.src / "note.txt").write_text("사진 아님")

    def test_날짜별_분류와_기간밖_제외(self):
        out = Path(tempfile.mkdtemp()) / "photos"
        photos, st = ji.ingest_photos(self.src, DAYS, out, 640, copy=False)
        self.assertEqual(st["ok"], 2)
        self.assertEqual(st["outside"], 1)
        self.assertEqual([p["t"] for p in photos["d5"]], ["18:00"])
        self.assertEqual([p["t"] for p in photos["d2"]], ["07:30"])
        self.assertEqual(photos["d1"], [])
        self.assertNotIn("src", photos["d5"][0])          # 복사 안 하면 경로 없음

    def test_복사하면_상대경로가_붙는다(self):
        out = Path(tempfile.mkdtemp()) / "journal_photos"
        photos, _ = ji.ingest_photos(self.src, DAYS, out, 640, copy=True)
        rel = photos["d5"][0]["src"]
        self.assertTrue(rel.startswith("journal_photos/d5/"))
        self.assertTrue((out.parent / rel).exists())

    def test_Pillow_없어도_원본이_복사된다(self):
        out = Path(tempfile.mkdtemp()) / "journal_photos"
        rel = ji._write_copy(None, self.src / "in.jpg", out, "d5", 640)
        self.assertEqual(rel, "journal_photos/d5/in.jpg")
        self.assertEqual((out / "d5" / "in.jpg").read_bytes(), (self.src / "in.jpg").read_bytes())


class 계획서읽기(unittest.TestCase):
    def _plan(self, body):
        p = Path(tempfile.mkdtemp()) / "index.html"
        p.write_text(body, encoding="utf-8")
        return p

    def test_DAYS에서_날짜축_추출(self):
        p = self._plan("<script>const DAYS=[{id:'d1', iso:'2026-08-08', city:'프라하'},"
                       "{id:'d2', iso:'2026-08-09'}];</script>")
        self.assertEqual(ji.read_plan_days(p), [("d1", "2026-08-08"), ("d2", "2026-08-09")])

    def test_못찾으면_중단(self):
        with self.assertRaises(SystemExit):
            ji.read_plan_days(self._plan("<html>계획서 아님</html>"))


class 출력(unittest.TestCase):
    def test_journal_data_js가_생성되고_JOURNAL을_담는다(self):
        tmp = Path(tempfile.mkdtemp())
        plan = tmp / "index.html"
        plan.write_text("<script>const DAYS=[{id:'d5', iso:'2026-08-12'}];</script>", encoding="utf-8")
        tl = tmp / "Timeline.json"
        tl.write_text(json.dumps({"semanticSegments": [
            {"startTime": "2026-08-12T18:00:00+02:00", "endTime": "2026-08-12T19:00:00+02:00",
             "visit": {"topCandidate": {"placeLocation": {"latLng": "47.5072°, 19.0455°"}, "name": "저녁"}}}]}),
            encoding="utf-8")
        out = tmp / "journal_data.js"
        rc = ji.main(["--plan", str(plan), "--timeline", str(tl), "--out", str(out)])
        self.assertEqual(rc, 0)
        txt = out.read_text(encoding="utf-8")
        self.assertTrue(txt.lstrip().startswith("/*"))
        payload = json.loads(txt[txt.index("var JOURNAL = ") + len("var JOURNAL = "):].rstrip().rstrip(";"))
        self.assertEqual(payload["days"]["d5"]["visits"][0]["min"], 60)
        self.assertEqual(payload["tzMin"], 120)

    def test_입력이_하나도_없으면_에러(self):
        tmp = Path(tempfile.mkdtemp())
        plan = tmp / "index.html"
        plan.write_text("<script>const DAYS=[{id:'d1', iso:'2026-08-08'}];</script>", encoding="utf-8")
        with self.assertRaises(SystemExit):
            ji.main(["--plan", str(plan)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
