# 시스템 아키텍처

로컬에서 수집한 데카트론 상품 데이터를 Cloudflare D1(`shopping-db`)에 올리고, 매일 KST 06:00 환율 Cron Worker(`duoc-hoi-fx`)와 Pages Function + Cache API(`caches.default`)로 서빙하는 구조입니다.

## 전체 구조도

```mermaid
flowchart TB
    subgraph Local["로컬 (수동 수집)"]
        ALG["데카트론 KR · VN (Chrome + Algolia)"]
        SCRAPE["scrape.py (mise run start)"]
        SQLITE["data/decathlon.sqlite (product · fx_rate · catalog)"]
        ALG --> SCRAPE --> SQLITE
    end

    FXAPI["v6.exchangerate-api.com (USD 기준 166개 통화)"]
    FXAPI --> SCRAPE

    subgraph CF["Cloudflare"]
        CRON["Cron Worker (duoc-hoi-fx · 매일 KST 06:00)"]
        D1[("D1: shopping-db (product · catalog · fx_rate)")]
        CACHE[("Cache API (caches.default · 7일 TTL)")]
        WEB["Pages Function (duoc-hoi.zzizily.com)"]

        FXAPI -->|"166개 통화 JSON"| CRON
        CRON -->|"일 단위 INSERT (하루 1줄)"| D1
        WEB <-->|"1) fx_rate + product 시각 2줄 / 3) MISS 시 catalog ~26줄"| D1
        WEB <-->|"2) v=product시각+환율시각 키 (HIT 시 즉시 반환)"| CACHE
    end

    SQLITE -.->|"Push: product · catalog · view (mise run push-catalog)"| D1
    D1 -.->|"Pull: fx_rate 이력 (mise run pull-fx)"| SQLITE
    USER["사용자 브라우저"] <-->|"HTML (브라우저 1분 캐시)"| WEB
```

## 웹 조회 · 캐시 자동 갱신 흐름

```mermaid
sequenceDiagram
    actor User as 사용자
    participant Web as Pages Function
    participant D1 as D1 (shopping-db)
    participant Cache as Cache API (7일)
    participant Cron as Cron Worker (KST 06:00)

    Note over Cron,D1: 매일 오전 6시 (KST)
    Cron->>D1: fx_rate 당일 166개 통화 JSON INSERT (새 captured_at)

    Note over User,Cache: 사용자가 웹 접속
    User->>Web: GET /?tab=deals
    Web->>D1: 최신 fx_rate 1줄 + product 시각 1줄 조회 (총 2줄)
    D1-->>Web: fx_rate(captured_at, rates_json) + product(captured_at)
    Web->>Cache: 캐시 조회 (key: tab + q + page + v=product시각+환율시각)

    alt 캐시 HIT (상품·환율 시각 동일)
        Cache-->>Web: 저장된 HTML
        Web-->>User: HTML 즉시 반환 (DB 총 2줄 읽기)
    else 캐시 MISS (첫 접속 또는 새 상품/환율 반영)
        Web->>D1: catalog 인덱스 조회 (vn_kr_ratio 범위, ~26줄)
        D1-->>Web: 상품 25건 (현지 통화)
        Web->>Web: 25건만 최신 환율로 원화·절감액 계산 후 HTML 렌더링
        Web--)Cache: HTML 저장 (7일 TTL, waitUntil)
        Web-->>User: 새 가격 HTML 반환
    end
```

## DB 테이블 관계 (`shopping-db`)

```mermaid
erDiagram
    product {
        TEXT country PK "KR | VN"
        TEXT model_id PK
        TEXT captured_at
        TEXT brand
        TEXT name
        REAL price "현지 통화 원본"
        TEXT availability
    }

    catalog {
        TEXT model_id PK
        TEXT brand
        REAL kr_price "원화"
        REAL vn_price "동"
        TEXT display_name "idx_catalog_all"
        REAL vn_kr_ratio "vn_price / kr_price (idx_catalog_deals)"
        INTEGER is_korea_absent "idx_catalog_vietnam"
    }

    fx_rate {
        TEXT rate_date PK "KST YYYY-MM-DD"
        TEXT captured_at "캐시 버전 키"
        TEXT rates_json "USD 기준 166개 통화 JSON"
    }

    product ||--o| catalog : "store() 시 사전 계산"
```

## 설계 포인트

- **테이블별 원본과 동기화 방향 분리**:
  - `product`, `catalog`, view: 로컬이 원본 → `mise run push-catalog`로 D1에 올립니다 (`fx_rate` 이력은 건드리지 않음).
  - `fx_rate`: D1이 원본 → `duoc-hoi-fx` Cron Worker가 매일 KST 06:00에 기록하고, `mise run pull-fx`로 로컬에 내려받아 병합합니다.
- **`catalog`에 환산 금액 대신 `vn_kr_ratio`만 저장**: 환율이 바뀌어도 `catalog` 8,500여 행을 다시 계산·저장할 필요가 없습니다. `fx_rate` 1줄만 갱신하면 되고, 웹은 화면에 표시할 25건만 최신 환율로 계산합니다.
- **D1 사용량 최소화**:
  - 캐시 HIT: `fx_rate` 1행 + `product` 1행 **총 2행 읽기** (환율 갱신과 상품 업로드 모두 캐시 키 `v=<product시각>_<환율시각>`이 달라져 수동 퍼지 없이 자동 무효화)
  - 캐시 MISS (일반 페이징): `catalog` 정렬/부분 인덱스(`idx_catalog_all`, `idx_catalog_deals`, `idx_catalog_vietnam`)로 **~26행 읽기**
  - 일일 환율 Cron: 매일 KST 06:00(`0 21 * * *` UTC) `fx_rate` **1행 upsert** (전체 166개 통화 `rates_json` 이력 보존)
