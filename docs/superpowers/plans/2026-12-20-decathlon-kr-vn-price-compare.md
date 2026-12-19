# 데카트론 한국·베트남 가격 비교 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**상태:** Task 1~13은 2026-12-20에 실행을 마쳤다. Task 6~13은 plan 작성 뒤 인라인(Native)으로 실행했다. 이 저장소는 Task 8 때 git 저장소로 만들었고 첫 커밋은 `7e61b76`이다. Task 8 이전 Task에는 commit 단계가 없고, Task 1~7의 파일 경로는 Task 8 이후 기준으로 적었다.

**Goal:** 데카트론 한국·베트남 두 사이트의 전체 상품을 실제 Chrome으로 수집해 SQLite에 저장하고, 같은 제품의 두 국가 금액을 나란히 조회하며, 실행 시점 환율로 환산해 한국보다 10% 이상 싼 제품을 가려낸다.

**Architecture:** `src/duoc_hoi/decathlon/scrape.py`가 순수 로직(설정 해석, 조회 분할, 재시도, 저장)을 맡고 `src/duoc_hoi/decathlon/fetchers.py`의 `BrowserFetcher`가 실제 Chrome 안에서 요청을 수행한다. 국가별 검색 index를 브랜드별로 나눠 조회하고 `product` 테이블과 `price_comparison` view로 저장·비교한다.

**Tech Stack:** Python 3.14, 표준 라이브러리(`sqlite3`, `json`, `unittest`), `playwright>=1.40`(`pyproject.toml`), pytest, uv, Google Chrome.

**Spec:** `docs/superpowers/specs/2026-12-20-decathlon-kr-vn-price-compare-design.md`

## 목차

