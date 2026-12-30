# 약국 소스 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**상태:** Task 1~8은 2026-12-31에 인라인으로 실행을 마쳤다. 실행 중 바뀐 결정: Long Châu·발키리 수집은 카테고리 크롤·랭킹 대신 "페어 query별 검색(서버 렌더링)"으로 갔다(Long Châu의 "Xem thêm"는 XHR이라 `?page=`가 무시되고, 발키리 검색은 `/search?term=`이 서버 렌더링이다). Long Châu는 처방약(ED 제네릭·Differin) 가격을 공개하지 않아 그 페어의 VN 가격은 NULL이다. 웹은 `mise run test-web`(Node 스모크)으로 검증한다. 아래 Task 본문은 작성 시점의 계획이며 실제 구현과 다른 곳은 커밋 메시지를 따른다.

**Goal:** 한국 약국 두 소스(발키리·하나약국)와 베트남 Long Châu의 큐레이션 페어 15쌍(ED약 5종 + 영상 피부과템 10개)을 1:1로 수집해 SQLite와 D1에 저장하고, 웹 약국 탭에서 가격 비교·사기 좋은 등급·단량 가격을 나란히 보여준다.

**Architecture:** `src/duoc_hoi/pharmacy/pairs.py`가 큐레이션 페어 테이블과 이름 매칭을, `scrape.py`가 세 소스 수집(데카트론의 `BrowserFetcher` 재사용)·페어링·저장을, `sync.py`가 D1 반영을 맡는다. 웹은 Pages Function에 약국 탭을 추가해 `pharmacy_compare` view를 읽는다.

**Tech Stack:** Python 3.14, 표준 라이브러리(`sqlite3`, `html.parser`, `re`, `urllib`), `playwright>=1.40`(fetcher 재사용), pytest, uv, wrangler(D1), Node 24(웹 검증), Cloudflare Pages·D1.

**Spec:** `docs/superpowers/specs/2026-12-31-pharmacy-source-design.md`

## 목차

