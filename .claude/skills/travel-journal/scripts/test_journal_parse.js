#!/usr/bin/env node
/* 여행기 탭의 브라우저 파싱 로직 단위 테스트 (의존성 없음).
 *
 *   node test_journal_parse.js ../../../../YYYYMM_지역명/index.html
 *
 * 계획서 HTML의 <script> 블록을 그대로 evaluate해서 jrParseTimeline / jrExif / jrDiff 를 직접 호출한다.
 * 브라우저를 띄우지 않고도 "구글 타임라인 4형식"과 EXIF 판독이 깨졌는지 즉시 잡힌다.
 */
'use strict';
const fs = require('fs');
const path = process.argv[2];
if (!path) { console.error('사용법: node test_journal_parse.js <계획서 index.html 경로>'); process.exit(2); }

/* ── 최소 DOM 스텁 ── */
const noop = () => {};
const elStub = () => new Proxy({}, {
    get(t, k) {
        if (k === 'style' || k === 'dataset' || k === 'classList') return elStub();
        if (k === 'innerHTML' || k === 'textContent' || k === 'value') return t[k] || '';
        if (k === 'files') return [];
        if (k === 'hidden') return false;
        if (typeof k === 'string' && ['querySelectorAll','getElementsByTagName'].includes(k)) return () => [];
        return typeof t[k] === 'undefined' ? noop : t[k];
    },
    set(t, k, v) { t[k] = v; return true; }
});
global.document = {
    getElementById: () => elStub(), querySelectorAll: () => [], createElement: () => elStub(),
    addEventListener: noop, body: elStub(), head: elStub()
};
global.window = {addEventListener: noop, scrollTo: noop, matchMedia: () => ({matches:false, addEventListener:noop})};
global.localStorage = {_d:{}, getItem(k){return this._d[k] ?? null}, setItem(k,v){this._d[k]=String(v)}, removeItem(k){delete this._d[k]}};
global.speechSynthesis = {getVoices:()=>[], addEventListener:noop, speak:noop, cancel:noop, pause:noop, resume:noop, speaking:false, paused:false};
global.SpeechSynthesisUtterance = function(){ this.text=''; };
global.IntersectionObserver = class { observe(){} unobserve(){} disconnect(){} };
const leafStub = () => new Proxy({}, {get: () => (...a) => leafStub()});
global.L = new Proxy({}, {get: () => (...a) => leafStub()});
global.fetch = () => Promise.reject(new Error('no network in test'));
// node 22의 navigator는 getter뿐이라 대입이 아니라 재정의가 필요하다
try { Object.defineProperty(global, 'navigator', {value:{language:'ko-KR', userAgent:'node'}, configurable:true}); } catch(e) {}

/* ── 계획서 스크립트 로드 ── */
const html = fs.readFileSync(path, 'utf-8');
const m = html.match(/\n<script>\n([\s\S]*?)\n<\/script>/);
if (!m) { console.error('계획서에서 <script> 블록을 찾지 못했습니다.'); process.exit(2); }
const api = (0, eval)(m[1] + `
;({jrParseTimeline, jrExif, jrLL, jrLocal, jrDiff, jrKm, DAYS, jrReadPhotoAvailable: typeof jrReadPhoto === 'function'})`);
const {jrParseTimeline, jrExif, jrLL, jrDiff, DAYS} = api;

let fail = 0;
const ok = (name, cond, extra) => {
    console.log(`${cond ? '  ✓' : '  ✗'} ${name}${extra !== undefined ? ` → ${extra}` : ''}`);
    if (!cond) fail++;
};
const D1 = DAYS[0], LAST = DAYS[DAYS.length-1];
const c0 = (D1.stops.find(s=>s.coord) || {}).coord;

console.log('\n[좌표 표기 4종]');
ok('"50.0865°, 14.4114°"', JSON.stringify(jrLL('50.0865°, 14.4114°')) === '[50.0865,14.4114]');
ok('"geo:50.0865,14.4114"', JSON.stringify(jrLL('geo:50.0865,14.4114')) === '[50.0865,14.4114]');
ok('latitudeE7', JSON.stringify(jrLL({latitudeE7:500865000, longitudeE7:144114000})) === '[50.0865,14.4114]');
ok('latE7', JSON.stringify(jrLL({latE7:500865000, lngE7:144114000})) === '[50.0865,14.4114]');
ok('빈 값은 null', jrLL(null) === null && jrLL('없음') === null);

