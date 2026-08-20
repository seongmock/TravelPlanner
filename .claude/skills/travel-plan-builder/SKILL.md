---
name: travel-plan-builder
description: 검증된 리서치를 단일 HTML 인터랙티브 여행 계획서로 만든다. 날짜별 탭 + 타임라인 + Leaflet 지도 + 구간별 구글맵 길찾기 + 선택지 저장(localStorage) + KML/캘린더 내보내기 + 🎧 가이드 해설·음성 낭독 + 오늘 날짜 탭 자동 오픈 패턴. "여행 계획서 작성/수정", "일정 UI 개선", "계획서 HTML", "가이드 해설/오디오 추가" 요청 시 적용.
license: MIT
metadata:
  category: travel
  locale: ko-KR
  phase: v1
---

# 인터랙티브 여행 계획서 빌더

## 이 스킬이 하는 일

`travel-research` 스킬(또는 동등한 조사)의 결과를 **의존성 없는 단일 `index.html`**로 만든다.
입력은 트랙 원문이 아니라 **전체 재검토 ⛳ 를 통과한 `research/README.md`의 교차검증 최종 결론**이다. 재검토를 건너뛰고 트랙 원문을 직접 옮기면 트랙 간 상충이 그대로 계획서에 실린다.
참고 구현: 이 저장소의 `202608_동유럽3국/index.html` — 새 여행 계획서를 만들거나 수정할 때 이 파일의 구조를 그대로 따른다.

계획서는 **집에서 짜는 문서가 아니라 현지에서 꺼내 보는 화면**이다. 그래서 오늘 날짜 탭이 자동으로 열리고,
장소마다 가이드 해설을 펼쳐 읽거나 귀로 들을 수 있어야 한다.

## 절대 규칙 (데이터 무결성)

1. **확정 정보는 불변**: 항공편·기차·숙소·확정 예약(식당 등)은 사용자가 저장해 둔 값을 그대로 쓴다. 임의로 시간/역/주소를 바꾸지 않는다.
2. **단일 소스 원칙**: 같은 정보(기차 시간, 숙소 주소)가 페이지 여러 곳에 나오면 반드시 일치시킨다. 수정 전 기존 파일에서 불일치를 먼저 찾아 확정 정보 기준으로 통일한다.
3. 확정 항목에는 `확정` 배지를, 변경 가능한 항목에는 예약/대안 링크를 단다.
4. 모든 시간·요금에 "조사 기준일"을 명시한다.

## 기술 스택 (단일 파일, CDN만 사용)

- Tailwind CSS: `https://cdn.tailwindcss.com` (JS로 주입한 DOM도 JIT 적용됨)
- Leaflet 1.9.4 + 구글맵 타일: `https://{s}.google.com/vt/lyrs=m&x={x}&y={y}&z={z}` (subdomains `mt0~mt3`)
- 폰트: Noto Sans KR
- 상태 저장: `localStorage` (체크리스트, 선택지, 환율 캐시) — 서버 불필요
- 실시간 데이터 API (**API 키 불필요 · CORS 허용**된 것만 쓸 것):
  - 날씨 예보 — `https://api.open-meteo.com/v1/forecast` (다중 좌표 지원, 약 16일)
  - 환율 — `https://open.er-api.com/v6/latest/EUR` (일 단위 갱신) → 실패 시 `https://api.frankfurter.dev/v1/latest` (ECB, 평일 고시)
  - ⚠️ `api.frankfurter.app`은 301 리다이렉트됨 — `.dev`를 쓸 것
- 로컬 확인: 저장소 루트의 `server.py` (`python server.py` 후 브라우저)

## 페이지 구조

```
<header>  여행 제목 · 기간 · "검증 기준일" 표기
<nav>     sticky 상단 칩 네비: [개요·예약] [패키지 비교] [D1 날짜(요일) 도시] ... [D7]
<main>
  ├─ 개요 탭: (있으면) 🚨 현지 상황 경보 배너 — 최상단
  │           전체 지도(도시 핀+이동 폴리라인) + KML 다운로드 버튼
  │           항공/기차/숙소 확정 카드 · 예약 우선순위 체크리스트(긴급도 색상+예약 버튼)
  │           교통권 전략 표 · 계절 팁 (일몰/더위/치안)
  ├─ 비교 탭: 여행사 패키지 vs 우리 일정 표 + 후기 분석 반영 문구
  ├─ 쇼핑 탭 (JS 렌더링): 도시별 쇼핑 창·필수템·도시 고유 경험·택스리펀 (트랙 E 산출물이 있을 때)
  └─ 날짜별 탭 (JS 렌더링): 아래 데이터 모델에서 자동 생성
                헤더 우측에 [실시간 날씨 배지] [일몰 배지]
                🎧 오늘의 브리핑(기본 펼침) → 지도 → 일정 카드(안에 🎧 가이드 해설 접기/펴기)
<div>     🎧 가이드 낭독 플레이어 바 (fixed 하단, 재생 중에만 올라옴)
<div>     🧮 플로팅 환율 계산기 (fixed, 모든 탭 공통)
<script>  DAYS 데이터 → 렌더링 → 지도 lazy init → 날씨 fetch → 오늘 날짜 탭 자동 오픈
```