- [Global Constraints](#global-constraints)
- [Review Focus](#review-focus)
- [Task 1: 페이지에서 검색 설정 읽기](#task-1-페이지에서-검색-설정-읽기)
- [Task 2: 저장과 비교 view](#task-2-저장과-비교-view)
- [Task 3: 현지 금액 기록과 조회 분할](#task-3-현지-금액-기록과-조회-분할)
- [Task 4: 일시 오류 재시도와 보고](#task-4-일시-오류-재시도와-보고)
- [Task 5: 실제 Chrome fetcher와 전체 실행](#task-5-실제-chrome-fetcher와-전체-실행)
- [Task 6: 잘못된 입력에 대한 오류 동작 보강](#task-6-잘못된-입력에-대한-오류-동작-보강)
- [Task 7: 브랜드 단일값 전제 검증](#task-7-브랜드-단일값-전제-검증)
- [Task 8: 저장소 구조 정리](#task-8-저장소-구조-정리)
- [Task 9: 환율 조회와 사기 좋은 판정](#task-9-환율-조회와-사기-좋은-판정)
- [Task 10: 사기 좋은 등급](#task-10-사기-좋은-등급)
- [Task 11: 프로젝트 이름 변경](#task-11-프로젝트-이름-변경)
- [Task 12: 이상치 걸러내기](#task-12-이상치-걸러내기)
- [Task 13: 한국에 없는 제품 목록](#task-13-한국에-없는-제품-목록)

## Global Constraints

- 금액은 각 사이트 현지 통화 그대로 저장하고 환산은 view에서만 한다. 환율은 매 실행마다 그 시점 값을 조회한다(고정 금지).
- "사기 좋은"은 원화로 환산한 베트남 판매가가 한국 판매가보다 10% 이상 싼 것이다. 등급은 싼 비율이 10%마다 1씩 올라 50% 이상이 5다.
- 한국 가격이 베트남 환산 가격의 10배를 넘는 제품은 데이터 오류로 보고 사기 좋은 목록에서 뺀다.
- 한국에 없는 제품은 베트남에서 살 수 있는 것만 `korea_absent` view에 넣는다. 등급은 없다.
- `discount_amount`는 `price_before_discount - price`다. 할인이 없으면 0이다.
- 검색 키와 index 이름은 코드에 넣지 않고 페이지에서 실행 시점에 읽는다.
- 쇼핑몰 요청은 실제 Chrome 안에서만 보낸다. 프록시 순환이나 CAPTCHA 우회는 넣지 않는다. 환율 공개 JSON API는 urllib로 부른다.
- 사이트마다 홈페이지를 1회만 열고 검색 요청 사이에 `REQUEST_DELAY = (0.7, 1.6)`초를 둔다.
- 한 번의 query로 `LIMIT = 1000`건까지 가져온다.
- 실행은 `uv run python -m duoc_hoi.decathlon.scrape`다. 테스트는 `uv run pytest`이고 playwright 없이 돌아야 한다.

## Review Focus

plan 의 테스트가 다루지 않던 입력·실패 모드다. Task 6이 아래 다섯 가지 중 네 가지에 테스트를 붙였다.

- 페이지에 `__NEXT_DATA__`가 없으면(사이트 구조 변경) "검색 설정을 찾을 수 없음" 오류로 중단한다. Task 6 `test_raises_clear_error_when_page_has_no_embedded_config`.
- 브랜드명이 `-`로 시작하면 Algolia가 부정 필터로 읽는다. 2026-12-20 실제 API에서 `brand:-DECATHLON`은 4,176건(전체에서 DECATHLON을 뺀 수), `brand:\-DECATHLON`은 0건이었다. 사이트와 같이 이스케이프한다. Task 6 `test_brand_name_starting_with_dash_is_escaped`.
- 검색 응답에 브랜드 facet이 없으면 브랜드 집계를 찾을 수 없다는 오류로 중단한다. Task 6 `test_raises_clear_error_when_brand_facet_is_missing`.
- 같은 `model_id`가 두 조각에 들어오면 저장이 중단되고 기존 행이 보존된다. Task 6 `test_store_keeps_previous_rows_when_model_id_is_duplicated`.
- Chrome 실행 실패와 차단 페이지는 브라우저 계층이라 단위 테스트가 없다. 기대는 브라우저 오류 그대로 중단, 차단이면 "페이지를 열 수 없음 (차단 가능성)" 오류다. 정상 경로만 2026-12-20 실제 실행으로 확인했다.

최종 검토가 새로 찾은 것 중 아직 테스트가 없는 항목이다. 후속 plan의 후보다.

- 브랜드가 없거나 둘인 상품은 Task 7에서 테스트를 붙였다.
- 200인데 JSON이 아닌 검색 응답, 깨진 `__NEXT_DATA__` JSON이나 바뀐 키 이름, 가격 범위 숫자의 지수 표기(`:g`), in-page fetch의 무제한 대기, 단일 가격의 건수가 limit을 넘는 경우.

---

### Task 1: 페이지에서 검색 설정 읽기

**Files:**

- Create: `src/duoc_hoi/decathlon/scrape.py`
- Test: `tests/test_decathlon_scrape.py`

**Interfaces:**

- Produces: `SiteConfig(country: str, lang: str, origin: str, app_id: str, api_key: str, index: str)` (frozen dataclass)
- Produces: `parse_site(country: str, html: str, url: str) -> SiteConfig`

- [x] **Step 1: 실패하는 테스트 작성** - `ParseSiteTest.test_home_page_yields_search_config`: `parse_site("KR", home_html(), URL) == site_config()`. `test_language_is_taken_from_page_locale`: `locale`이 `en-VN`이면 `lang`은 `en`이고 `origin`은 `https://www.decathlon.vn`이다.
- [x] **Step 2: 실패 확인** - Run: 테스트 명령. Expected: `ModuleNotFoundError: No module named 'scrape'`
- [x] **Step 3: `parse_site` 구현** - `<script id="__NEXT_DATA__">`의 JSON에서 `runtimeConfig`의 `NEXT_PUBLIC_ALGOLIA_APP_ID`, `NEXT_PUBLIC_ALGOLIA_APP_KEY`, `NEXT_PUBLIC_ALGOLIA_DEFAULT_INDEX`와 `locale`, URL의 origin을 `SiteConfig`로 돌려준다.
- [x] **Step 4: 통과 확인** - Expected: `ParseSiteTest` 2개 PASS

### Task 2: 저장과 비교 view

**Files:**

- Modify: `src/duoc_hoi/decathlon/scrape.py`
- Test: `tests/test_decathlon_scrape.py`

**Interfaces:**

- Consumes: `COLUMNS`의 13열 이름을 키로 가진 행 dict. `captured_at`, `country`, `model_id`, `super_model_id`, `brand`, `name`, `url`, `currency`, `price`, `price_before_discount`, `discount_amount`, `discount_pct`, `availability`
- Produces: `store(db_path: Path, rows: list[dict]) -> None`
- Produces: 테이블 `product`(기본 키 `country`, `model_id`)와 view `price_comparison`

- [x] **Step 1: 실패하는 테스트 작성** - `StoreTest.test_rerun_replaces_previous_rows`: 같은 4행을 두 번 저장해도 4행이고, 1행을 다시 저장하면 1행이다. `test_comparison_view_joins_countries_by_model_id`: view가 `("m1", 1000.0, 1000.0, None, None)`, `("m2", 500.0, 500.0, 900.0, 900.0)`, `("m3", None, None, 700.0, 700.0)`를 돌려준다.
- [x] **Step 2: 실패 확인** - Expected: `store` 없음으로 ERROR
- [x] **Step 3: `SCHEMA` 상수와 `store` 구현** - 나라별로 필터한 두 subquery를 `model_id`로 FULL OUTER JOIN 한다. `with sqlite3.connect()` 안에서 `executescript(SCHEMA)`, `DELETE FROM product`, `executemany`를 차례로 한다.
- [x] **Step 4: 통과 확인** - Expected: `StoreTest` 2개 PASS

### Task 3: 현지 금액 기록과 조회 분할

**Files:**

- Modify: `src/duoc_hoi/decathlon/scrape.py`
- Test: `tests/test_decathlon_scrape.py` (대역 `FakeAlgolia`, `ScriptedFetcher`)

**Interfaces:**

- Consumes: fetcher의 `post_json(url: str, headers: dict, body: dict) -> tuple[int, dict | None]`
- Produces: `to_product(hit: dict, cfg: SiteConfig, captured_at: str) -> dict`
- Produces: `hits_of(response: dict) -> list[dict]`
- Produces: `price_ranges(price_counts: dict[str, int], limit: int) -> list[tuple[float, float]]`
- Produces: `collect(cfg: SiteConfig, fetcher, captured_at: str, limit: int = LIMIT, pause=time.sleep, report=lambda note: None) -> list[dict]`

- [x] **Step 1: 실패하는 테스트 작성** - `ToProductTest` 2개: 정가 17900, 판매가 15900이면 할인 금액 2000, 할인율 11.2이고 URL은 origin을 붙인 절대 경로다. 정가가 판매가와 같거나 없으면 할인 금액 0. `PriceRangesTest` 2개: `{"1000": 600, "2000": 500, "3000": 400}`과 limit 1000이면 `[(1000.0, 1000.0), (2000.0, 3000.0)]`다. `CollectTest` 3개: limit 2일 때 브랜드 A(2건)는 통째로, 브랜드 B(3건)는 가격 집계 뒤 `["price >= 1000", "price <= 3000"]`, `["price >= 9000", "price <= 9000"]`로 조회한다. 조회 결과가 잘리거나 브랜드 집계와 건수가 다르면 `RuntimeError`다.
- [x] **Step 2: 실패 확인** - Expected: 함수 없음으로 ERROR
- [x] **Step 3: 구현** - `collect`는 브랜드 facet 집계 1회로 시작한다. `limit` 이하 브랜드는 `facetFilters [[f"brand:{brand}"]]`로 1회, 초과 브랜드는 가격 facet 집계 뒤 `price_ranges`의 범위마다 `numericFilters [f"price >= {low:g}", f"price <= {high:g}"]`로 조회한다. 요청마다 `pause(random.uniform(*REQUEST_DELAY))`를 먼저 한다. `hits_of`는 `len(hits) != nbHits`이면 `RuntimeError`다.
- [x] **Step 4: 통과 확인** - Expected: 7개 PASS

### Task 4: 일시 오류 재시도와 보고

**Files:**

- Modify: `src/duoc_hoi/decathlon/scrape.py`
- Test: `tests/test_decathlon_scrape.py`

**Interfaces:**

- Consumes: fetcher 계약. `status`가 0이면 브라우저 안에서 fetch 자체가 실패한 것이다.
- Produces: `search(fetcher, cfg: SiteConfig, body: dict, pause=time.sleep, report=lambda note: None) -> dict`
- Produces: `is_retryable(status: int, data: dict | None) -> bool`, `describe_failure(status: int, data: dict | None) -> str`
- Produces: `RETRYABLE = {429, 500, 502, 503, 504}`, `BACKOFF_SECONDS = (3, 10, 30)`, `LOST_BODY = "No content in POST request"`

- [x] **Step 1: 실패하는 테스트 작성** - `SearchTest` 7개: 429 뒤 200이면 데이터를 돌려주고 `pause`는 `[3]`이다. status 0 뒤 200, `LOST_BODY` 400 뒤 200도 같다. 403과 다른 400은 재시도 없이 `RuntimeError`다. 503이 네 번이면 `pause`가 `[3, 10, 30]`이고 `RuntimeError`다. `report`는 `"검색 API 재시도: HTTP 429"`, `"검색 API 재시도: fetch 실패 (TypeError: Failed to fetch)"`를 차례로 받는다. `CollectTest.test_forwards_retries_to_the_report`: `collect`가 `report`를 `search`까지 넘긴다.
- [x] **Step 2: 실패 확인** - Expected: `report` 인자 없음, status 0 미처리로 4개 ERROR
- [x] **Step 3: 구현** - `search`는 `(*BACKOFF_SECONDS, None)`을 돌며 200이면 돌려주고, 재시도 대상이면 `report` 뒤 backoff한다. 그 밖의 오류와 마지막 시도 실패는 `RuntimeError`다.
- [x] **Step 4: 통과 확인** - Expected: 19개 전체 PASS

### Task 5: 실제 Chrome fetcher와 전체 실행

**Files:**

- Create: `src/duoc_hoi/decathlon/fetchers.py`
- Modify: `src/duoc_hoi/decathlon/scrape.py` (`main`)
- Generated: `data/decathlon.sqlite`

**Interfaces:**

- Produces: `BrowserFetcher(headless: bool = True)` context manager의 `html(url: str) -> str`, `post_json(url: str, headers: dict, body: dict) -> tuple[int, dict | None]`, `diagnostics() -> str`
- Produces: `is_allowed(request) -> bool`, `main() -> None`

- [x] **Step 1: `BrowserFetcher` 구현** - `chromium.launch(channel="chrome")`로 실행한다. probe context에서 읽은 UA의 `HeadlessChrome`만 `Chrome`으로 바꿔 context를 만든다. `page.route("**/*")`는 `is_allowed`(문서 요청 또는 `.algolia.net` 호스트)만 통과시킨다. 검색은 페이지 안의 `fetch`로 보내고 실패하면 `status 0`을 돌려준다. `html`은 200 외이거나 `cf-mitigated: challenge`면 `RuntimeError`다.
- [x] **Step 2: `main` 구현** - `fetchers`는 `main` 안에서 import해 테스트가 playwright에 의존하지 않게 한다. `report`는 재시도 사유와 `fetcher.diagnostics()`를 stderr에 적는다. 두 사이트 수집이 끝난 뒤 `store`한다.
- [x] **Step 3: 전체 실행** - Run: `uv run python -m duoc_hoi.decathlon.scrape`. Expected: 종료 코드 0, `KR 5337개, VN 7315개, 양쪽에 모두 있는 제품 4146개` (2026-12-20 02:39 기준이며 상품 수는 달라질 수 있다)
- [x] **Step 4: DB 검증** - Run: `SELECT SUM(in_kr AND in_vn), SUM(in_kr AND NOT in_vn), SUM(in_vn AND NOT in_kr) FROM price_comparison`. Expected: `4146, 1191, 3169`. `discount_amount != price_before_discount - price`인 행은 0건이다.
- [x] **Step 5: 테스트 전체 통과 확인** - Expected: `Ran 19 tests`, `OK`

### Task 6: 잘못된 입력에 대한 오류 동작 보강

**Files:**

- Modify: `src/duoc_hoi/decathlon/scrape.py`
- Test: `tests/test_decathlon_scrape.py`

**Interfaces:**

- Changes: `parse_site`와 `collect`가 잘못된 입력에서 `RuntimeError`를 던진다. 브랜드 filter 문자열을 이스케이프한다. 시그니처 변화는 없다.

- [x] **Step 1: 실패하는 테스트 작성** - `ParseSiteTest.test_raises_clear_error_when_page_has_no_embedded_config`

```python
with self.assertRaisesRegex(RuntimeError, "검색 설정"):
    scrape.parse_site("KR", "<html></html>", URL)
```

- [x] **Step 2: 실패 확인** - Run: 테스트 명령. Expected: `AttributeError`로 FAIL
- [x] **Step 3: 구현하고 통과 확인** - `parse_site`에서 `match`가 없으면 `RuntimeError`를 던진다. Expected: PASS
- [x] **Step 4: 실패하는 테스트 작성** - `CollectTest.test_raises_clear_error_when_brand_facet_is_missing`

```python
fetcher = ScriptedFetcher((200, {"hits": [], "nbHits": 0, "facets": {}}))
with self.assertRaisesRegex(RuntimeError, "브랜드"):
    scrape.collect(site_config(), fetcher, "t", pause=lambda seconds: None)
```

- [x] **Step 5: 실패 확인** - Expected: `KeyError`로 FAIL
- [x] **Step 6: 구현하고 통과 확인** - `collect`에서 `facets["brand"]`가 없으면 `RuntimeError`를 던진다. Expected: PASS
- [x] **Step 7: 실패하는 테스트 작성** - `CollectTest.test_brand_name_starting_with_dash_is_escaped`. `FakeAlgolia([hit("m1", "-BRAND", 1000)])`로 `collect`하면 `m1`이 돌아오고 `fake.bodies[1]["facetFilters"] == [["brand:\\-BRAND"]]`다. `FakeAlgolia`는 값을 비교하기 전에 `\`를 되돌린다.
- [x] **Step 8: 실패 확인** - Expected: 이스케이프 없음으로 FAIL
- [x] **Step 9: 구현하고 통과 확인** - 브랜드 filter를 만들 때 사이트와 같이 `:-`를 `:\-`로 바꾼다. Expected: PASS
- [x] **Step 10: 회귀 방지 테스트 추가** - `StoreTest.test_store_keeps_previous_rows_when_model_id_is_duplicated`. 기존 4행을 넣은 뒤 `model_id`가 같은 두 행을 저장하면 `sqlite3.IntegrityError`가 나고 기존 4행은 그대로다. 현재 구현으로 이미 통과한다.
- [x] **Step 11: 테스트 전체 통과 확인** - Expected: `Ran 23 tests`, `OK`

### Task 7: 브랜드 단일값 전제 검증

최종 검토의 Important 1 반영이다. 브랜드가 없는 상품은 어떤 브랜드 조회에도 잡히지 않아 "전체 상품"에서 조용히 빠지고, 브랜드가 둘인 상품은 두 번 잡혀 10분 뒤 `store`에서 원시 `IntegrityError`가 난다.

**Files:**

- Modify: `src/duoc_hoi/decathlon/scrape.py` (`collect`)
- Test: `tests/test_decathlon_scrape.py` (`FakeAlgolia`, `CollectTest`)

**Interfaces:**

- Changes: 시그니처 변화는 없다. `collect`가 브랜드 집계 합계와 검색 index 전체 건수(`nbHits`)가 다르면 `RuntimeError`를 던진다.
- Changes: `FakeAlgolia`가 없는 속성과 리스트 속성을 Algolia처럼 다룬다.

- [x] **Step 1: 실패하는 테스트 작성** - `CollectTest.test_raises_when_a_product_has_no_brand`: 브랜드가 없는 상품이 있으면 오류 메시지에 "전체 건수"가 들어간다. `test_raises_when_a_product_has_two_brands`: 브랜드가 `["A", "B"]`인 상품도 같다.
- [x] **Step 2: 실패 확인** - Expected: 둘 다 `AssertionError: RuntimeError not raised`
- [x] **Step 3: 구현하고 통과 확인** - `collect`가 첫 요청 응답의 `nbHits`와 `sum(brands.values())`를 비교한다. Expected: PASS
- [x] **Step 4: 테스트 전체 통과 확인** - Expected: `Ran 25 tests`, `OK`
- [x] **Step 5: 실제 두 사이트 확인** - 실제 `collect` 코드 경로를 두 번째 요청 직전까지 실행한다. Expected: 한국 5,337 = 5,337, 베트남 7,314 = 7,314 (`exhaustiveFacetsCount` true)

### Task 8: 저장소 구조 정리

테스트를 소스에서 분리하고 DB를 결과물로 관리하기 위해 Vesper-X와 같은 구조로 옮겼다. 사용자가 테스트 위치와 SQLite 추적 여부를 지적해서 시작했다.

**Files:**

- Move: `decathlon/scrape.py`, `decathlon/fetchers.py` -> `src/duoc_hoi/decathlon/`
- Move: `decathlon/test_scrape.py` -> `tests/test_decathlon_scrape.py`
- Move: `decathlon/decathlon.sqlite` -> `data/decathlon.sqlite`
- Create: `pyproject.toml`, `uv.lock`, `.python-version`, `src/duoc_hoi/__init__.py`, `src/duoc_hoi/decathlon/__init__.py`, `.gitignore`

**Interfaces:**

- Changes: 테스트는 `from duoc_hoi.decathlon import scrape`로 가져온다. `main`은 `from .fetchers import BrowserFetcher`로 가져온다.
- Changes: `DB_PATH`는 프로젝트 루트의 `data/decathlon.sqlite`다. PEP 723 인라인 의존성 선언은 `pyproject.toml`로 옮겼다.
- Decision: DB 파일은 git이 추적하지 않는다. 클라우드 사본은 `dev:sqlite-d1-sync` 스킬로 D1 `shopping-db`에 통째 복제한다(사용자가 R2 대신 D1을 택했다). 선택·메모 테이블이 생기면 소스 테이블만 동기화하도록 바꾼다(미설계).

- [x] **Step 1: 파일 이동과 import 변경** - 위 경로로 옮기고 import와 `DB_PATH`를 고친다.
- [x] **Step 2: 테스트** - Run: `uv run pytest`. Expected: `25 passed`
- [x] **Step 3: 실제 실행** - Run: `uv run python -m duoc_hoi.decathlon.scrape`. Expected: 종료 코드 0, `DB: /Users/crong/git/shopping/data/decathlon.sqlite`
- [x] **Step 4: D1 복제** - D1 DB `shopping-db`는 `wrangler d1 create shopping-db`로 만들고 설정은 git 밖의 `~/.config/shopping/d1-sync.toml`에 둔다. Run: `dev:sqlite-d1-sync` 스킬의 `sqlite_d1_sync.py --config ~/.config/shopping/d1-sync.toml --direction local-to-d1`. Expected: 테이블별 건수를 확인하고 `yes`를 입력한 뒤 `Verified: D1 shopping-db`. 2026-12-20 결과: `fx_rate` 1행, `product` 12,651행 복제, D1 조회로 건수·환율·등급 분포가 로컬과 같음을 확인

### Task 9: 환율 조회와 사기 좋은 판정

사용자가 "싸다 비싸다는 환율에 따라서 많이 달라지니 실행할 때마다 환율을 가져오라"고 정정했고, 선은 "한국보다 10% 이상 싼 것"으로 골랐다. 같은 작업 중에 in-page fetch가 멈춘 채 끝나지 않아 수집이 15분 넘게 멈춘 일이 있어 timeout도 넣었다.

**Files:**

- Modify: `src/duoc_hoi/decathlon/scrape.py`, `src/duoc_hoi/decathlon/fetchers.py`
- Test: `tests/test_decathlon_scrape.py`

**Interfaces:**

- Produces: `parse_rates(payload: dict) -> dict`는 `{"usd_krw", "usd_vnd"}`를 돌려준다. `fetch_rates() -> dict`
- Changes: `store(db_path: Path, rows: list[dict], rates: dict) -> None`. `rates`는 `captured_at`, `usd_krw`, `usd_vnd`를 가진다.
- Produces: 테이블 `fx_rate`(한 행), view `worth_buying`, `price_comparison`의 `vn_price_krw` 열
- Changes: `BrowserFetcher.post_json(url, headers, body, timeout_ms: int = 60000)`

- [x] **Step 1: 실패하는 테스트 작성** - `ParseRatesTest` 2개, `StoreTest.test_stores_the_exchange_rate_used_for_this_run`, `StoreTest.test_worth_buying_lists_items_at_least_10_percent_cheaper_in_won`. 환율이 1 USD = 1,000 KRW = 10,000 VND일 때 한국 1,000원·베트남 8,000동인 제품은 `vn_price_krw` 800, `krw_saved` 200, `cheaper_pct` 20.0으로 들어가고, 4% 싼 제품과 베트남에만 있는 제품은 빠진다.
- [x] **Step 2: 실패 확인** - Expected: `store() takes 2 positional arguments but 3 were given` 5개, `parse_rates` 없음 2개
- [x] **Step 3: 구현하고 통과 확인** - Expected: `29 passed`
- [x] **Step 4: fetch timeout 검증** - 응답하지 않는 로컬 서버에 `timeout_ms=1000`으로 `post_json`을 부른다. Expected: `status=0`, 약 1초, `TimeoutError: signal timed out`
- [x] **Step 5: 실제 실행** - Run: `uv run python -m duoc_hoi.decathlon.scrape`. Expected: 종료 코드 0, 요약 줄에 `사기 좋은 제품(한국보다 10% 이상 싼 것) N개, 1 USD = … KRW = … VND`. 2026-12-20 04:05 결과: 한국 5,337 / 베트남 7,314 / 양쪽 모두 4,146 / 사기 좋은 2,893개, 1 USD = 1,343.96 KRW = 26,026.4 VND, 192초, 재시도 0회

### Task 10: 사기 좋은 등급

사용자가 "10% 이상, 20% 이상, 30% 이상, 40% 이상, 50% 이상으로 1, 2, 3, 4, 5 등급을 매기자"고 요청했다.

**Files:**

- Modify: `src/duoc_hoi/decathlon/scrape.py` (`SCHEMA`의 `worth_buying`)
- Test: `tests/test_decathlon_scrape.py`

**Interfaces:**

- Changes: `worth_buying`에 `grade` 열이 생긴다. 싼 비율을 소수 첫째 자리까지 반올림해 10으로 나눈 몫이고 5가 최대다.

- [x] **Step 1: 실패하는 테스트 작성** - `StoreTest.test_worth_buying_grade_steps_up_every_10_percent`. 정확히 20% 싼 제품은 2등급, 99% 싼 제품은 5등급이다.
- [x] **Step 2: 실패 확인** - Expected: `sqlite3.OperationalError: no such column: grade`
- [x] **Step 3: 구현하고 통과 확인** - Expected: `30 passed`
- [x] **Step 4: 기존 DB 반영** - `executescript(SCHEMA)`로 view만 다시 만든다. 데이터는 그대로다. Expected: 등급별로 653 / 760 / 727 / 483 / 270건, 합계 2,893

### Task 11: 프로젝트 이름 변경

사용자가 `shopping`이라는 이름이 애매하다고 지적했다. 최종 목적이 "인터넷으로 조회가 가능한 이런저런 것들을 크롤링하는 것"이라 이름에 `shopping`이나 `vietnam`을 넣지 않기로 했다. 베트남어 "được hời"(이득 보고 사다, 사기 좋다)에서 따와 성조를 뺀 `duoc-hoi`로 정했고, 설명에는 성조 포함의 `được hời`를 적는다.

**Files:**

- Move: `src/shopping/` -> `src/duoc_hoi/` (`git mv`)
- Modify: `pyproject.toml`, `uv.lock`, `tests/test_decathlon_scrape.py`, `src/duoc_hoi/__init__.py`, `src/duoc_hoi/decathlon/scrape.py`
- 범위 밖: 폴더 이름 `~/git/shopping`, D1 DB 이름 `shopping-db`, 설정 폴더 `~/.config/shopping/`

**Interfaces:**

- Changes: 패키지 이름이 `shopping`에서 `duoc_hoi`로 바뀐다. 테스트는 `from duoc_hoi.decathlon import scrape`, 실행은 `uv run python -m duoc_hoi.decathlon.scrape`이다.

- [x] **Step 1: 리팩터링 전 테스트** - Run: `uv run pytest`. Expected: `30 passed`
- [x] **Step 2: 이름 변경** - `git mv`로 패키지 폴더를 옮기고 import·설정·문서의 이름을 바꾼 뒤 `uv sync`로 `uv.lock`을 갱신한다.
- [x] **Step 3: 리팩터링 후 테스트** - Run: `uv run pytest`. Expected: `30 passed`
- [x] **Step 4: 옛 이름 잔재 확인** - 코드와 설정에서 `shopping.decathlon`, `src/shopping`이 더 없어야 한다.

### Task 12: 이상치 걸러내기

"여성 운동화 RR70"의 한국 가격이 5,100,000원으로 올라가 99% 싼 5등급 1위에 있었다. 두 사이트에 모두 있는 4,146개의 "한국 가격 ÷ 베트남 원화 환산 가격"을 보면 최대가 123.6배(RR70)이고 다음이 5.1배라, 10배를 선으로 하면 하나만 걸린다.

**Files:**

- Modify: `src/duoc_hoi/decathlon/scrape.py` (`SCHEMA`의 `worth_buying`)
- Test: `tests/test_decathlon_scrape.py`

**Interfaces:**

- Changes: `worth_buying`의 조건에 `vn_price_krw * 10 >= kr_price`가 추가된다. 걸러낸 제품은 `price_comparison`에 그대로 남는다.

- [x] **Step 1: 실패하는 테스트 작성** - `StoreTest.test_worth_buying_drops_items_whose_korean_price_is_over_ten_times_the_vietnamese_price`. 정확히 10배인 제품은 들어가고 11.1배인 제품은 빠진다. 기존 등급 테스트의 99% 싼 제품은 새 규칙에 걸려 60% 싼 제품으로 바꿨다.
- [x] **Step 2: 실패 확인** - Expected: 2개 FAILED (11.1배 제품이 목록에 남음, `korea_absent` 없음)
- [x] **Step 3: 구현하고 통과 확인** - Expected: `32 passed`
- [x] **Step 4: 기존 DB 반영** - `executescript(SCHEMA)`로 view만 다시 만든다. Expected: 사기 좋은 2,893개에서 2,892개로 줄고 RR70은 없다

### Task 13: 한국에 없는 제품 목록

사용자가 "한국에 없는 제품이 오히려 더 희소성이 있어서 좋다"고 해서 사기 좋은 목록에 함께 두기로 했다.

**Files:**

- Modify: `src/duoc_hoi/decathlon/scrape.py` (`SCHEMA`)
- Test: `tests/test_decathlon_scrape.py`

**Interfaces:**

- Produces: view `korea_absent`. 열은 `model_id`, `super_model_id`, `brand`, `vn_name`, `vn_price`, `vn_price_krw`, `vn_price_before_discount`, `vn_discount_amount`, `vn_discount_pct`, `vn_availability`, `vn_url`이다.

- [x] **Step 1: 실패하는 테스트 작성** - `StoreTest.test_korea_absent_lists_buyable_items_missing_in_korea`. 베트남 재고가 있거나 일부 있는 제품만 들어가고, 재고가 없는 제품과 한국에도 있는 제품은 빠진다.
- [x] **Step 2: 구현하고 통과 확인** - Expected: `32 passed`
- [x] **Step 3: 기존 DB 반영** - Expected: 2,717건 (재고 있음 2,372 + 일부 있음 345)