console.log('\n[① 기기 내보내기 semanticSegments]');
let r = jrParseTimeline({semanticSegments:[
    {startTime:`${D1.iso}T09:00:00.000+02:00`, endTime:`${D1.iso}T09:50:00.000+02:00`,
     visit:{topCandidate:{placeLocation:{latLng:`${c0[0]}°, ${c0[1]}°`}}}},
    {startTime:`${D1.iso}T09:50:00.000+02:00`, endTime:`${D1.iso}T10:10:00.000+02:00`,
     activity:{start:{latLng:`${c0[0]}°, ${c0[1]}°`}, end:{latLng:'50.0870°, 14.4208°'},
               distanceMeters:'1230', topCandidate:{type:'walking'}}},
    {startTime:`${D1.iso}T11:00:00.000+02:00`, endTime:`${D1.iso}T11:20:00.000+02:00`,
     timelinePath:[{point:'50.0870°, 14.4208°'}, {point:'50.0847°, 14.4158°'}]}
]}, 120);
ok('방문 1건', r.days[D1.id].visits.length === 1);
ok('방문 시각이 현지 09:00', r.days[D1.id].visits[0].t === '09:00', r.days[D1.id].visits[0].t);
ok('체류 50분', r.days[D1.id].visits[0].min === 50);
ok('이동 2건(activity + timelinePath)', r.days[D1.id].moves.length === 2);
ok('거리 1.23km', r.days[D1.id].moves[0].km === 1.23, r.days[D1.id].moves[0].km);
ok('이동수단 walking', r.days[D1.id].moves[0].mode === 'walking');

console.log('\n[② iOS 최상위 배열 + geo: 표기]');
r = jrParseTimeline([
    {startTime:`${LAST.iso}T14:00:00+02:00`, endTime:`${LAST.iso}T14:30:00+02:00`,
     visit:{topCandidate:{placeLocation:{latLng:'47.5072,19.0455'}}}}
], 120);
ok('마지막 날에 담김', r.days[LAST.id].visits.length === 1);
ok('시각 14:00', r.days[LAST.id].visits[0].t === '14:00');

console.log('\n[③ 레거시 Takeout timelineObjects]');
r = jrParseTimeline({timelineObjects:[
    {placeVisit:{location:{latitudeE7:Math.round(c0[0]*1e7), longitudeE7:Math.round(c0[1]*1e7), name:'카를교'},
                 duration:{startTimestamp:`${D1.iso}T05:00:00Z`, endTimestamp:`${D1.iso}T05:40:00Z`}}},
    {activitySegment:{activityType:'IN_TRAM', distance:2400,
                      duration:{startTimestamp:`${D1.iso}T06:00:00Z`, endTimestamp:`${D1.iso}T06:15:00Z`},
                      waypointPath:{waypoints:[{latE7:500865000, lngE7:144114000}, {latE7:500870000, lngE7:144208000}]}}}
]}, 120);
ok('Z 타임스탬프를 +2h 보정 → 07:00', r.days[D1.id].visits[0].t === '07:00', r.days[D1.id].visits[0].t);
ok('장소명 보존', r.days[D1.id].visits[0].name === '카를교');
ok('이동수단 소문자화', r.days[D1.id].moves[0].mode === 'in_tram');
ok('경로 점 2개', r.days[D1.id].moves[0].path.length === 2);

console.log('\n[④ Records.json 원시 점]');
r = jrParseTimeline({locations:[
    {latitudeE7:500865000, longitudeE7:144114000, timestamp:`${D1.iso}T08:00:00+02:00`},
    {latitudeE7:500870000, longitudeE7:144208000, timestamp:`${D1.iso}T08:05:00+02:00`},
    {latitudeE7:500847000, longitudeE7:144158000, timestamp:`${D1.iso}T08:10:00+02:00`}
]}, 120);
ok('한 경로로 합쳐짐', r.days[D1.id].moves.length === 1, r.days[D1.id].moves.length);
ok('점 3개', r.days[D1.id].moves[0].path.length === 3);
ok('거리 자동 계산', r.days[D1.id].moves[0].km > 0, r.days[D1.id].moves[0].km);