## 핵심 데이터 모델 (JS)

일정은 HTML로 직접 쓰지 말고 **`DAYS` 배열 → 렌더 함수** 패턴으로 생성한다. 지도 핀·타임라인·길찾기가 한 소스에서 나와 불일치가 원천 차단된다.

```js
const DAYS = [{
  id:'d1', date:'8/8', dow:'토', city:'프라하', flag:'🇨🇿', color:'amber',
  iso:'2026-08-08',                           // 날씨 조회 키 (YYYY-MM-DD)
  wx:[50.0847,14.4158], cur:'CZK',            // 그날 머무는 도시의 좌표 / 통화
  title:'하루 컨셉', sunset:'20:35',           // 일몰시각 = 야경 일정의 근거
  note:'요일 주의사항 (일요일 미사, 월요일 휴관 등)',
  brief:'오늘의 동선·지역 브리핑 (가이드 말투)',  // 🎧 낭독 대상
  stops:[{
    t:'13:00', icon:'🏰', title:'프라하성',
    coord:[50.0903,14.4005],                    // 지도 핀 + 길찾기의 소스
    g:'Prague Castle',                          // 구글맵 검색 쿼리
    hl:true, badge:'예약 필수',                  // 하이라이트/배지
    move:{mode:'transit', label:'22번 트램 15분'}, // 이전 stop→현재 이동수단
    desc:'가격·팁·주의 (후기 근거 포함)',
    links:[{k:'book', label:'🎟️ 공식 예매', url:'...'},
           {k:'review', label:'⭐ 후기', url:'...'}],
    narr:{                                      // 🎧 가이드 해설 (없으면 생략)
      lead:'한 문장 훅 — 접힌 상태에서도 보이는 미리보기',
      body:'왜 이곳인가 · 연도 · 사건 · 인물 (가이드 말투)',
      see:['놓치지 마세요 항목'],
      spots:[{ n:'세부 명소', d:'한 줄 설명',
               img:'https://upload.wikimedia.org/…/330px-….jpg',   // API가 준 URL 그대로
               w:'https://ko.wikipedia.org/wiki/…' }]              // 사진·설명의 출처
    }
  }],
  alts:[{tag:'예정 코스', title:'…', desc:'…'}]  // 선택지 카드 (클릭 저장)
}];
```

## 자동 생성 규칙

- **길찾기 버튼**: 연속된 두 stop의 좌표로 자동 생성 —
  `https://www.google.com/maps/dir/?api=1&origin={lat},{lng}&destination={lat},{lng}&travelmode={walking|transit|driving}`
- **스팟 지도 링크**: `https://www.google.com/maps/search/?api=1&query={encodeURIComponent(g)}`
- **일자별 지도**: 번호 원형 마커(`L.divIcon`) + 순서 폴리라인 + `fitBounds`. 같은 좌표 연속 중복은 폴리라인에서 생략
- **지도 초기화는 lazy**: 탭 최초 표시 때 `initDayMap()`, 재표시 때 `invalidateSize()` (숨긴 div에 초기화하면 깨짐 — 반드시 이 패턴)
- **선택지 카드**: 클릭 → `.selected` 토글 → `localStorage`에 저장. 체크리스트도 동일
- **인쇄 CSS**: `@media print`에서 nav 숨기고 전 탭 펼치고 지도 숨김
- **오늘 날짜 탭 자동 오픈**: `DOMContentLoaded`에서 기기의 오늘을 `DAYS[].iso`와 맞춰 그 탭을 열고 칩에 `📍 오늘`을 붙인다.
  여행 기간 밖이면 개요 탭. **`toISOString()`을 쓰지 말 것** — UTC로 변환되어 한국 새벽에 하루 밀린다:
  ```js
  const t = new Date();
  const iso = `${t.getFullYear()}-${String(t.getMonth()+1).padStart(2,'0')}-${String(t.getDate()).padStart(2,'0')}`;
  ```

## 🛍️ 쇼핑·기념품 탭 (트랙 E 산출물이 있을 때)

리서치 트랙 E 결과는 **`SHOP` 배열 하나 → 렌더 함수** 로 붙인다. `DAYS`와 같은 패턴이라 새 구조를 만들 필요가 없다.

