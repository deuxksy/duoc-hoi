# duoc-hoi Common Rules

모든 AI agent 공통 rule. Vendor 별 rule은 각 root file에 둔다.

- [Commands](#commands)
- [Architecture](#architecture)
- [Conventions](#conventions)
- [Gotchas](#gotchas)

## Commands

| 작업 | Command |
| :--- | :--- |
| 도구 설치 | `mise install --locked` |
| 의존성 동기화 | `mise run setup` |
| Test 전체 | `mise run test` |
| Test 1개 | `mise run test -- tests/test_decathlon_scrape.py::SearchTest::test_returns_data_on_200` |
| 이름으로 선택 | `mise run test -- -k PriceRanges` |
| 전체 수집 | `mise run start` |
| 로컬 DB 백업 | `mise run backup` |
| D1 환율 이력 내려받기 | `mise run pull-fx` |
| 로컬 상품·catalog D1 올리기 | `mise run push-catalog` |
| 웹(Pages) 배포 | `mise run deploy-web` |
| 환율 Cron Worker 배포 | `mise run deploy-fx` |
| 로컬 DB 무결성 검사 | `mise run check-db` |
| 프로젝트 정보 | `mise run info` |
| 버전 조회·변경 | `mise run version` / `mise run version -- --bump patch` |

Lint·typecheck 도구는 미설정. 도입 시 이 표를 갱신한다.

Test는 1초 미만에 끝난다. 전체 수집은 Google Chrome이 필요하고 약 10분 걸린다. 임의로 실행하지 않고 사용자가 요청할 때만 돌리며, 동작 확인은 unit test로 한다.

## Architecture

인터넷에서 조회한 정보를 수집해 DB로 쌓는 프로젝트다. 첫 주제는 베트남 여행 쇼핑이다. 소스 사이트마다 `src/duoc_hoi/<소스>/` package 하나를 두고, 현재 소스는 데카트론 하나다.

- `src/duoc_hoi/decathlon/scrape.py` — 순수 logic: 검색 설정 해석(`parse_site`), 조회 분할(`collect`), 재시도(`search`), 저장(`store`). `playwright`는 `main()` 안에서만 import한다.
- `src/duoc_hoi/decathlon/fetchers.py` — `BrowserFetcher`: 실제 Chrome(Playwright `channel="chrome"`)을 한 번 띄워 page를 재사용한다. HTML 문서와 Algolia 호출만 받고, 검색 요청은 열어둔 page 안의 `fetch`로 보낸다.
- `src/duoc_hoi/decathlon/sync.py` — 로컬 SQLite ↔ Cloudflare D1 테이블 단위 동기화(`pull-fx`, `push-catalog`).
- `web/functions/index.js` — Cloudflare Pages Function: `catalog` 인덱스 조회, JS 원화 환산, 7일 Cache API(`caches.default`, `product`+`fx_rate` 2줄 버전 키).
- `worker/index.js` — Cloudflare Cron Worker(`duoc-hoi-fx`): 매일 KST 06:00(`0 21 * * *` UTC) 전체 통화 환율을 `fx_rate`에 일 단위 upsert.
- `tests/test_decathlon_scrape.py`, `tests/test_decathlon_sync.py` — `unittest` class를 pytest로 실행한다. Browser·JS 계층은 pytest 대상이 아니다.

Pipeline: `main` → `fetch_rates`(환율) → `BrowserFetcher.html`(홈페이지) → `parse_site` → `collect`(brand별 `search`) → `to_product` → `store` → `catalog` + view 3개

### 수집

한국(`KR`)과 베트남(`VN`) 사이트는 같은 Next.js platform이고, 목록은 나라별 Algolia 검색 index에서 온다. 검색용 공개 key와 index 이름은 코드에 넣지 않고 홈페이지 HTML의 `__NEXT_DATA__`에서 실행 시점에 읽는다.

- 검색 API는 한 번의 query에 1,000건까지 주고, 그보다 많으면 오류 없이 잘라서 돌려준다. 1,000건 응답은 회선 상태에 따라 끊길 수 있어 수집은 한 번에 250건(`PAGE_SIZE`)씩 받는다. `hits_of`가 `nbHits`와 건수가 다르면 중단한다.
- 상품마다 brand가 하나라는 전제로 brand별로 나눠 조회하면 전체를 빠짐없이 겹치지 않게 덮는다. 250건이 넘는 brand는 `price_ranges`가 가격 범위로 더 나눈다.
- Brand가 없거나 둔 상품은 누락·중복을 만든다. Brand 집계 합계가 index 전체 건수와 다르면 조회 전에 중단하고, 수집 뒤 건수가 다르면 중단한다. 조용히 넘기지 않는다.
- 나라 간 비교의 key는 `model_id`(색상까지 같은 상품)다. `super_model_id`는 색상이 다른 제품군을 묶는다.

### 저장

DB는 `data/decathlon.sqlite`(git 제외)다. Table 3개와 view 3개가 `scrape.py`의 DDL 상수(`PRODUCT_DDL`, `FX_RATE_DDL`, `VIEWS_DDL`, `CATALOG_DDL` → `SCHEMA`)에 정의돼 있고 `store()`가 매 실행 때 적용한다. Schema를 바꾸려면 해당 DDL 상수를 고친다.

| 이름 | 종류 | 역할 |
| :--- | :--- | :--- |
| `product` | table | 나라별 상품 한 행. 기본 키 `(country, model_id)` |
| `fx_rate` | table | 일 단위(KST `rate_date` 기본 키) 환율 이력. API가 제공하는 전체 통화(약 166개)를 `rates_json` 컬럼에 JSON 그대로 저장하고 필요 시 파싱한다 |
| `price_comparison` | view | 양국의 `model_id` 합집합에 한국·베트남 상품을 각각 LEFT JOIN. 베트남 판매가를 원화로 환산한 `vn_price_krw`를 더한다 |
| `worth_buying` | view | 양쪽에 있고 `vn_price_krw`가 한국 판매가보다 10% 이상 싼 제품. `grade`는 싼 비율 10%마다 1씩 올라 최대 5다 |
| `korea_absent` | view | 베트남에서 살 수 있지만 한국 사이트에는 없는 제품. 등급은 없다 |
| `catalog` | table | 웹 조회용 사전 계산 table. 환산 금액은 두지 않고 현지 통화·`vn_kr_ratio`(`vn_price / kr_price`)와 탭별 정렬 index(`idx_catalog_all`, `idx_catalog_deals`, `idx_catalog_vietnam`)만 둔다. `store()`가 채운다 |

`store()`은 두 사이트 수집이 모두 끝난 뒤에야 불리고, `product`·`catalog` 교체와 당일 `fx_rate` upsert를 한 transaction으로 묶는다(`fx_rate`의 이전 날짜 이력은 유지). 수집이나 저장이 실패하면 기존 데이터가 그대로 남는다.

클라우드 사본은 Cloudflare D1의 `shopping-db`다. `product`·`catalog`·view는 로컬이 원본이라 `mise run push-catalog`로 D1에 올리고, `fx_rate`는 D1이 원본이라 `worker/`(`duoc-hoi-fx`)가 매일 KST 06:00(`0 21 * * *` UTC)에 기록하고 `mise run pull-fx`로 로컬에 병합한다.

## Conventions

- 금액은 각 사이트 현지 통화 그대로 저장하고 환산은 view와 웹 응답 계층(`web/functions/index.js`)에서만 한다. 환율은 매 실행마다 그 시점 값을 조회한다(고정 금지). 가져오지 못하면 수집을 시작하지 않는다.
- 한국 가격이 베트남 환산 가격의 10배를 넘는 제품은 데이터 오류로 보고 `worth_buying`에서 뺀다.
- 쇼핑몰 요청은 실제 Chrome 안에서만 보낸다. Proxy 순환, CAPTCHA 우회, header 꾸미기는 넣지 않는다. 환율 JSON API(`EXCHANGERATE_API_KEY` 설정 시 `v6.exchangerate-api.com`, 미설정 시 `open.er-api.com`)는 `scrape.py`에서 `urllib`로, `worker/index.js`에서 `fetch`로 부른다.
- Test는 network와 browser 없이 통과해야 한다. `scrape.py`는 fetcher를 `html`, `post_json`, `diagnostics` method만 쓰는 duck typing으로 다루고, test는 `FakeAlgolia`(검색 조건을 memory 상품 목록에 적용)과 `ScriptedFetcher`(정해진 응답을 차례로 반환)로 갈아 끼운다. 지연과 재시도 대기는 `pause`, `report` 인자로 주입받아 test에서 건너뛴다.
- 작업마다 설계(spec)와 구현 계획(plan)을 `docs/superpowers/specs/`, `docs/superpowers/plans/`에 `YYYY-MM-DD-<주제>` 이름으로 남긴다. 수집 설계의 배경과 알려진 문제는 `docs/superpowers/specs/2026-12-20-decathlon-kr-vn-price-compare-design.md`가 Source of Truth다.

## Gotchas

- `data/`는 git에 없고 `scrape.py`도 만들지 않는다. `mise run start`는 자동으로 `mkdir -p data`를 실행하지만, `scrape` 모듈을 직접 실행할 때는 `data/`가 없으면 약 10분 수집 뒤 `store()`에서 `unable to open database file`로 실패한다.
- `EXCHANGERATE_API_KEY`는 로컬 `.env`(git 제외, `mise.toml` 자동 로드)와 `worker/` Cloudflare Secret으로 관리하며 git에 커밋하지 않는다.
- `web/functions/index.js`와 `worker/index.js`는 `mise run test`(pytest)에 포함되지 않으므로 변경 시 Node 24로 별도 검증한다.
- `SCHEMA`를 바꿔도 기존 DB의 view는 다음 수집 실행 때까지 바뀌지 않는다. View 변경은 `StoreTest`처럼 임시 DB로 검증한다.
- `fx_rate`는 일 단위 이력을 쌓으므로 조회 시 항상 `ORDER BY rate_date DESC LIMIT 1`로 최신 행을 읽는다.
- 큰 응답은 회선 상태에 따라 중간에 끊긴다. 1,000건씩 받던 2026-12-25에는 재시도로도 넘기지 못해 수집이 중단됐고, 그래서 250건씩 받는다. 검색 요청은 60초 안에 끝나지 않으면 실패로 보고 3·10·30초 뒤 최대 세 번 다시 보낸다. stderr의 `검색 API 재시도`는 정상 동작이다.
- 저장소 폴더를 옮기거나 이름을 바꾸면 `.venv` 안의 script가 옛 경로를 남겨 `uv run`이 `Failed to spawn`으로 실패한다. `uv sync --reinstall`로 다시 설치한다.