console.log('\n[시각은 항상 여행지 기준 — 귀국 후 내보내면 파일에 KST 오프셋이 붙는다]');
r = jrParseTimeline({semanticSegments:[
    // 첫날 현지 21:30의 기록이 +09:00 표기(=다음날 04:30 KST)로 나온 경우 — 절대 시각은 같다
    {startTime:`${DAYS[1].iso}T04:30:00+09:00`, endTime:`${DAYS[1].iso}T05:30:00+09:00`,
     visit:{topCandidate:{placeLocation:{latLng:`${c0[0]},${c0[1]}`}}}}
]}, 120);
ok('KST 표기를 현지 시각으로 환산 → 21:30', r.days[D1.id].visits[0].t === '21:30', r.days[D1.id].visits[0].t);
ok('파일에 있던 오프셋을 알려준다', r.srcOff.includes('+09:00'), JSON.stringify(r.srcOff));
r = jrParseTimeline({semanticSegments:[
    {startTime:`${D1.iso}T21:30:00`, endTime:`${D1.iso}T22:00:00`,
     visit:{topCandidate:{placeLocation:{latLng:`${c0[0]},${c0[1]}`}}}}
]}, 120);
ok('오프셋 없는 문자열은 이미 현지 벽시계 → 21:30', r.days[D1.id].visits[0].t === '21:30', r.days[D1.id].visits[0].t);

console.log('\n[여행 기간 밖 데이터는 버린다]');
r = jrParseTimeline({semanticSegments:[
    {startTime:'2020-01-01T09:00:00+09:00', endTime:'2020-01-01T10:00:00+09:00',
     visit:{topCandidate:{placeLocation:{latLng:'37.5,127.0'}}}}
]}, 120);
ok('집 좌표가 남지 않음', Object.values(r.days).every(d=>!d.visits.length && !d.moves.length));
ok('버린 개수를 보고', r.dropped === 1, r.dropped);

console.log('\n[계획 대비 실제 판정]');
const off = [c0[0] + 0.02, c0[1] + 0.02];        // 계획 장소에서 약 2.5km 떨어진 지점
const near = [c0[0] + 0.004, c0[1]];             // 약 440m — 매칭은 안 되지만 "근처"로 부를 거리
global.JR = null;
const injected = (0, eval)(m[1] + `
;JR = {tzMin:120, names:{}, days:Object.fromEntries(DAYS.map(d=>[d.id,{visits:[],moves:[],photos:[]}]))};
JR.days[DAYS[0].id].visits = [
   {t:'09:00', min:40, c:[${c0[0]}, ${c0[1]}], name:''},
   {t:'12:00', min:30, c:[${off[0]}, ${off[1]}], name:'즉흥 카페'}];
jrDiff(DAYS[0])`);
ok('계획 장소와 매칭', injected.visits[0].plan !== null);
ok('매칭되면 계획서의 한국어 이름을 붙인다', injected.visits[0].lkind === 'plan' && !!injected.visits[0].label,
    injected.visits[0].label);
ok('멀리 떨어진 곳은 즉흥으로 분류', injected.visits[1].plan === null);
ok('타임라인이 준 이름은 그대로 쓴다', injected.visits[1].label === '즉흥 카페' && injected.visits[1].lkind === 'timeline');
ok('즉흥 1건', injected.extra.length === 1);
ok('못 간 곳 = 전체 계획 − 1', injected.missed.length === D1.stops.filter(s=>s.coord).length - 1
    + D1.stops.filter(s=>!s.coord).length, injected.missed.length);