```js
const SHOP = [{
  city:'프라하', flag:'🇨🇿', color:'amber',        // color는 기존 COLORS 맵의 키를 그대로 재사용
  window:'8/8 17:30~19:30 · 8/10 09:00~11:30',    // ⭐ 실질 쇼핑 가능 시간
  windowNote:'8/10 12:37 railjet이 데드라인',       // ⭐ 그 창이 좁은 이유(하드 데드라인)
  vat:'2,000 CZK 초과', vatUrl:'https://…',        // 정부기관 소스 링크
  items:[{
    n:'마누팍투라 보헤미안 맥주 화장품', tag:'1순위',  // tag: 1순위/가성비/고가/주의
    hl:true, why:'여기서만 사는 이유 한 줄',
    where:'Melantrichova 17 · 매일 10:00~20:00',   // 브랜드 공식 페이지 기준 운영시간
    g:'Manufaktura Prague Melantrichova',          // 구글맵 검색 쿼리 → spotUrl()
    price:'250~600 CZK (약 1.7만~4.1만원)',         // 현지통화 + 원화 병기
    tip:'우리 일정의 어느 stop에 붙는가',            // ⭐ 이게 없으면 그냥 위키 문서다
    links:[{label:'⭐ 후기', url:'https://m.blog.naver.com/…'}]
  }],
  musts:[{ n:'존 레논 벽', hl:true, d:'…', g:'…', links:[…] }]  // 도시 고유 경험
}];
```

- 렌더 블록은 **`spotUrl()`·`COLORS` 등 공용 유틸이 정의된 뒤**에 둔다 (TDZ 주의 — 아래 "검증 & 마무리" ②)
- 매장은 `coord`가 아니라 **`g`(구글맵 검색 쿼리)만** 준다. 지도 마커가 아니므로 `travel_pins.kml` 동기화 의무가 생기지 않는다
- 탭 등록은 `TABS` 배열에 `{id:'shop', label:'🛍️ 쇼핑·기념품'}` 한 줄. 날짜 탭 **앞**에 둔다
- 탭 최상단에 **도시별 쇼핑 창 요약 카드**를 두고, 시간이 0인 날은 `⚠️`로 명시한다 (출국일이 대개 여기 해당)
- 맨 아래에 **택스리펀 카드**: 국가별 최소 기준액 + `위탁수하물 → 출발지 공항 / 기내수하물 → 마지막 EU 출국 공항` 도장 위치 표
- 태그 색은 작은 맵 하나로 처리: `const TAGC = {'1순위':'bg-red-100 text-red-700', '가성비':'bg-green-100 text-green-700', '고가':'bg-purple-100 text-purple-700', '주의':'bg-amber-100 text-amber-800'}`

## 🎧 가이드 해설 + 오디오 낭독

자유여행이 패키지에 유일하게 지는 게 **가이드 해설**이다. 그 부분만 계획서 안에 넣는다.
해설은 `DAYS[].brief`(날짜)와 `DAYS[].stops[].narr`(장소)에 넣고 — **별도 `GUIDE` 맵을 만들지 말 것.**
날짜·제목을 키로 잇는 별도 맵은 stop 제목이 바뀌는 순간 조용히 해설이 사라진다.

### UI — 접기/펴기는 `<details>`로

```
날짜 탭 헤더 아래  : <details open>  🎧 오늘의 브리핑   [🔊 듣기] [▶ 이 날 전체 (n)]
각 일정 카드 안    : <details>       🎧 가이드 해설 — {lead 미리보기…}  [🔊 듣기 (n)]
                      "lead" → body → 👀 놓치지 마세요 → 세부 명소 사진 카드(가로 스크롤, 각 카드에 🔊)
화면 하단(재생 중) : 🎧 제목 · n/총 · ⏮ ⏯ ⏭ · 속도 · ✕
```

- 라이브러리 없이 접근성·키보드 조작이 공짜로 따라온다. `summary::-webkit-details-marker{display:none}` + 직접 만든 `▶` 캐럿을 `[open]`에서 90° 회전
- **날짜 브리핑은 기본 펼침, 장소 해설은 기본 접힘** — 주 용도는 일정 확인이므로 해설이 타임라인을 밀어내면 안 된다
- **해설 전용 탭을 새로 만들지 말 것.** 같은 내용을 두 벌 렌더해 단일 소스가 깨지고, 재생 하이라이트 대상도 둘이 된다
- ⚠️ **접힌 `<details>`는 인쇄되지 않는다** → `beforeprint`에서 전부 펴고 `afterprint`에서 되돌린다
- 하단 플레이어 바와 플로팅 환율 계산기가 겹친다 → `body.tts-on #fxWidget{bottom:5rem}`

### ⚠️ 낭독 단위를 "장소당 하나"로 만들지 말 것

해설의 밀도는 장소마다 다르다. 스톱 하나 = 낭독 하나로 묶으면 **세부 명소가 7개인 성은 800자를 통째로 들어야 하고 한 명소만 골라 들을 수 없다.**
**쪼갤 수 있는 만큼 쪼개고 고르는 건 듣는 사람에게 맡긴다.** 해설이 필요 없는 스톱은 아예 비워 둔다(전 스톱에 억지로 채우지 말 것).