- [Global Constraints](#global-constraints)
- [Review Focus](#review-focus)
- [Task 1: pairs.py — 페어 테이블과 이름 매칭](#task-1-pairspy--페어-테이블과-이름-매칭)
- [Task 2: scrape.py — 스키마·저장·비교 view](#task-2-scrapypy--스키마저장비교-view)
- [Task 3: Long Châu 수집기](#task-3-long-châu-수집기)
- [Task 4: 발키리 수집기](#task-4-발키리-수집기)
- [Task 5: 하나약국 수집기](#task-5-하나약국-수집기)
- [Task 6: 수집 실행과 태스크](#task-6-수집-실행과-태스크)
- [Task 7: D1 동기화](#task-7-d1-동기화)
- [Task 8: 웹 약국 탭](#task-8-웹-약국-탭)

## Global Constraints

- 금액은 현지 통화(KRW·VND) 그대로 저장하고 환산은 view와 웹 응답 계층에서만 한다. 환율은 매 실행 시점 값을 가져오고 못 가져오면 수집을 시작하지 않는다. `fx_rate`는 일 단위 이력이고 조회는 `ORDER BY rate_date DESC LIMIT 1` 최신 행이다. 환산식은 데카트론 view와 같다: `vn_price * KRW / VND`.
- 사기 좋은 판정: 환산 베트남가가 한국가보다 10% 이상 싼 페어만. 등급은 싼 비율이 10%마다 1씩 올라가고 50% 이상은 5다. 한국 가격이 베트남 환산 가격의 10배를 넘는 페어는 데이터 오류로 뺀다.
- 한쪽만 있는 페어는 행으로 남기고 등급 없이 "한국에만 판매"/"베트남에만 판매"로 표시한다.
- 단량 가격은 양쪽 `amount`가 파싱되고 `amount_unit`이 같을 때만 계산한다. 등급은 항상 총가격 기준이다.
- 요청은 실제 Chrome 안에서만 보낸다(`duoc_hoi.decathlon.fetchers.BrowserFetcher` 재사용, `html()` 메서드, `with` 블록 안에서). 요청 사이 0.7~1.6초 무작위 지연, 429·5xx는 3·10·30초 뒤 최대 세 번 재시도, 그 밖의 오류는 중단한다.
- HTML 파싱은 표준 라이브러리만 쓴다. 새 의존성을 넣지 않는다.
- Test는 네트워크·브라우저 없이 통과해야 한다. `playwright`는 `main()` 안에서만 import한다.
- `data/`는 git에 없다. 실행은 `mise run pharmacy`, D1 반영은 `mise run push-pharmacy`이다.
- pytest는 `uv run pytest`(=`mise run test`)이고, 웹 JS는 Node 24로 별도 검증한다.
- 워킹트리에 catalog-i18n 작업분(`web/functions/index.js`·`web/style.css` 수정, `web/i18n.js` 신규, 미커밋)이 있다. Task 8은 그 위에 얹혀 작성한다. 커밋은 catalog-i18n 분과 섞이지 않게 Task 8 Step 6 기준으로 한다.
- 페어 시드는 15쌍(ED약 5 + 영상 10개템)이다. query는 가설이며 첫 수집 결과로 확정한다(Task 6에서 조정).

## Review Focus

spec이 암시하지만 어떤 task의 test도 직접 짚지 못하는 입력·실패 모드다.

- Long Châu 페이지네이션 파라미터가 미확인이라 첫 페이지만 받으면 "Xem thêm 41 sản phẩm" 카테고리가 통째로 빠진다. Task 3의 스파이크 단계와 2페이지 ScriptedFetcher test가 짚는다.
- 발키리 검색이 클라이언트 사이트라 상품 목록 발견 경로(sitemap 또는 랭킹 페이지)가 비면 수집이 빈 목록으로 끝난다. Task 4의 스파이크와 빈 목록 오류 test가 짚는다.
- 페어 이름 매칭이 0건이면 조용히 사라지고, 복수면 엉뚱한 상품이 묶인다. 0건은 `matched = 0` + 리포트, 복수는 완전일치 우선 후 첫 건 + 경고로 Task 1 test가 짚는다.
- unit 표기가 다양해서(`30g`, `Tuýp X 82g`, `Hộp 12 Cái`) amount 파싱이 실패하면 단량 가격이 NULL로 남고 총가격만 비교된다. Task 2의 `ParseAmountTest`가 짚는다.
- `BrowserFetcher.html()`은 지금 200이 아니면 무조건 `RuntimeError`라 429·5xx 재시도와 "중단해야 하는 오류"를 구분할 수 없다. Task 3에서 `PageError`(`status` 속성)를 추가하고 재시도 test가 짚는다.
- 하나약국 1+1 기획전에 정가·판매가 둘로 찍히면(300,000원 → 150,000원) 판매가를 잘못 읽는다. Task 5의 fixture test가 짚는다.

---

### Task 1: pairs.py — 페어 테이블과 이름 매칭

**Files:**

- Create: `src/duoc_hoi/pharmacy/__init__.py`, `src/duoc_hoi/pharmacy/pairs.py`
- Test: `tests/test_pharmacy_pairs.py`

**Interfaces:**

- Produces: `PairSide(query: str | None = None, url: str | None = None)`, `Pair(pair_id: str, category: str, note: str | None, kr: PairSide, vn: PairSide)` (frozen dataclass)
- Produces: `PAIRS: tuple[Pair, ...]` — 시드 15쌍 (아래 표)
- Produces: `normalize_name(name: str) -> str`
- Produces: `match_product(query: str, products: list[dict], report=lambda note: None) -> dict | None`
- Produces: `resolve_side(side: PairSide, products: list[dict], report=lambda note: None) -> dict | None`
- Product dict는 `pharmacy_product` 행이며 키: `source`, `external_id`, `name`, `brand`, `price`, `price_high`, `unit`, `amount`, `amount_unit`, `category`, `url`, `image_url`, `scraped_at`

시드 페어(query는 첫 수집으로 확정한다):

| pair_id | category | 한국 쪽 (source·query) | 베트남 쪽 (source·query) | note |
| :--- | :--- | :--- | :--- | :--- |
| `viagra` | ed | hanamedi·비아그라 | longchau·sildenafil | 브랜드약 대 제네릭, 성분 기준 비교 |
| `cialis` | ed | hanamedi·시알리스 | longchau·tadalafil | 브랜드약 대 제네릭, 성분 기준 비교 |
| `levitra` | ed | hanamedi·레비트라 | longchau·vardenafil | 브랜드약 대 제네릭, 성분 기준 비교 |
| `kamagra` | ed | hanamedi·카마그라 | longchau·sildenafil | 브랜드약 대 제네릭, 성분 기준 비교 |
| `priligy` | ed | hanamedi·프릴리지 | longchau·dapoxetine | 브랜드약 대 제네릭, VN 미판매 가능성 |
| `bepanthen-cream` | skin | barkiri·비판텐 연고 30g | longchau·bepanthen | 한국은 약국 최저가 |
| `bepanthen-sensidaily` | skin | barkiri·비판텐 센시데일리 | longchau·sensidaily | 한국은 약국 최저가 |
| `diphen-cream` | skin | barkiri·디페린크림 | longchau·diphen | 용량 차이(한국 15g 대 VN 30g) |
| `dermaforte` | skin | barkiri·더마포르테 | longchau·dermaforte | 한국은 약국 최저가 |
| `dermatics-ultra` | skin | barkiri·더마틱스울트라 | longchau·dermatics | 한국은 약국 최저가 |
| `hushicot` | skin | barkiri·후시코트 | longchau·hushicot | 한국 미판매 예상 |
| `viapin` | skin | barkiri·비아핀 | longchau·viapin | 용량 차이(한국 50g 대 VN 100g) |
| `voltaren-emulgel` | skin | barkiri·볼타렌 에멀겔 | longchau·voltaren | 한국은 약국 최저가 |
| `tigerbalm-white` | skin | barkiri·타이거밤 화이트 | longchau·tiger balm | 한국은 약국 최저가 |
| `canesten-cream` | skin | barkiri·카네스텐크림 | longchau·canesten | 한국은 약국 최저가 |

- [ ] **Step 1: 실패하는 테스트 작성** — `tests/test_pharmacy_pairs.py`:
  - `NormalizeNameTest.test_lowercases_and_strips_separators`: `normalize_name("Bepanthen 연고 30g") == "bepanthen연고30g"`, `normalize_name(" Voltaren-Emulgel ") == "voltarenemulgel"` (공백·기호 제거, 소문자).
  - `MatchProductTest.test_prefers_exact_match`: 상품 `["비판텐 연고 100g", "비판텐 연고 30g"]`에 query `"비판텐 연고 30g"`이면 30g 상품이 돌아온다.
  - `MatchProductTest.test_falls_back_to_substring`: query `"카네스텐"`이면 `"카네스텐크림 20g"` 상품이 돌아온다.
  - `MatchProductTest.test_reports_and_takes_first_when_ambiguous`: query `"볼타렌"`에 복수가 매칭되면 `report`에 경고가 적히고 첫 상품이 돌아온다.
  - `MatchProductTest.test_returns_none_when_no_match`: 매칭 0이면 `None`.
  - `ResolveSideTest.test_url_override_wins`: `PairSide(query="가", url="https://example.test/p97")`이면 query와 달리 url이 같은 상품이 돌아온다.
  - `PairsSeedTest.test_seed_shape`: `len(PAIRS) == 15`, `pair_id` 유일, `category`가 `{"ed", "skin"}` 안에 있고, 각 Pair의 양쪽이 query 또는 url 중 하나 이상을 가진다.
- [ ] **Step 2: 실패 확인** — Run: `uv run pytest tests/test_pharmacy_pairs.py -v`. Expected: `ModuleNotFoundError: No module named 'duoc_hoi.pharmacy'`
- [ ] **Step 3: `pairs.py` 구현** — `normalize_name`은 소문자로 바꾼 뒤 영숫자·한글만 남긴다. `match_product`은 정규화 완전일치 우선, 없으면 부분일치(query in name 또는 name in query), 복수면 `report("페어 매칭 모호: ...")` 후 첫 건. `resolve_side`는 `side.url`이면 url이 같은 상품, 없으면 `match_product(side.query, ...)`. `PAIRS`는 위 표 15행.
- [ ] **Step 4: 통과 확인** — Expected: 7개 PASS
- [ ] **Step 5: 커밋** — `git add src/duoc_hoi/pharmacy tests/test_pharmacy_pairs.py && git commit -m "feat: 약국 페어 테이블과 이름 매칭"`

### Task 2: scrape.py — 스키마·저장·비교 view

**Files:**

- Create: `src/duoc_hoi/pharmacy/scrape.py`
- Test: `tests/test_pharmacy_scrape.py`

**Interfaces:**

- Consumes: `PAIRS`, `resolve_side` (Task 1)
- Produces: `PHARMACY_PRODUCT_DDL`, `PHARMACY_PAIR_DDL`, `PHARMACY_VIEW_DDL`, `SCHEMA`, `DB_PATH`(=`data/decathlon.sqlite`, decathlon과 같은 파일)
- Produces: `PHARMACY_PRODUCT_COLUMNS`(13열: source, external_id, name, brand, price, price_high, unit, amount, amount_unit, category, url, image_url, scraped_at), `PAIR_COLUMNS`(6열: pair_id, category, note, kr_product_id, vn_product_id, matched)
- Produces: `parse_amount(unit: str | None) -> tuple[float | None, str | None]`
- Produces: `build_pairs(products: list[dict], pairs=PAIRS, report=lambda note: None) -> list[dict]` — 행은 `{pair_id, category, note, kr_product: dict | None, vn_product: dict | None, matched: int}`
- Produces: `store(db_path: Path, products: list[dict], pair_rows: list[dict], rates: dict) -> None`
- Produces: view `pharmacy_compare` — 열: `pair_id, category, note, in_kr, in_vn, kr_name, kr_price, kr_url, kr_amount, kr_amount_unit, vn_name, vn_price, vn_url, vn_amount, vn_amount_unit, vn_price_krw, cheaper_pct, grade, kr_unit_price, vn_unit_price_krw`

- [ ] **Step 1: 실패하는 테스트 작성** — `tests/test_pharmacy_scrape.py`:
  - `ParseAmountTest.test_weight_and_volume_units`: `"30g"` → `(30.0, "g")`, `"Tuýp X 82g"` → `(82.0, "g")`, `"100ml"` → `(100.0, "ml")`. 숫자 뒤에 붙은 단위 중 마지막 것을 취한다.
  - `ParseAmountTest.test_count_units`: `"Hộp 12 Cái"` → `(12.0, "개")`, `"30정"` → `(30.0, "정")`, `"Hộp 1 vỉ 4 viên"` → `(4.0, "정")`. 단위 어휘는 `{"g": "g", "ml": "ml", "cái": "개", "viên": "정", "정": "정", "포": "포", "개": "개"}` 매핑.
  - `ParseAmountTest.test_unparsable`: `"Tuýp"` → `(None, None)`, `None` → `(None, None)`, `""` → `(None, None)`. 강도 표기(`500mg`)는 amount로 세지 않는다.
  - `StoreTest.test_assigns_ids_in_source_order`: 임의 순서로 저장해도 id는 `(source, external_id)` 정렬 순서 1..N이고, 재실행하면 행 수와 id가 그대로다.
  - `StoreTest.test_store_keeps_previous_rows_on_integrity_error`: 같은 `(source, external_id)` 중복 행이면 `sqlite3.IntegrityError`가 나고 기존 행이 그대로다.
  - `StoreTest.test_pharmacy_compare_grades_worth_buying`: 환율 1 USD = 1,000 KRW = 10,000 VND일 때 — 한국 10,000원·베트남 12,000동 페어는 `vn_price_krw` 1,200, `cheaper_pct` 88.0, `grade` 5. 한국 10,000원·베트남 96,000동은 `vn_price_krw` 9,600, `cheaper_pct` 4.0, `grade` NULL. 한국 100,000원·베트남 9,000동(약 111배)은 `grade` NULL. 베트남만 있는 페어는 `in_kr` 0, `grade` NULL.
  - `StoreTest.test_unit_price_requires_matching_units`: 양쪽 다 `"g"`이면 `kr_unit_price = kr_price / kr_amount`, `vn_unit_price_krw = vn_price_krw / vn_amount`이고, 한쪽이 `"정"`이면 둘 다 NULL.
  - `BuildPairsTest.test_marks_unmatched_pairs`: 한쪽 매칭 실패면 `matched` 0과 NULL 쪽이 남고 `report`에 페어 id가 들어간다.
- [ ] **Step 2: 실패 확인** — Run: `uv run pytest tests/test_pharmacy_scrape.py -v`. Expected: `ModuleNotFoundError`
- [ ] **Step 3: 스키마 상수 구현** — spec의 DDL 그대로(`pharmacy_product`, `pharmacy_pair`). `SCHEMA = "\n".join((PHARMACY_PRODUCT_DDL, PHARMACY_PAIR_DDL, PHARMACY_VIEW_DDL))`.
- [ ] **Step 4: `parse_amount`·`build_pairs` 구현** — `parse_amount`는 숫자+단위 정규식으로 수와 단위를 뽑아 매핑 표로 정규화한다. `build_pairs`는 `PAIRS`의 각 엔트리에 `resolve_side`를 양쪽 적용한다.
- [ ] **Step 5: `store` 구현** — 한 커넥션 안에서 `executescript(SCHEMA)` → 상품 `(source, external_id)` 정렬로 id를 1..N 부여해 `DELETE FROM pharmacy_product` 후 insert → 페어의 `kr_product`/`vn_product` dict를 id로 바꿔 `DELETE FROM pharmacy_pair` 후 insert → `fx_rate` upsert(decathlon `store`와 동일 문). 실패하면 트랜잭션째 기존 데이터가 남는다.
- [ ] **Step 6: `pharmacy_compare` view 구현** — `pharmacy_pair`를 `pharmacy_product` 두 번에 LEFT JOIN(`kr.id = p.kr_product_id`, `vn.id = p.vn_product_id`). `vn_price_krw`는 `price_comparison`의 환산식 그대로(`vn.price * KRW / VND`, 최신 `fx_rate` 행). `cheaper_pct = ROUND((kr_price - vn_price_krw) / kr_price * 100, 1)`(양쪽 있고 `kr_price > 0`일 때만). `grade = CASE WHEN cheaper_pct >= 10 AND vn_price_krw * 10 >= kr_price THEN MIN(CAST(cheaper_pct / 10 AS INTEGER), 5) END`. 단량 열은 `CASE WHEN kr_amount > 0 AND vn_amount > 0 AND kr_amount_unit = vn_amount_unit THEN ... END`.
- [ ] **Step 7: 통과 확인** — Expected: 8개 PASS
- [ ] **Step 8: 커밋** — `git add src/duoc_hoi/pharmacy/scrape.py tests/test_pharmacy_scrape.py && git commit -m "feat: 약국 스키마·저장·비교 view"`

### Task 3: Long Châu 수집기

**Files:**

- Modify: `src/duoc_hoi/decathlon/fetchers.py` — `PageError` 추가(최소 수정)
- Modify: `src/duoc_hoi/pharmacy/scrape.py`
- Test: `tests/test_pharmacy_scrape.py`

**Interfaces:**

- Consumes: `BrowserFetcher.html(url: str) -> str` — 200이 아니면 `PageError(RuntimeError)`를 던진다(`status` 속성, 없으면 `None`). 기존 `RuntimeError`를 잡는 코드와 호환.
- Produces: `LONGCHAU_BASE = "https://nhathuoclongchau.com.vn"`, `LONGCHAU_CATEGORIES: tuple[str, ...]`
- Produces: `get_html(fetcher, url: str, sleep=time.sleep) -> str` — 429·5xx는 3·10·30초 뒤 최대 세 번 재시도, 그 밖의 오류는 그대로 던진다. 세 소스 공통.
- Produces: `parse_longchau_category(html: str, base_url: str) -> list[dict]` — 상품 카드 1개당 `pharmacy_product` 행 dict(`source="longchau"`, `external_id`는 href의 slug, `price`는 판매가 float, 정가는 버림, `unit`은 "Hộp 3 cái" 같은 표기 그대로, `amount`/`amount_unit`은 `parse_amount`, `url`은 절대 경로, `image_url`)
- Produces: `collect_longchau(fetcher, captured_at: str, pause=time.sleep, report=lambda note: None) -> list[dict]` — 카테고리마다 첫 페이지를 받고 "Xem thêm" 버튼이 있으면 페이지를 더 받아 모두 모은다

- [ ] **Step 1: 스파이크** — 실제 페이지를 연다(`BrowserFetcher`는 문서 요청만 받으므로 수집기가 보는 것과 같은 서버 렌더링 HTML이다). 전체 HTML은 `data/spikes/`에 저장해 fixture 추출에 쓴다. Run:

  ```bash
  mkdir -p data/spikes
  uv run python - <<'EOF'
  from pathlib import Path
  from duoc_hoi.decathlon.fetchers import BrowserFetcher
  with BrowserFetcher() as f:
      for name, url in {"longchau-ed": "https://nhathuoclongchau.com.vn/cham-soc-ca-nhan/ho-tro-tinh-duc"}.items():
          html = f.html(url)
          Path(f"data/spikes/{name}.html").write_text(html, encoding="utf-8")
          print(name, len(html))
  EOF
  ```

  확인할 것: (a) 페이지네이션 쿼리 형태(`?page=2` 등)와 2페이지 URL이 서버 렌더링으로 나오는지, (b) ED약(실데나필·타다라필·바르데나필·다포세틴)이 어느 하위 카테고리에 있는지, (c) 상품 카드의 HTML 구조(가격 "17.100đ", 정가, 단위 "Hộp 3 cái", href slug), (d) 피부과템(비판텐·볼타렌·카네스텐·타이거밤)이 어느 카테고리에 있는지. 확인 결과를 `LONGCHAU_CATEGORIES` 초기값과 Step 2 fixture에 반영한다.
- [ ] **Step 2: 실패하는 테스트 작성** — `tests/test_pharmacy_scrape.py`에 추가:
  - `GetHtmlTest.test_retries_429_and_5xx_then_succeeds`: `html()`이 `PageError(status=429)`, `PageError(status=503)`, 성공 순으로 돌려주는 대역과 지연 기록용 `sleep` 대역으로 3번 요청 뒤 성공하고 `sleep`은 3, 10초로 불린다. 4번 연속 5xx면 마지막 `PageError`가 그대로 나오고 `sleep`은 3, 10, 30초.
  - `GetHtmlTest.test_does_not_retry_other_errors`: `PageError(status=404)`와 `status` 없는 `RuntimeError`는 재시도 없이 바로 나온다.
  - `LongchauParseTest.test_parses_product_cards`: Step 1에서 복사한 실제 카드 HTML excerpt 2개(정가 포함 카드 1개)로 `parse_longchau_category` 결과를 검사 — 판매가 17100.0, 정가는 저장하지 않음, `external_id`는 slug, `amount`/`amount_unit`은 `parse_amount` 결과, url은 `LONGCHAU_BASE`+href.
  - `LongchauCollectTest.test_follows_pagination`: `html()`을 URL별로 정해진 응답을 돌려주는 대역(테스트 파일의 `ScriptedHtmlFetcher`)으로 1페이지("Xem thêm" 있음)·2페이지(없음)를 주면 두 페이지 상품이 모두 모이고 요청 URL에 페이지 파라미터가 들어간다.
- [ ] **Step 3: 실패 확인** — Expected: `AttributeError: module ... has no attribute 'parse_longchau_category'`
- [ ] **Step 4: 구현** — `fetchers.py`에 `PageError(RuntimeError)`(`status` 속성)를 두고 `html()`이 그것을 던지도록 바꾼다. `get_html`을 Task 인터페이스대로 구현한다. 카드 구조는 `html.parser` 서브클래스 또는 정규식으로 파싱한다(결정 기준: Step 1에서 확인한 실제 구조). `collect_longchau`는 요청 사이 `pause(random.uniform(0.7, 1.6))`, 수집 카테고리·페이지 수가 `report`에 찍힌다.
- [ ] **Step 5: 통과 확인** — Run: `mise run test`. Expected: 신규 4개 PASS, 기존 decathlon test 회귀 없음
- [ ] **Step 6: 커밋** — `git add src/duoc_hoi/decathlon/fetchers.py src/duoc_hoi/pharmacy/scrape.py tests/test_pharmacy_scrape.py && git commit -m "feat: Long Châu 카테고리 수집"`

### Task 4: 발키리 수집기

**Files:**

- Modify: `src/duoc_hoi/pharmacy/scrape.py`
- Test: `tests/test_pharmacy_scrape.py`

**Interfaces:**

- Produces: `BARKIRI_BASE = "https://barkiri.com"`, `BARKIRI_RANKING_PATHS: tuple[str, ...]`(c01~c15)
- Produces: `discover_barkiri_products(fetcher) -> list[str]` — 랭킹 페이지(또는 sitemap)에서 `/products/pNN` 링크를 모아 `external_id` 목록으로 반환, 중복 제거
- Produces: `parse_barkiri_product(html: str, url: str) -> dict` — `source="barkiri"`, `external_id`는 URL의 `pNN`, `price`는 최저가, `price_high`는 최고가, `name`·`brand`·`image_url`은 페이지에서, `unit`은 상품명에서(`parse_amount`로 amount 채움)
- Produces: `collect_barkiri(fetcher, captured_at: str, pause=time.sleep, report=lambda note: None) -> list[dict]`

- [ ] **Step 1: 스파이크** — 확인할 것: (a) 상품 목록 발견 경로 — `https://barkiri.com/sitemap.xml`이 상품 URL을 주면 그쪽, 없으면 랭킹 15개 페이지의 `/products/pNN` 링크, (b) `/products/p97`(비판텐 연고 30g) 페이지에서 최저가 "9,500원"·최고가 "15,000원"·브랜드 "바이엘코리아(주)"·이미지 URL이 HTML에 있는지, (c) 영상 10개템이 랭킹 15개 카테고리 안에서 발견되는지(안 되는 페어는 `PairSide(url=...)` 오버라이드 대상). Run:

  ```bash
  uv run python - <<'EOF'
  from pathlib import Path
  from duoc_hoi.decathlon.fetchers import BrowserFetcher
  targets = {"barkiri-sitemap": "https://barkiri.com/sitemap.xml", "barkiri-ranking-c01": "https://barkiri.com/ranking/products/c01", "barkiri-p97": "https://barkiri.com/products/p97"}
  with BrowserFetcher() as f:
      for name, url in targets.items():
          try:
              html = f.html(url)
          except Exception as exc:
              print(name, "실패", exc)
              continue
          Path(f"data/spikes/{name}.html").write_text(html, encoding="utf-8")
          print(name, len(html))
  EOF
  ```

  결과를 `discover_barkiri_products` 경로와 Step 2 fixture에 반영한다.
- [ ] **Step 2: 실패하는 테스트 작성** — `BarkiriRankingTest.test_discovers_unique_product_ids`: 랭킹 2개의 fixture에 같은 상품 링크가 있으면 1건으로 중복이 제거된다. `BarkiriParseTest.test_parses_price_range_and_brand`: `/products/p97` fixture로 `price == 9500.0`, `price_high == 15000.0`, `brand == "바이엘코리아(주)"`, `external_id == "p97"`. `BarkiriParseTest.test_raises_when_price_missing`: 가격 없는 페이지는 `RuntimeError`. `BarkiriCollectTest.test_stops_on_empty_discovery`: 발견 결과가 0이면 `RuntimeError("발키리 상품 목록을 찾을 수 없음")`.
- [ ] **Step 3: 실패 확인** — Expected: `AttributeError`
- [ ] **Step 4: 구현** — 상품 페이지는 `get_html`으로 순차 수집(요청 사이 지연·재시도 규칙은 Task 3과 같다).
- [ ] **Step 5: 통과 확인** — Expected: 위 4개 PASS
- [ ] **Step 6: 커밋** — `git commit -am "feat: 발키리 상품 수집"`

### Task 5: 하나약국 수집기

**Files:**

- Modify: `src/duoc_hoi/pharmacy/scrape.py`
- Test: `tests/test_pharmacy_scrape.py`

**Interfaces:**

- Produces: `HANAMEDI_BASE = "https://hanamedi.com"`, `collect_hanamedi(fetcher, captured_at: str, pause=time.sleep, report=lambda note: None) -> list[dict]` — ED약 상품 행(`source="hanamedi"`, `external_id`는 상품 slug/id, `price`는 판매가)
- Produces: `parse_hanamedi_listing(html: str, base_url: str) -> list[dict]`

- [ ] **Step 1: 스파이크** — 확인할 것: (a) ED약 전체 목록 페이지 URL(홈의 "MALE VITALITY CARE" 섹션이 전체 목록인지, 별도 카탈로그 페이지인지), (b) 상품 카드에서 이름·판매가·정가·단위(정 수)·slug를 읽는 방법, (c) 1+1 기획전의 두 가격(300,000원 → 150,000원) 중 판매가 구분 방법. 홈과 목록 페이지 HTML을 Task 3·4와 같은 방식으로 `data/spikes/`에 저장한다. 결과를 fixture에 반영한다.
- [ ] **Step 2: 실패하는 테스트 작성** — `HanamediParseTest.test_prefers_sale_price`: 기획전 카드 fixture(정가 300,000원·판매가 150,000원)에서 `price == 150000.0`. `HanamediParseTest.test_parses_name_and_unit`: 상품명과 정 수(예: "32정")가 `name`·`unit`·`amount`/`amount_unit`로 들어간다. `HanamediParseTest.test_skips_cards_without_price`: 가격 없는 카드는 건너뛰고 `report`에 남는다.
- [ ] **Step 3: 실패 확인** — Expected: `AttributeError`
- [ ] **Step 4: 구현** — 목록이 여러 페이지면 Task 3과 같은 페이지네이션 규칙으로 모두 모은다.
- [ ] **Step 5: 통과 확인** — Expected: 위 3개 PASS
- [ ] **Step 6: 커밋** — `git commit -am "feat: 하나약국 ED약 수집"`

### Task 6: 수집 실행과 태스크

**Files:**

- Modify: `src/duoc_hoi/pharmacy/scrape.py`(`main`), `mise.toml`, `.ai/RULES.md`
- Test: `tests/test_pharmacy_scrape.py`(회귀), 실 실행 검증

**Interfaces:**

- Consumes: `fetch_rates`(=`duoc_hoi.decathlon.scrape.fetch_rates` 재사용), `BrowserFetcher`(`main()` 안에서 import), 세 collect, `build_pairs`, `store`
- Produces: `main() -> None` — 실행: `uv run python -m duoc_hoi.pharmacy.scrape`

- [ ] **Step 1: `main` 구현** — 데카트론 `main`과 같은 골격: `captured_at` 찍고 → `fetch_rates()`(실패하면 시작하지 않음) → `with BrowserFetcher() as fetcher:` 안에서 세 소스 collect(순서: longchau, barkiri, hanamedi, 각 완료 시 stderr에 건수·경과초) → `build_pairs` → `store` → 요약 출력(소스별 건수, `matched` 합, 매칭 실패 페어 id 목록). 실패 시 `fetcher.diagnostics()`를 stderr에 함께 적는다(데카트론 `report`와 동일).
- [ ] **Step 2: mise 태스크 추가** — `mise.toml`에 `[tasks.210-pharmacy]`(alias `pharmacy`, description "약국 소스 수집·페어링 → SQLite", run: `mkdir -p data` 후 `uv run --locked --python "$(mise which python)" python -m duoc_hoi.pharmacy.scrape`). 200번대 규칙(실행)을 따른다.
- [ ] **Step 3: 단위 테스트 전체** — Run: `mise run test`. Expected: 전체 PASS(기존 decathlon test 포함).
- [ ] **Step 4: 실 실행** — Run: `mise run pharmacy`. Expected: 종료 코드 0, 소스별 건수 출력, 15쌍 중 대부분(ED약 5 + 영상 10개템) `matched = 1`. 매칭 실패 페어가 있으면 query를 고치거나 `PairSide(url=...)` 오버라이드로 보완해 재실행하고 `pairs.py`를 갱신한다. 이 조정이 "최종 페어 목록 확정" 단계다.
- [ ] **Step 5: RULES.md 갱신** — commands 표에 `| 약국 수집 | mise run pharmacy |` 행을 추가한다.
- [ ] **Step 6: 커밋** — `git add src/duoc_hoi/pharmacy mise.toml .ai/RULES.md tests && git commit -m "feat: 약국 수집 실행과 태스크"`

### Task 7: D1 동기화

**Files:**

- Create: `src/duoc_hoi/pharmacy/sync.py`
- Modify: `mise.toml`, `.ai/RULES.md`
- Test: `tests/test_pharmacy_sync.py`

**Interfaces:**

- Consumes: `duoc_hoi.decathlon.sync`의 `batched_inserts`, `sql_literal`, `d1_execute_file`, `BATCH_SIZE`, `DATABASE_NAME`, `WRANGLER_CONFIG`; `duoc_hoi.pharmacy.scrape`의 DDL 상수·컬럼 상수·`DB_PATH`
- Produces: `build_push_pharmacy_sql(conn: sqlite3.Connection, *, batch_size: int = BATCH_SIZE) -> str`
- Produces: `push_pharmacy(db_path: Path = DB_PATH, *, dry_run: bool = False, database: str = DATABASE_NAME, config: Path = WRANGLER_CONFIG, run_cmd=subprocess.run) -> dict` — `{"product": n, "pair": m, "sql_bytes": size}`
- Produces: `main(argv: list[str] | None = None) -> None` — `push` 서브커맨드(`--dry-run` 지원)

- [ ] **Step 1: 실패하는 테스트 작성** — `tests/test_pharmacy_sync.py`:
  - `BuildPushPharmacySqlTest.test_pushes_tables_view_and_rows`: 로컬 SQLite에 상품·페어를 저장하고 `build_push_pharmacy_sql` 결과를 `:memory:` D1 사본에 `executescript`하면 테이블·view 생성, 행 전부 이동, `fx_rate`는 손대지 않음(기존 행 보존). view 이름이 `pharmacy_compare`인지 확인.
  - `BuildPushPharmacySqlTest.test_orders_products_for_stable_ids`: 상품 INSERT가 `(source, external_id)` 순서로 나가야 D1의 id가 로컬과 같은 순서다(페어의 `kr_product_id`·`vn_product_id`가 맞는지 view로 확인).
  - `SyncCommandsTest.test_push_pharmacy_uploads_sql_file`: `run_cmd` 대역으로 `--file` 업로드 명령이 한 번 불리고 리턴 dict 건수가 맞다.
  - `SyncCommandsTest.test_push_pharmacy_dry_run_skips_upload`: `dry_run=True`면 업로드 없이 건수만 돌아온다.
  - `SyncCommandsTest.test_push_pharmacy_refuses_empty_db`: 상품 또는 페어 0건이면 `RuntimeError`(push-catalog와 같은 가드).
- [ ] **Step 2: 실패 확인** — Expected: `ModuleNotFoundError: No module named 'duoc_hoi.pharmacy.sync'`
- [ ] **Step 3: 구현** — push SQL 순서: `DELETE FROM pharmacy_pair;` → `DELETE FROM pharmacy_product;` → `PHARMACY_PRODUCT_DDL`·`PHARMACY_PAIR_DDL`·`DROP VIEW IF EXISTS pharmacy_compare`·`PHARMACY_VIEW_DDL` → 상품 INSERT(`(source, external_id)` 정렬, `batched_inserts`) → 페어 INSERT(`pair_id` 정렬). `fx_rate` 문은 넣지 않는다(그래서 PRAGMA 조회도 없다).
- [ ] **Step 4: 통과 확인** — Expected: 5개 PASS
- [ ] **Step 5: mise 태스크와 RULES.md** — `[tasks.430-push-pharmacy]`(alias `push-pharmacy`, description "약국 상품·페어·비교 view를 D1에 반영 (fx_rate 이력 보존)", run: `uv run --locked --python "$(mise which python)" python -m duoc_hoi.pharmacy.sync push`). RULES.md commands 표에 행 추가.
- [ ] **Step 6: 실 반영과 검증** — Run: `mise run push-pharmacy -- --dry-run` 후 `mise run push-pharmacy`. Expected: `push-pharmacy 완료: product=N, pair=M`. 이어서 `wrangler d1 execute shopping-db --remote --config web/wrangler.toml --command "SELECT COUNT(*) FROM pharmacy_compare"`로 로컬 SQLite와 건수가 같은지 확인.
- [ ] **Step 7: 커밋** — `git add src/duoc_hoi/pharmacy/sync.py tests/test_pharmacy_sync.py mise.toml .ai/RULES.md && git commit -m "feat: 약국 D1 동기화"`

### Task 8: 웹 약국 탭

**Files:**

- Modify: `web/functions/index.js`, `web/i18n.js`, `web/public/style.css`

**Interfaces:**

- Consumes: D1의 `pharmacy_compare` view(Task 7), 기존 `tabs`(`{ label, nameCol, filter, order, sortLabel }`)·`catalogParams`·`cacheKey`·`render` 골격
- Produces: `tabs.pharmacy = { label: "pharmacy", nameCol: "kr_name", filter: "", order: "cheaper_pct DESC NULLS LAST, pair_id", sortLabel: "bySavings" }`
- Produces: i18n 키(ko·vi·en 모두): `pharmacy`(탭 라벨), `unitPrice`, `krOnly`, `vnOnly`, `grade`
- Changes: `renderVersion` 23 → 24 (캐시 키 갱신)

- [ ] **Step 1: i18n 라벨 추가** — `web/i18n.js`의 ko·vi·en에 위 키를 넣는다(예: ko `pharmacy: "약국"`, `unitPrice: "단량 가격"`, `krOnly: "한국에만"`, `vnOnly: "베트남에만"`, `grade: "등급"`).
- [ ] **Step 2: 쿼리 분기 구현** — `onRequestGet`에서 `tab === "pharmacy"`면 `catalog` 대신 `pharmacy_compare`를 조회한다: 브랜드 필터 자리에는 `SELECT DISTINCT category FROM pharmacy_compare`, 검색은 `COALESCE(kr_name, vn_name)` LIKE, 정렬은 `tabs.pharmacy.order`(기본) 또는 이름순. 행에 `COALESCE(kr_name, vn_name) AS name`, `cheaper_pct`, `grade`, `note`, 단량 열, 양쪽 url을 싣는다. 환산은 view의 `vn_price_krw`를 쓰므로 `enrich`를 타지 않는다.
- [ ] **Step 3: 렌더 분기 구현** — `render`에 약국 표를 추가한다: 제품 열은 페어 표시명 + 카테고리 + `note`(작은 글씨), 한국 가격 열은 출처 링크, 베트남 가격 열은 환산가(≈ 표시) + 현지 VND + 단량 가격(있을 때만), 절감 열은 `cheaper_pct` 화살표 + 등급 배지(`grade`가 있으면 `★N`, 없으면 한쪽만 판매 표시). `priceDifference`·`price` 헬퍼는 재사용한다.
- [ ] **Step 4: 스타일과 캐시** — `style.css`에 등급 배지 최소 스타일 추가, `renderVersion`을 24로 올린다.
- [ ] **Step 5: Node 24 검증** — `node -v`가 24.x인지 먼저 확인한다. Run: `cd web && node --input-type=module -e "<스모크>"` — `onRequestGet`을 `env.DB` 스텁(`batch`가 환율·수집시각·테이블 확인을, `prepare(...).all()`이 약국 fixture 행을 돌려주는 객체)으로 호출한다. Expected: `tab=pharmacy` 응답 200과 HTML에 "약국" 탭·fixture 페어명·등급 배지 포함, `tab=deals`(기존 fixture)는 회귀 없이 200.
- [ ] **Step 6: 커밋** — catalog-i18n 분이 이미 커밋돼 있으면 `git add web && git commit -m "feat: 웹 약국 탭 추가"`. 아직 미커밋분이 남아 있으면(`git status web`으로 확인) 약국 탭 변경만 분리해 커밋하지 말고 사용자에게 어떻게 묶을지 확인받는다.

---

지연 범위, backoff 간격, 파서 세부(카드 구조·정규식), Node 스모크의 fixture 형태는 구현자가 정한다. spec의 "스파이크와 알려진 문제" 세 항목(Long Châu 페이지네이션, 발키리 발견 경로, 하나약국 구조)은 각 task의 Step 1에서 확정한다.