console.log('\n[장소 이름 4단계 — 좌표가 숫자로 노출되지 않아야 한다]');
const named = (0, eval)(m[1] + `
;JR = {tzMin:120, names:{}, days:Object.fromEntries(DAYS.map(d=>[d.id,{visits:[],moves:[],photos:[]}]))};
JR.days[DAYS[0].id].visits = [
   {t:'09:00', min:40, c:[${near[0]}, ${near[1]}], name:'', pid:'ChIJTEST'},
   {t:'12:00', min:30, c:[${off[0]}, ${off[1]}], name:''}];
JR.names[jrKey([${off[0]}, ${off[1]}])] = '내가 붙인 이름';
({d:jrDiff(DAYS[0]), url:jrMapUrl({c:[${near[0]}, ${near[1]}], pid:'ChIJTEST'})})`);
ok('이름 없고 가까우면 "○○ 근처"', named.d.visits[0].lkind === 'near' && /근처$/.test(named.d.visits[0].label),
    named.d.visits[0].label);
ok('근처 거리를 m로 알려준다', named.d.visits[0].lm > 300 && named.d.visits[0].lm < 600, named.d.visits[0].lm);
ok('내가 붙인 이름이 최우선', named.d.visits[1].label === '내가 붙인 이름' && named.d.visits[1].lkind === 'user');
ok('라벨에 좌표 숫자가 남지 않음', named.d.visits.every(v=>!/\d+\.\d{3}/.test(v.label)));
ok('placeId가 있으면 지도 링크가 그 장소로', named.url.includes('query_place_id=ChIJTEST'));

console.log('\n[전체 동선 — 모든 날짜를 한 줄로 잇는다]');
const trip = (0, eval)(m[1] + `
;JR = {tzMin:120, names:{}, days:Object.fromEntries(DAYS.map(d=>[d.id,{visits:[],moves:[],photos:[]}]))};
JR.days[DAYS[0].id].visits = [{t:'09:00', min:20, c:[50.09,14.39], name:'', pid:''}];
JR.days[DAYS[0].id].moves  = [{t:'10:00', min:60, mode:'walking', km:3, path:[[50.1,14.4],[50.11,14.41],[50.12,14.42]]}];
JR.days[DAYS[1].id].moves  = [{t:'08:00', min:30, mode:'in_train', km:7, path:[[48.2,16.3],[48.21,16.31]]}];
({t:jrTripPts(), shift:[jrShift('23:50', 20), jrShift('00:10', -20), jrShift('10:00', 30)],
  panel:jrTripPanel(), hue:[jrTripHue(0), jrTripHue(DAYS.length-1)],
  none:(()=>{ const keep = JR; JR = null; const p = jrTripPanel(); JR = keep; return p; })()})`);
const T = trip.t;
ok('방문·이동이 시각 순서로 이어진다', T.pts[0].t === '09:00' && T.pts[1].t === '10:00', T.pts.slice(0,2).map(p=>p.t).join(' → '));
ok('날짜별 구간 (D1 4점 · D2 2점 · 나머지 0)',
    T.range[0].e - T.range[0].s === 4 && T.range[1].e - T.range[1].s === 2 &&
    T.range.slice(2).every(r => r.e === r.s), T.range.map(r=>r.e-r.s).join('/'));
ok('모든 점에 날짜 번호가 붙는다', T.pts.every(p => p.d >= 0 && p.d < DAYS.length));
ok('이동 중간 점의 시각이 진행한다', T.pts[2].t === '10:30', T.pts[2].t);
ok('누적 km이 이동 거리 합과 같다', Math.abs(T.km - 10) < 1e-9 && Math.abs(T.pts[T.pts.length-1].km - 10) < 1e-9, T.km);
ok('누적 km은 줄지 않는다', T.pts.every((p,i) => i === 0 || p.km >= T.pts[i-1].km - 1e-9));
ok('자정을 넘는 시각도 감싼다', trip.shift[0] === '00:10' && trip.shift[1] === '23:50' && trip.shift[2] === '10:30',
    trip.shift.join(' / '));
ok('날짜마다 다른 색', trip.hue[0] !== trip.hue[DAYS.length-1]);
ok('패널에 lazy init용 지도 자리가 있다', /data-jrtrip/.test(trip.panel));
ok('기록 없는 날 버튼은 비활성', /disabled[^>]*>D3/.test(trip.panel) || trip.panel.includes('cursor-not-allowed'));
ok('기록이 없으면 패널을 만들지 않는다', trip.none === '');