| 단위 | 버튼 위치 | 큐 |
|---|---|---|
| 하루 전체 | 브리핑 헤더 `▶ 이 날 전체 (n)` | 그날 모든 항목 |
| 장소 + 그 안의 세부 명소 | 해설 헤더 `🔊 듣기 (n)` | 장소 1 + 세부 명소 n |
| 세부 명소 낱개 | 카드 이미지 우상단 `🔊` | 그 명소 1개 |

- 키는 `g-{day}-{i}` / `g-{day}-{i}-s{j}` 로 두면 **접두사 필터 하나로 "이 장소 이어듣기" 큐**가 나온다 (`key===k || key.startsWith(k+'-s')`)
- 세부 명소를 별도 항목으로 뺐으면 **장소 해설 본문에서 그 텍스트를 제거**할 것 — 안 그러면 같은 내용을 두 번 읽는다
- 세부 명소 카드는 위키백과 `<a>`다 → **링크 안에 버튼을 넣지 말고** 카드를 `<div>`로 감싸 버튼을 형제로 두고 이미지 위에 겹친다(22×22)
- 하이라이트할 때 세부 명소는 접힌 해설 안에 있다 → `el.closest('details.g-acc').open = true` 후 `scrollIntoView({block:'center', inline:'center'})`
- 재생 버튼에 하이라이트용 클래스(`g-play`)를 **실제로 붙였는지 확인**할 것. CSS만 쓰고 클래스를 안 붙여 재생 표시가 안 되는 사고가 있었다
- 화살표·가운뎃점은 음성으로 읽히지 않아 문장이 뭉개진다 → 낭독 텍스트에서만 쉼표로 치환(`→ · ~` → `, `), 치환 후 남는 `" ,"` `",,"`도 정리

### 세부 명소 사진·링크 — 위키피디아 API로만

"지역만이 아니라 그 안의 장소들"까지 보여주려면 사진이 필요하다. **URL을 추측해 만들지 말고** API로 존재를 확인한다:

```bash
# 한 번에 20개까지. ko 문서가 있으면 한국어로 링크한다
curl -s -A "TravelPlanBuilder/1.0 (personal trip page)" \
 "https://en.wikipedia.org/w/api.php?action=query&format=json&formatversion=2\
&titles=Prague%20Castle|St.%20Vitus%20Cathedral&prop=pageimages|langlinks\
&piprop=thumbnail&pithumbsize=320&pilimit=50&lllang=ko&lllimit=50&redirects=1"
```

- **`pithumbsize`로 받은 URL을 그대로 써라.** `upload.wikimedia.org`는 임의 폭을 직접 요청하면 **HTTP 400**이다.
  실제로 겪은 일: API가 준 960px URL을 손으로 `320px-`로 바꿨더니 **64개 중 59개가 400**이 됐다.
  해결은 API에 `pithumbsize=320`으로 **다시 물어보는 것**(응답은 330px). API 호출이 서버에 그 크기를 생성시켜서 그 뒤 직접 GET이 200이 된다
- 썸네일 URL의 `?utm_source=…` 쿼리는 **잘라낸다** (`img.split('?')[0]`)
- 파일 크기를 반드시 확인: 960px로 두면 클림트 '키스' 405KB, 인물 초상 1.4MB. **로밍 데이터로 볼 페이지다.** 330px면 카드당 평균 40KB
- 이미지는 **다운로드하지 말고 핫링크** — "단일 HTML + CDN만" 성질을 유지한다. `loading="lazy"` + `onerror="this.style.display='none'"`
- 카드는 **위키백과 문서로 링크**해 출처 표기와 "더 읽기"를 동시에 해결한다
- 제목은 자주 틀린다(`Wiener Schnitzel`✗ → `Wiener schnitzel`✓, `Holy Right`✗ → `Holy Dexter`✓). `missing`이 오면 `list=search&srsearch=`로 제목을 먼저 해석한 뒤 다시 조회한다
- 429가 뜨면 제목을 20개씩 묶고 배치 사이에 `sleep`을 넣는다
- **삽입 스크립트에서 이미지 없는 항목은 `sys.exit`으로 실패시켜라.** 허구 URL이 계획서에 들어가는 것보다 스크립트가 죽는 게 낫다

### 오디오 — Web Speech API (파일 생성 없음)

`speechSynthesis`를 쓰면 음성 파일·CDN·서버 없이 낭독이 된다. 다만 함정이 많다:

| 함정 | 대응 |
|---|---|
| 크롬이 긴 문장을 중간에 끊는다 | **문장 단위 140자 이하로 분할**해 이어 읽힌다 (`text.match(/[^.!?]+[.!?]*\s*/g)`) |
| 데스크톱 크롬이 장시간 낭독 중 멈춘다 | 9초마다 `pause()`+`resume()` keepalive. **모바일에서는 오히려 튀므로 UA로 제외** |
| `cancel()`이 `onend`를 발화시켜 다음 항목으로 튄다 | **세대 토큰**(`ttsGen++`)으로 무효 콜백을 버린다 — 이거 없으면 정지 버튼이 "다음 곡"이 된다 |
| `getVoices()`가 최초엔 빈 배열 | `voiceschanged` 이벤트 + **재생 직전 다시 고르기** |
| 한국어 음성이 없는 기기 | 조용히 큐를 끝까지 흘려보내지 말고 **안내 후 중단** (리눅스 데스크톱에서 실제로 발생) |
| 재생 중 `rate` 변경 불가 | 속도 버튼은 **현재 항목을 처음부터 다시 읽는다**. 값은 `localStorage` 저장 |
| 페이지를 떠나도 계속 읽는다 | `beforeunload` → `cancel()` |
| 안 보이는 탭의 카드를 계속 읽는다 | `showTab()` 진입 시 재생 중 항목의 날짜와 다르면 `ttsStop()` |

- 낭독 텍스트는 화면과 같은 소스에서 만든다 — 장소 항목은 `title + lead + body + see`, 세부 명소 항목은 `n + d` (spots는 별도 항목이므로 장소 본문에 넣지 않는다)
- 재생 중 항목은 **자동으로 펼치고 화면 가운데로 스크롤**하며, 버튼과 카드에 `.playing`을 준다
- 미지원 브라우저는 버튼을 숨기지 말고 눌렀을 때 "화면으로 읽으면 된다"고 안내한다

### 해설 콘텐츠 작성 규칙

- **연도·사건·인물**을 넣어라. "아름다운 성당입니다"는 해설이 아니다
- 각 세부 명소 카드에 **위키백과 링크를 달아 그 자체가 출처**가 되게 하고, 본문 수치는 그 문서에서 확인되는 범위로만 쓴다
- **전설은 전설이라고 써라.** (카를교 회문 착공시각 1357/9/7 5:31 → 기록이 아니라 후대 전설)
- **자료가 갈리는 수치는 아예 빼라.** (무지크페라인 여상주 개수 58 vs 64 → 숫자 없이 음향 효과만)
- 공식 사이트가 크롤러에 403이면(예: hrad.cz) **그 주장(기네스 최대 성 등)은 쓰지 말고** 확인 가능한 서술로 대체한다
- 널리 퍼진 오해는 **바로잡는 것 자체가 콘텐츠**다 (트르델니크=체코 전통 ✗, 세체니 사자상 혀 없음 ✗)
- 검증 기록은 `research/NN_가이드해설_*.md`에 남긴다: 이미지·링크 HTTP 200 결과, 전설/사실 구분 표, 뺀 수치와 그 이유

## 날짜 칩 네비게이션 — 실제로 밟은 함정 2개

계획서는 **모바일로 현지에서** 보고 **PC로 집에서** 편집하는 문서다. 둘 다 확인할 것.

### ① 터치기기 sticky hover가 활성 칩을 지운다 🐞

Tailwind의 `hover:bg-gray-100`은 생성 CSS에서 `bg-indigo-600`보다 **뒤에** 나온다. 터치기기는 탭한 뒤 `:hover`가 남으므로(sticky hover) 활성 칩이 회색 배경으로 덮이고 `text-white`와 겹쳐 **글자가 안 보인다.**

```css
.chip { background:#fff; color:#4b5563; -webkit-tap-highlight-color: transparent; }
.chip.on { background:#4f46e5 !important; color:#fff !important; }   /* 활성은 !important로 고정 */
@media (hover:hover) and (pointer:fine) {                            /* 진짜 마우스에서만 */
    .chip:not(.on):hover { background:#f3f4f6; }                     /* 비활성 칩에만 */
}
```

활성 상태는 유틸리티 클래스 토글이 아니라 **전용 클래스 하나(`.on`)** 로 관리한다.

### ② PC에서 가로 스크롤이 마우스로 안 된다 🐞

`overflow-x-auto` + `scrollbar-hide`는 모바일에선 자연스럽지만, **마우스에는 가로 스크롤 수단이 없다.** 휠은 세로로만 돌고 스크롤바는 숨겨져 있다. 네 가지를 모두 넣는다:

1. **휠 → 가로 변환**: `wheel` 리스너에서 `|deltaY| > |deltaX|`일 때만 `preventDefault()` 후 `scrollLeft += deltaY` (트랙패드 가로 제스처는 브라우저에 양보). `{passive:false}` 필수
2. **좌우 화살표 버튼**: `@media (hover:none)`으로 터치기기에선 숨기고, 스크롤 양끝에서 자동으로 감춘다
3. **드래그 스크롤**: `mousedown/mousemove/mouseup`. 이동량이 임계값(4px)을 넘었으면 capture 단계 `click`에서 `stopPropagation()` 해 **드래그가 탭 전환으로 오인되지 않게** 한다
4. **활성 칩 자동 가운데 정렬**: `scrollIntoView`는 페이지를 세로로 움직일 수 있으므로 쓰지 말고
   `navEl.scrollTo({left: chip.offsetLeft - (navEl.clientWidth - chip.offsetWidth)/2, behavior:'smooth'})` 로 직접 계산

