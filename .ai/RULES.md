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
| 전체 수집 + D1 반영 (데카트론·약국 수집 후 push-catalog·push-pharmacy) | `mise run start` |
| 데카트론만 수집 | `mise run decathlon` |
| 약국 수집 (발키리·하나약국·메딕10·Long Châu·팜시티) | `mise run pharmacy` |
| 웹 탭 스모크 (Node) | `mise run test-web` |
| 로컬 DB 백업 | `mise run backup` |
| D1 환율 이력 내려받기 | `mise run pull-fx` |
| 로컬 상품·catalog D1 올리기 | `mise run push-catalog` (`-- --dry-run`으로 미리 보기) |
| 로컬 약국 상품·페어 D1 올리기 | `mise run push-pharmacy` (`-- --dry-run`으로 미리 보기) |
| 웹(Pages) 배포 | `mise run deploy-web` |
| 환율 Cron Worker 배포 | `mise run deploy-fx` |
| 로컬 DB 무결성 검사 | `mise run check-db` |
| 프로젝트 정보 | `mise run info` |
| 버전 조회·변경 | `mise run version` / `mise run version -- --bump patch` |

Lint·typecheck 도구는 미설정. 도입 시 이 표를 갱신한다. `node`(`test-web`)와 `wrangler`(배포)는 `mise.toml`의 `[tools]`에 없어 전역 설치를 쓴다.

Test는 1초 미만에 끝난다. 전체 수집은 Google Chrome이 필요하고 약 10분 걸린다. 임의로 실행하지 않고 사용자가 요청할 때만 돌리며, 동작 확인은 unit test로 한다.

## Architecture

수집 파이프라인, 저장, 운영 DB 동기화 및 웹 조회 구조는 [시스템 아키텍처](../docs/okf/explanation/architecture.md)를 참조한다. 브랜드별 분할과 환율 처리의 배경은 [가격 비교 설계](../docs/okf/explanation/price-comparison-design.md)에 둔다.

- 소스 사이트마다 `src/duoc_hoi/<소스>/` package를 둔다. 상품 스키마를 변경할 때는 `scrape.py`의 DDL 상수를 수정한다.
- `playwright`는 수집기 `main()`에서 가져오는 브라우저 계층에 둔다. Browser·JS 계층은 pytest 대상이 아니다.

## Conventions

- 금액은 각 사이트 현지 통화 그대로 저장하고 환산은 view와 웹 응답 계층(`web/functions/index.js`)에서만 한다. 환율은 매 실행마다 그 시점 값을 조회한다(고정 금지). 가져오지 못하면 수집을 시작하지 않는다.
- 한국 가격이 베트남 환산 가격의 10배를 넘는 제품은 데이터 오류로 보고 `worth_buying`에서 뺀다.
- 약국(`pharmacy_compare`)은 양쪽 단량 가격이 있으면 싼 비율·등급을 단량(정·g·ml당) 기준으로 잰다(`basis`가 `unit`). 포장 수가 다른 ED약은 총가격 비교가 무의미하기 때문이다.
- 쇼핑몰 요청은 실제 Chrome 안에서만 보낸다. Proxy 순환, CAPTCHA 우회, header 꾸미기는 넣지 않는다. 환율 JSON API(`EXCHANGERATE_API_KEY` 설정 시 `v6.exchangerate-api.com`, 미설정 시 `open.er-api.com`)는 `scrape.py`에서 `urllib`로, `worker/index.js`에서 `fetch`로 부른다.
- Test는 network와 browser 없이 통과해야 한다. `scrape.py`는 fetcher를 `html`, `post_json`, `diagnostics` method만 쓰는 duck typing으로 다루고, test는 `FakeAlgolia`(검색 조건을 memory 상품 목록에 적용)과 `ScriptedFetcher`(정해진 응답을 차례로 반환)로 갈아 끼운다. 지연과 재시도 대기는 `pause`, `report` 인자로 주입받아 test에서 건너뛴다.
- 작업마다 설계(spec)와 구현 계획(plan)을 `docs/superpowers/specs/`, `docs/superpowers/plans/`에 `YYYY-MM-DD-<주제>` 이름으로 남긴다.
- `docs/okf/` 문서(hub `README.md`는 제외)에는 upstream OKF v0.3 frontmatter를 둔다. `type`은 Diátaxis 사분면 이름(Tutorial·How-to·Reference·Explanation)이고 필수다. root `index.md`와 `log.md`는 만들지 않는다. 본문 뜻이 바뀌면 `generated`를 적고, `verified`는 사람이 code와 대조한 뒤에만 `human:<id>`로 적는다. code에 있는데 문서에 없는 내용이 있으면 `status: draft`로 둔다. 고친 뒤 upstream `okf-generate` skill의 `validate.py`를 `docs/okf`에 실행해 error 0건을 확인한다.

## Gotchas

- `data/`는 git에 없고 `scrape.py`도 만들지 않는다. `mise run start`는 자동으로 `mkdir -p data`를 실행하지만, `scrape` 모듈을 직접 실행할 때는 `data/`가 없으면 약 10분 수집 뒤 `store()`에서 `unable to open database file`로 실패한다.
- `EXCHANGERATE_API_KEY`는 로컬 `.env`(git 제외, `mise.toml` 자동 로드)와 `worker/` Cloudflare Secret으로 관리하며 git에 커밋하지 않는다.
- `web/functions/index.js`와 `worker/index.js`는 `mise run test`(pytest)에 포함되지 않으므로 변경 시 `mise run test-web`(index.js 스모크)으로, worker는 Node 24로 별도 검증한다.
- `SCHEMA`를 바꿔도 기존 DB의 view는 다음 수집 실행 때까지 바뀌지 않는다. View 변경은 `StoreTest`처럼 임시 DB로 검증한다.
- `fx_rate`는 일 단위 이력을 쌓으므로 조회 시 항상 `ORDER BY rate_date DESC LIMIT 1`로 최신 행을 읽는다.
- 큰 응답은 회선 상태에 따라 중간에 끊긴다. 1,000건씩 받던 2026-12-25에는 재시도로도 넘기지 못해 수집이 중단됐고, 그래서 250건씩 받는다. 검색 요청은 60초 안에 끝나지 않으면 실패로 보고 3·10·30초 뒤 최대 세 번 다시 보낸다. stderr의 `검색 API 재시도`는 정상 동작이다.
- 저장소 폴더를 옮기거나 이름을 바꾸면 `.venv` 안의 script가 옛 경로를 남겨 `uv run`이 `Failed to spawn`으로 실패한다. `uv sync --reinstall`로 다시 설치한다.
- 쿠팡 상품 페이지는 실제 Chrome으로도 403(Access Denied)이라 소스로 쓰지 않는다. 발키리에 없는 한국 제품은 JSON-LD를 내는 독립 몰 상품 페이지를 `PairSide(url=...)`로 가리켜 받는다. 팜시티 앱의 voucher가는 웹에 노출되지 않아 웹가만 받는다.