console.log('\n[EXIF 판독 — 합성 JPEG]');
function fakeJpeg(dateStr, lat, lon) {
    const T = Buffer.alloc(178);
    T.write('II', 0); T.writeUInt16LE(0x2A, 2); T.writeUInt32LE(8, 4);
    T.writeUInt16LE(2, 8);
    const entry = (p, tag, type, cnt, val) => {
        T.writeUInt16LE(tag, p); T.writeUInt16LE(type, p+2); T.writeUInt32LE(cnt, p+4); T.writeUInt32LE(val, p+8); };
    entry(10, 0x8769, 4, 1, 38);            // ExifIFD → 38
    entry(22, 0x8825, 4, 1, 76);            // GPS IFD → 76
    T.writeUInt32LE(0, 34);
    T.writeUInt16LE(1, 38);
    entry(40, 0x9003, 2, 20, 56);           // DateTimeOriginal → 56
    T.writeUInt32LE(0, 52);
    T.write(dateStr + '\0', 56, 'latin1');
    T.writeUInt16LE(4, 76);
    const dms = (v) => { const d = Math.floor(v), mm = Math.floor((v-d)*60), s = Math.round(((v-d)*60-mm)*60*100);
        return [d, mm, s]; };
    const [la, lb, lc] = dms(Math.abs(lat)), [oa, obb, oc] = dms(Math.abs(lon));
    const refBuf = (ch) => { const b = Buffer.alloc(4); b.write(ch + '\0', 0, 'latin1'); return b.readUInt32LE(0); };
    entry(78,  1, 2, 2, refBuf(lat >= 0 ? 'N' : 'S'));
    entry(90,  2, 5, 3, 130);
    entry(102, 3, 2, 2, refBuf(lon >= 0 ? 'E' : 'W'));
    entry(114, 4, 5, 3, 154);
    T.writeUInt32LE(0, 126);
    const rat = (p, a, b) => { T.writeUInt32LE(a, p); T.writeUInt32LE(b, p+4); };
    rat(130, la, 1); rat(138, lb, 1); rat(146, lc, 100);
    rat(154, oa, 1); rat(162, obb, 1); rat(170, oc, 100);
    const app1 = Buffer.concat([Buffer.from([0xFF, 0xE1]), Buffer.alloc(2), Buffer.from('Exif\0\0', 'latin1'), T]);
    app1.writeUInt16BE(app1.length - 2, 2);
    return Buffer.concat([Buffer.from([0xFF, 0xD8]), app1, Buffer.from([0xFF, 0xD9])]);
}
const jb = fakeJpeg('2026:08:12 18:00:00', 47.5072, 19.0455);
const ex = jrExif(jb.buffer.slice(jb.byteOffset, jb.byteOffset + jb.byteLength));
ok('EXIF를 읽었다', !!ex);
ok('촬영시각', ex && ex.ts === '2026:08:12 18:00:00', ex && ex.ts);
ok('GPS 위도 ≈ 47.5072', ex && Math.abs(ex.lat - 47.5072) < 1e-4, ex && ex.lat);
ok('GPS 경도 ≈ 19.0455', ex && Math.abs(ex.lon - 19.0455) < 1e-4, ex && ex.lon);
const south = fakeJpeg('2026:01:01 00:00:00', -33.8688, -151.2093);
const exS = jrExif(south.buffer.slice(south.byteOffset, south.byteOffset + south.byteLength));
ok('남반구·서경 부호', exS && exS.lat < 0 && exS.lon < 0, exS && `${exS.lat.toFixed(3)}, ${exS.lon.toFixed(3)}`);
ok('EXIF 없는 파일은 null', jrExif(Buffer.from([0xFF,0xD8,0xFF,0xDA,0x00,0x02]).buffer) === null);
ok('빈 버퍼도 안전', jrExif(new ArrayBuffer(2)) === null);

console.log(fail ? `\n❌ 실패 ${fail}건\n` : '\n✅ 전부 통과\n');
process.exit(fail ? 1 : 0);