## 실시간 위젯 (필수 2종)

정적 HTML이지만 **키 없는 공개 API 2개**로 "살아 있는" 정보를 붙인다. 실패해도 계획서 본체는 멀쩡해야 하므로 **항상 폴백을 둔다**.

### ① 날짜별 실시간 날씨 배지

- 각 날짜 탭 헤더의 일몰 배지 옆에 `<span id="wx-${day.id}">` 자리를 만들고, `DOMContentLoaded`에서 한 번 채운다
- `DAYS`의 좌표를 **중복 제거해 한 번의 요청**으로 처리: `?latitude=a,b,c&longitude=x,y,z` (다중 좌표 시 응답이 배열) + `daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max&timezone=auto&forecast_days=16`
- `day.iso`를 `daily.time` 배열에서 `indexOf`로 찾아 매칭 (예보 범위 밖이면 `-1` → "예보 없음" 표기)
- WMO weather_code → 이모지 매핑, **최고기온 33°C 이상이면 빨강 + 🥵** 로 폭염 경고
- `title` 속성에 상세 예보 + 조회 시각을 넣어 근거를 남긴다
- **한 번만 불러오고 끝내지 말 것.** 계획서는 브라우저 탭에 며칠씩 열어두는 문서다:
  - `setInterval` 30분 주기 자동 재조회
  - `visibilitychange`(탭 복귀) · `online`(네트워크 복구) 이벤트에서도 재조회
  - 배지 클릭 = 즉시 수동 새로고침
  - `localStorage` 캐시 — 재방문 시 즉시 표시하고, 신선하면(TTL 이내) 요청 자체를 생략
  - **갱신 실패 시 화면을 비우지 말고 직전 값을 유지**하고 `⚠️` + "N시간 전 조회"로 표시. 데이터 없음과 갱신 실패는 다른 상태다

### ② 캘린더 내보내기 — 구글 캘린더 링크 + 알람 .ics

계획서는 "읽는 문서"에서 끝나면 안 되고 **알람이 울려야** 놓치지 않는다.

- **구글 캘린더 링크**(개별 일정용) — 서버 없이 URL만으로 제목·시간·장소·설명이 자동 입력된다:
  `https://calendar.google.com/calendar/render?action=TEMPLATE&text=…&dates=YYYYMMDDTHHMMSSZ/…&details=…&location=…`
  ⚠️ **이 방식으로는 알람을 지정할 수 없다.** 알람이 필요하면 아래 .ics를 쓴다.
- **.ics 생성**(알람용) — `Blob` + `URL.createObjectURL`로 다운로드. 아이폰·구글 캘린더·아웃룩 공통.
  - **시간대는 전부 UTC(`Z`)로 변환해 넣는다.** `TZID`는 `VTIMEZONE` 정의를 요구하고 클라이언트별 해석이 갈린다.
    여행지·한국의 UTC 오프셋을 상수로 두고(`{eu:2, kr:9}` = 2026년 8월) `Date.UTC(y,m-1,d,hh-off,mi)`로 계산
  - `BEGIN:VALARM` / `TRIGGER:-PT60M` / `ACTION:DISPLAY` / `DESCRIPTION` / `END:VALARM`
  - **알람 강도는 항목 성격에서 자동 도출**: 예약 확정(`badge`) → 하루 전 + 1시간 전, 하이라이트(`hl`) → 30분 전, 나머지 없음
  - 줄바꿈은 **CRLF**, 한 줄 **75옥텟 제한**. 한국어는 멀티바이트라 **UTF-8 경계를 지키며 접어야** 한다
    (`(byte & 0xC0) === 0x80`이면 연속 바이트이므로 그 앞에서 자를 것). 접힌 줄은 앞에 공백 한 칸
  - `DESCRIPTION`에는 HTML을 그대로 넣지 말고 `<br>`→개행 변환 후 태그 제거
- **항공권 온라인 체크인은 타임라인에 없지만 가장 중요한 알람이다.** 항공사별 오픈 시각을 확인해
  별도 `ALERTS` 배열로 넣는다(출발지 시간대 주의 — 출국편은 한국시간, 귀국편은 현지시간).
- 버튼 배치: 개요 탭에 `전체 여정 .ics` / `놓치면 안 되는 것만 .ics`, 날짜 탭 헤더에 `이 날 일정 .ics`, 각 stop에 `📅 캘린더`

### ③ 플로팅 환율 계산기 (모든 탭 공통)

