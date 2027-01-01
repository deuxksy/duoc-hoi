---
type: Explanation
title: 시스템 아키텍처
description: "로컬 수집 → D1 → 환율 Cron Worker → Pages + Cache API 전체 구조와 조회 흐름"
tags: [architecture, cloudflare, d1, pages]
status: draft
---

# 시스템 아키텍처

- [전체 구조도](#전체-구조도)
- [상품 수집 파이프라인](#상품-수집-파이프라인)
- [웹 조회 · 캐시 자동 갱신 흐름](#웹-조회--캐시-자동-갱신-흐름)
- [DB 테이블 관계](#db-테이블-관계-shopping-db)
- [설계 포인트](#설계-포인트)

로컬에서 수집한 데카트론·약국 상품 데이터를 Cloudflare D1(`shopping-db`)에 올리고, 매일 KST 06:00 환율 Cron Worker(`duoc-hoi-fx`)와 Pages Function + Cache API(`caches.default`)로 서빙하는 구조입니다.

## 전체 구조도

```mermaid
graph TB
    subgraph Local[로컬 - 수동 수집]
        ALG[데카트론 KR · VN - Chrome과 Algolia]
        SCRAPE[scrape.py - mise run decathlon]
        SQLITE[로컬 SQLite decathlon.sqlite - product · product_image · fx_rate · catalog]
        ALG --> SCRAPE --> SQLITE
    end

    FXAPI[v6.exchangerate-api.com - USD 기준 166개 통화]
    FXAPI --> SCRAPE

    subgraph CF[Cloudflare]
        CRON[Cron Worker duoc-hoi-fx - 매일 오전 6시 KST]
        D1[D1 - shopping-db - product · product_image · catalog · fx_rate]
        CACHE[Cache API caches.default - 7일 TTL]
        WEB[Pages Function - duoc-hoi.zzizily.com]

        FXAPI -->|166개 통화 JSON| CRON
        CRON -->|일 단위 INSERT - 하루 1줄| D1
        WEB <-->|1단계 환율과 상품 시각 및 보조 테이블 확인 · 3단계 MISS 시 브랜드와 상품과 이미지와 별점 조회| D1
        WEB <-->|2단계 v는 렌더링 버전과 상품 시각과 환율 시각 키 · HIT 시 즉시 반환| CACHE
    end

    SQLITE -.->|Push - 상품과 이미지와 별점과 카탈로그와 비교 view| D1
    D1 -.->|Pull - fx_rate 이력 - mise run pull-fx| SQLITE
    USER[사용자 브라우저] <-->|HTML - 브라우저 1분 캐시| WEB
```

## 상품 수집 파이프라인

```mermaid
graph LR
    FX[최신 환율 조회] --> SITE[Chrome에서 양국 검색 설정 읽기]
    SITE --> FETCH[브랜드와 가격 범위별 조회]
    FETCH --> CHECK[양국 수집 건수 검증]
    CHECK --> PRODUCT[나라별 상품 원본과 이미지 저장]
    PRODUCT --> CATALOG[모델별 웹 카탈로그 생성]
    PRODUCT -->|push-catalog| D1[Cloudflare D1]
    CATALOG -->|push-catalog| D1
```

1. [scrape.py](../../../src/duoc_hoi/decathlon/scrape.py)의 `main()`이 환율을 먼저 조회합니다. 그런 다음 [BrowserFetcher](../../../src/duoc_hoi/decathlon/fetchers.py)로 한국·베트남 홈페이지를 열고 `__NEXT_DATA__`에서 각 나라의 Algolia 검색 설정을 읽습니다.
2. `collect()`는 브랜드 집계가 전체 건수와 일치하는지 확인하고, 브랜드별로 최대 250건씩 조회합니다. 큰 브랜드는 가격 범위로 나눕니다. 각 요청의 반환 건수와 수집 완료 후 전체 건수를 확인합니다. 분할 방식과 재시도 배경은 [가격 비교 설계](./price-comparison-design.md)에 설명합니다.
3. `store()`는 양국 수집이 끝나면 `product`와 `product_image`에 수집 결과를 저장합니다. 이어서 양국 상품을 `model_id`로 비교한 결과를 바탕으로 `catalog`를 재생성합니다. 당일 환율 갱신도 같은 트랜잭션에 포함되므로 저장 중 실패하면 이전 데이터가 유지됩니다.
4. [sync.py](../../../src/duoc_hoi/decathlon/sync.py)의 `push-catalog`로 운영 D1에 게시합니다. 상품 목록에서는 `product_image`의 한국 대표 이미지 URL을 먼저 쓰고, 없으면 베트남 URL을 씁니다.

### 수집 상품과 웹 카탈로그

| 데이터 | 한 행의 기준 | 역할 |
| :--- | :--- | :--- |
| `product` | 국가와 모델 ID `(country, model_id)` | 각 나라에서 수집한 상품명, 현지 가격, 판매 상태를 보관합니다. |
| `product_image` | 국가와 모델 ID `(country, model_id)` | 각 나라의 대표 이미지 URL을 보관합니다. |
| `product_review` | 국가와 모델 ID `(country, model_id)` | 각 데카트론 사이트의 평균 별점과 리뷰 수를 보관합니다. |
| `catalog` | 모델 ID `model_id` | 양국 상품을 한 행에 묶고 전체 비교, 구매 추천, 한국 미판매 목록을 조회할 기준을 제공합니다. |

예를 들어 같은 모델이 두 나라에서 판매되면 `product`에 한국 행과 베트남 행이 각각 생기고, `catalog`에는 두 나라의 가격을 담은 비교 행 하나가 생깁니다. `model_id`는 색상까지 같은 모델을 식별하며, `super_model_id`는 색상이 다른 모델을 같은 제품군으로 묶습니다.

- **전체 비교**는 한 나라에서만 판매하는 모델을 포함해 수집된 모든 모델을 보여 줍니다.
- **구매 추천**은 양국 가격이 있는 모델 중, 최신 환율로 환산한 베트남 가격이 한국 가격보다 10% 이상 싼 모델을 보여 줍니다. 한국 가격이 베트남 환산가의 10배를 넘는 경우는 제외합니다.
- **한국 미판매**는 한국 목록에는 없고 베트남에서 구매할 수 있는 모델을 보여 줍니다.

카탈로그는 양국 현지 가격의 비율과 한국 미판매 여부를 보관합니다. 웹은 조회 시 최신 환율을 적용해 구매 추천 대상을 고릅니다. 환율이 갱신되면 상품을 다시 수집하지 않아도 추천 대상이 달라질 수 있습니다.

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
    Web->>D1: 최신 환율, 상품 수집 시각, 이미지 테이블 유무 조회
    D1-->>Web: 환율, 상품 수집 시각, 이미지 테이블 유무
    Web->>Cache: 캐시 조회 (탭 + 검색어 + 브랜드 + 정렬 + 페이지 + 버전)

    alt 캐시 HIT (상품·환율 시각 동일)
        Cache-->>Web: 저장된 HTML
        Web-->>User: HTML 즉시 반환
    else 캐시 MISS (첫 접속 또는 새 상품/환율 반영)
        Web->>D1: catalog 인덱스 및 국가별 이미지 조회
        D1-->>Web: 현재 페이지의 상품 및 이미지 URL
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

    product_image {
        TEXT country PK
        TEXT model_id PK
        TEXT image_url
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

    product ||--o| product_image : "나라별 대표 이미지"
    catalog ||..|{ product : "model_id로 연결되는 국가별 원본 행"
```

## 설계 포인트

- **테이블별 원본과 동기화 방향 분리**:
  - `product`, `product_image`, `catalog`, view: 로컬이 원본 → `mise run push-catalog`로 D1에 올립니다 (`fx_rate` 이력은 건드리지 않음).
  - `fx_rate`: D1이 원본 → `duoc-hoi-fx` Cron Worker가 매일 KST 06:00에 기록하고, `mise run pull-fx`로 로컬에 내려받아 병합합니다.
  - `pharmacy_product`, `pharmacy_pair`, `pharmacy_compare` view: 로컬이 원본 → `mise run push-pharmacy`로 D1에 올립니다 (`fx_rate` 이력은 건드리지 않음). 데카트론과 같은 SQLite 파일에 살고, 사람이 짝지은 페어 단위로 발키리·하나약국·메딕10·Long Châu·팜시티를 수집합니다. `mise run start`는 두 수집과 두 push를 차례로 돌립니다.
- **`catalog`에 환산 금액 대신 `vn_kr_ratio`만 저장**: 환율이 바뀌어도 `catalog` 8,500여 행을 다시 계산·저장할 필요가 없습니다. `fx_rate` 1줄만 갱신하면 되고, 웹은 화면에 표시할 25건만 최신 환율로 계산합니다.
- **D1 사용량 최소화**:
  - 캐시 HIT는 저장된 HTML을 반환합니다. 탭, 검색어, 브랜드, 정렬, 페이지에 렌더링 버전과 상품·환율 시각을 더해 캐시 키를 구성합니다.
  - 캐시 MISS에서는 탭에 해당하는 브랜드 목록을 조회하고, 선택한 브랜드와 정렬을 적용해 상품 페이지와 국가별 이미지·별점을 가져옵니다.
  - 일일 환율 Cron: 매일 KST 06:00(`0 21 * * *` UTC) `fx_rate` **1행 upsert** (전체 166개 통화 `rates_json` 이력 보존)