- `fixed bottom-5 right-5` + `no-print`, 🧮 버튼 → 패널 토글
- **현재 탭의 도시 통화로 자동 전환**: `showTab()`에서 `syncFxToTab(id)` 호출 → `DAYS.find(d=>d.id===id).cur`로 통화 세팅 + "8/12(수) 부다페스트 기준" 힌트 표시
- 환율은 EUR 기준가를 받아 KRW 환산율을 도출: `KRW/CZK`, `KRW/HUF`. 소스를 **배열로 두고 순차 폴백** → 전부 실패 시 하드코딩 상수(조사일 명시)
- `localStorage`에 **6시간 TTL 캐시** — 재방문·오프라인 대응
- 자주 쓰는 금액(교통권·입장권 실제 가격) 단축 버튼을 통화별로 제공
- 출처·기준일·"실제 결제는 카드사 환율"을 패널 하단에 항상 표기

> 위젯이 생기면 본문의 원화 병기는 **조사일 환율 기준 참고값**임을 명시하고, 계산기로 실시간 확인하라고 안내한다. 본문 원화가 실환율과 크게 벌어졌으면 갱신할 것.

## 콘텐츠 작성 규칙

- 각 stop의 `desc`에 리서치 근거를 녹인다: 가격(현지통화+원화), 예약 사이트(공식만, 리셀러 경고), 혼잡 회피 시간대, 후기 한 줄
- 야경 일정은 일몰 시각 기준 "블루아워" 시간대를 명시
- 이동일은 역 이름을 정확히 (예: "빈 서역 — 중앙역 아님 주의!")
- 체크리스트는 긴급도순: `지금 즉시(빨강) → N주 내 → 출발 전`
- **날짜별 예약가능 확인된 마이리얼트립 투어는 해당 날짜의 stop 또는 alts 카드로 임베드**한다(상품명·평점·시작가·예약 URL·`getTnaOptions`로 확인한 날짜 표기). 동선/시간이 겹치거나 예약 불가면 계획서에 넣지 말고 그 사실을 research에 남긴다.
- 해외 여행은 **가격에 현지통화+원화를 병기**하고, 상단이나 해당 항목에 **환율 가정(예: 100엔≈930원)과 "결제화면 기준"** 을 명시한다.
- KML 파일(`travel_pins.kml`)을 일정과 동기화: 폴더=도시, 핀 설명에 날짜/팁 포함
- **KML은 파일만 주면 못 쓴다 — 가져오는 방법을 계획서 안에 적어라.** 구글맵 *앱*은 KML 직접 열기를 지원하지 않는다:
  브라우저 `google.com/mymaps` → 새 지도 → 레이어 추가 → 가져오기 → 휴대폰에서 **같은 계정**으로 구글맵 앱 → 저장됨 → 지도.
  제한(KML 5MB·2,000행)과 **My Maps는 오프라인에서 안 보인다**(오프라인 지도 별도 저장)는 점까지 함께 안내한다

## 검증 & 마무리

1. `<script>` 블록을 추출해 `node --check`로 문법 검증 (시작/끝 태그 줄은 제외해야 함)
   ```bash
   sed -n '/^<script>$/,/^<\/script>$/{//!p}' index.html > /tmp/t.js && node --check /tmp/t.js
   ```
2. **실제 브라우저에서 렌더 검증** — `node --check`는 **TDZ(Temporal Dead Zone)를 못 잡는다.**
   렌더 코드가 `const`/`화살표 함수`보다 위에 있으면 "Cannot access 'X' before initialization"으로 페이지가 조용히 깨진다
   (`function` 선언은 호이스팅되어 멀쩡해 보이므로 더 헷갈린다). **새 유틸 블록은 항상 렌더링 코드보다 위에 배치할 것.**
   `python server.py` 후:
   ```bash
   # 비동기 fetch까지 기다렸다가 DOM 덤프
   google-chrome --headless=new --disable-gpu --virtual-time-budget=15000 \
     --dump-dom "http://localhost:8999/{여행폴더}/index.html" | grep -o 'id="wx-d[0-9]"[^>]*>[^<]*'
   ```
   실시간 위젯·탭 전환처럼 상호작용이 필요하면 `--remote-debugging-port`로 CDP에 붙어
   `Runtime.evaluate`로 함수를 직접 호출하고 `Runtime.exceptionThrown`을 수집해 **런타임 에러 0건**을 확인한다.
   - **모바일도 반드시 확인**: `Emulation.setDeviceMetricsOverride`(390px) + `Emulation.setTouchEmulationEnabled`로
     터치 환경을 재현해 sticky hover·터치 타깃 문제를 잡는다
   - `Input.dispatchMouseEvent`로 좌표를 찍을 땐 **`getBoundingClientRect()`로 실제 위치를 먼저 구할 것.**
     sticky 요소는 화면 상단에 있다고 가정하면 헤더를 때려 "기능이 안 된다"는 오진이 난다
   - 색 대비는 눈이 아니라 `getComputedStyle`로 검증한다 (`backgroundColor` / `color` 실제 값 비교)
   - **헤드리스 브라우저를 못 쓰는 환경이면 DOM 스텁 위에서 `<script>`를 통째로 `eval`해라.** `document`·`localStorage`·`L`(Leaflet)·`speechSynthesis`를
     프록시 객체로 흉내내고 `innerHTML` 대입을 가로채면 **TDZ·참조 오류를 잡고 렌더 결과 HTML까지 검사**할 수 있다
     (예: `narr` 아코디언 개수, `.g-spot` 카드 개수, `upload.wikimedia.org` 아닌 `src` 개수를 세어 0인지 확인)
3. **외부 이미지·링크는 전량 HTTP 200을 확인한다** — `grep -o "img:'[^']*'"`로 뽑아 `curl -o /dev/null -w "%{http_code} %{size_download}"`로 돌리고,
   **다운로드 용량 합계도 함께 본다**(로밍 데이터). 브라우저에서도 `naturalWidth===0`인 이미지가 0개인지 확인
4. **⛳ 정합성 점검 — 타임라인 ↔ 지도 핀 ↔ KML ↔ research 4곳을 값으로 대조한다** (눈으로 보지 말고 스크립트로)
   - **KML을 XML 파서에 넣어본다.** 이름에 `&`가 들어가면 raw `&`가 남아 **구글맵 가져오기가 통째로 실패**한다 → `&amp;`로 이스케이프
     (실제 사례: `구시가지 광장 & 천문시계` 등 4건이 오랫동안 파싱 불가 상태였다)
     ```bash
     python3 -c "import xml.etree.ElementTree as ET; ET.parse('travel_pins.kml'); print('OK')"
     ```
   - **이름이 같은 장소가 두 파일에서 다른 좌표를 갖는지** — 좌표 집합을 그냥 diff하면 안 된다.
     이동 stop(`프라하로 출발`)이나 대안 핀은 원래 1:1이 아니므로 **이름으로 짝지어 좌표만 비교**한다
   - **유령 핀** — KML에만 있고 계획서 어디에도 언급이 없는 핀. 일정이 재편되면 핀만 남는다
     (실제 사례: 투어 확정으로 D2가 바뀌자 `페트르진 전망대`·`(대안) 비셰흐라드` 핀이 잔재로 남았다 → 삭제)
   - 확정 정보(항공/기차/숙소)가 페이지 내 모든 위치에서 일치하는지 grep으로 확인
   - `research/README.md`의 결론과 계획서 본문이 어긋나지 않는지 (운행중단·소등 같은 리스크가 계획서에 반영됐는지)
5. 본문 원화 병기가 현재 실환율과 크게 어긋나지 않는지 확인 (계산기 API로 대조)
6. `AGENTS.md` 규칙에 따라 `git add . && git commit -m "의미 있는 메시지"`

## 완료 기준

- 단일 HTML로 열리고, 날짜 칩으로 하루씩 넘겨볼 수 있다
- 모든 연속 일정 구간에 길찾기 버튼이 있다
- 일자별 지도 번호와 타임라인 번호가 일치한다
- 확정 정보가 원본과 1글자도 다르지 않다
- 예약 체크리스트가 **오늘 날짜 기준** 긴급도로 정렬되고, 헤더의 "오늘 = D-N" 표기도 갱신되어 있다
- 날짜별 날씨 배지가 실제로 채워지고, 환율 계산기가 탭 전환에 따라 통화를 바꾼다
- **모바일 폭(390px)에서 활성 날짜 칩의 글자가 보이고, PC에서 마우스만으로 날짜 칩을 끝까지 넘길 수 있다**
- **.ics를 받아 캘린더에 넣으면 예약 확정 항목과 항공 체크인 알람이 울린다** (`BEGIN:VALARM` 개수와 시각을 실제로 확인)
- KML을 구글맵에 넣는 방법이 계획서 안에 적혀 있고, **KML이 XML로 파싱되며 유령 핀이 0개다** (⛳ 정합성 점검 통과)
- (쇼핑 탭이 있으면) 도시별 쇼핑 창과 택스리펀 세관 도장 위치가 적혀 있고, 후기 링크가 전부 실접속 검증된 것이다
- **여행 기간 중에 열면 오늘 날짜 탭이 자동으로 열리고 그 칩에 `📍 오늘`이 붙는다** (기간 밖이면 개요 탭)
- (가이드 해설이 있으면) 날짜·장소별로 접었다 펼 수 있고, 세부 명소 사진·링크가 **전량 HTTP 200**이며, 낭독이 끊기지 않고 다음 항목으로 이어진다
- (가이드 해설이 있으면) **하루 전체 / 이 장소 / 세부 명소 낱개** 3단위로 골라 들을 수 있고, ⏭로 건너뛸 수 있다 (장소당 1개로 묶여 있지 않다)
- (가이드 해설이 있으면) 전설과 사실이 구분돼 있고, 자료가 갈리는 수치는 빠져 있다 (`research/`에 그 판단 근거가 남아 있다)
- 브라우저 콘솔에 런타임 에러가 없다
