---
type: Reference
title: DB 스키마
description: 상품·이미지·별점·환율·카탈로그 테이블과 비교 view 사양
tags: [database, schema, sqlite, decathlon]
status: draft
sources:
  - id: schema-ddl
    resource: https://github.com/deuxksy/duoc-hoi/blob/main/src/duoc_hoi/decathlon/scrape.py
    title: decathlon SCHEMA 상수 (src/duoc_hoi/decathlon/scrape.py)
---

# DB 스키마

- [위치와 갱신](#위치와-갱신)
- [구조](#구조)
- [product](#product)
- [product_image](#product_image)
- [product_review](#product_review)
- [fx_rate](#fx_rate)
- [price_comparison](#price_comparison)
- [worth_buying](#worth_buying)
- [korea_absent](#korea_absent)
- [catalog](#catalog)
- [계산 규칙](#계산-규칙)

## 위치와 갱신

| 항목 | 값 |
| :--- | :--- |
| File | `data/decathlon.sqlite`. git에는 넣지 않는다 |
| 정의 | `src/duoc_hoi/decathlon/scrape.py`의 `SCHEMA` |
| 생성 | `store()`. 수집 실행이 두 나라 수집을 모두 마친 뒤에만 불린다 |
| View | 실행마다 지우고 다시 만든다 |
| 행 | 실행마다 `product`, `product_image`, `product_review`, `catalog`를 교체하고, `fx_rate`는 KST `rate_date` 기준으로 갱신해 이전 날짜 이력을 유지한다 |

## 구조

```mermaid
graph TD
  P[product] --> C[price_comparison]
  F[fx_rate] --> C
  C --> W[worth_buying]
  C --> K[korea_absent]
  C --> T[catalog]
  K --> T
```

테이블은 5개이고 비교 view는 3개다.[^schema-ddl]

| 이름 | 종류 | 내용 |
| :--- | :--- | :--- |
| `product` | table | 나라별 상품 |
| `product_image` | table | 나라별 대표 이미지 URL |
| `product_review` | table | 나라별 사이트의 평균 별점과 리뷰 수 |
| `fx_rate` | table | 일 단위(KST) 환율 이력(전체 약 166개 통화 JSON) |
| `catalog` | table | 웹 조회용 사전 계산 표(현지 통화·`vn_kr_ratio`·정렬 인덱스 3개) |
| `price_comparison` | view | 같은 제품의 두 나라 가격 |
| `worth_buying` | view | 베트남에서 10% 이상 싼 제품 |
| `korea_absent` | view | 한국 사이트에는 없는 제품 |

## product

기본 키는 `(country, model_id)`다.

| Column | Type | 내용 |
| :--- | :--- | :--- |
| `captured_at` | TEXT | 수집을 시작한 시각. ISO 8601 (예: `2026-12-20T04:05:16+09:00`) |
| `country` | TEXT | `KR` 또는 `VN` |
| `model_id` | TEXT | 데카트론 모델 ID. 나라와 상관없이 같은 제품(색상까지 같음)을 가리킨다. 나라 간 비교의 key다 |
| `super_model_id` | TEXT | 색상만 다른 제품들을 묶는 제품군 ID |
| `brand` | TEXT | 브랜드. 대문자 (예: `QUECHUA`) |
| `name` | TEXT | 현지 언어 상품명. 한국 사이트는 한국어, 베트남 사이트는 영어 |
| `url` | TEXT | 현지 사이트의 제품 페이지 주소 |
| `currency` | TEXT | `KRW` 또는 `VND` |
| `price` | REAL | 판매가. 현지 통화 |
| `price_before_discount` | REAL | 정가. 할인이 없으면 `price`와 같다 |
| `discount_amount` | REAL | `price_before_discount - price`. 소수 둘째 자리에서 반올림 |
| `discount_pct` | REAL | 할인율. 퍼센트 값 (예: `20.1`). 할인이 없으면 `0.0` |
| `availability` | TEXT | `Available`, `Partially Available`, `Unavailable` 중 하나 |

## product_image

기본 키는 `(country, model_id)`다.

| Column | Type | 내용 |
| :--- | :--- | :--- |
| `country` | TEXT | `KR` 또는 `VN` |
| `model_id` | TEXT | 데카트론 모델 ID |
| `image_url` | TEXT | 상품 검색 응답의 대표 이미지 URL |

## product_review

기본 키는 `(country, model_id)`다. 별점과 리뷰 수가 유효한 상품만 저장한다. 국가 코드는 검색 결과를 받은 사이트를 나타낸다.

| Column | Type | 내용 |
| :--- | :--- | :--- |
| `country` | TEXT | `KR` 또는 `VN` |
| `model_id` | TEXT | 데카트론 모델 ID |
| `rating` | REAL | 사이트가 제공한 평균 별점 |
| `review_count` | INTEGER | 사이트가 제공한 리뷰 수 |

## fx_rate

기본 키는 `rate_date`(KST `YYYY-MM-DD`)다. 일 단위 이력이 누적되며, view와 웹은 `ORDER BY rate_date DESC LIMIT 1`로 최신 행을 읽는다.

| Column | Type | 내용 |
| :--- | :--- | :--- |
| `rate_date` | TEXT | 환율 기준 날짜(KST, `YYYY-MM-DD`). 기본 키 |
| `captured_at` | TEXT | 환율을 가져온 시각(ISO 8601) |
| `rates_json` | TEXT | USD 기준 전체 통화(약 166개) JSON 객체. 필요 시 `json_extract(rates_json, '$.KRW')` 등으로 파싱한다 |

## price_comparison

한국 행과 베트남 행을 `model_id`로 합친 view다. 한쪽에만 있는 제품도 한 행으로 남고, 없는 쪽의 값은 NULL이다.

| Column | 내용 |
| :--- | :--- |
| `model_id`, `super_model_id`, `brand` | 있는 쪽 행의 값 |
| `in_kr` | 한국에 있으면 1, 없으면 0 |
| `in_vn` | 베트남에 있으면 1, 없으면 0 |
| `kr_name`, `kr_price`, `kr_price_before_discount`, `kr_discount_amount`, `kr_discount_pct`, `kr_currency`, `kr_availability`, `kr_url` | 한국 행의 값. `product` column에 `kr_`를 붙인 것이다 |
| `vn_name`, `vn_price`, `vn_price_before_discount`, `vn_discount_amount`, `vn_discount_pct`, `vn_currency`, `vn_availability`, `vn_url` | 베트남 행의 값. `product` column에 `vn_`를 붙인 것이다 |
| `vn_price_krw` | 베트남 판매가를 원화로 환산한 값. [계산 규칙](#계산-규칙) 참조 |

## worth_buying

두 나라에 모두 있고 베트남에서 사면 한국보다 10% 이상 싼 제품이다.

| Column | 내용 |
| :--- | :--- |
| `model_id`, `brand` | 제품의 모델 ID와 브랜드 |
| `kr_name`, `kr_price`, `kr_url` | 한국 상품명, 판매가, 제품 페이지 주소 |
| `vn_price`, `vn_url` | 베트남 판매가, 제품 페이지 주소 |
| `vn_price_krw` | 베트남 판매가를 원화로 환산한 값 |
| `krw_saved` | 베트남에서 살 때 아끼는 원화 |
| `cheaper_pct` | 베트남에서 살 때 싸지는 비율 |
| `grade` | 1부터 5까지의 등급. [계산 규칙](#계산-규칙) 참조 |
| `kr_discount_amount`, `vn_discount_amount` | 각 나라의 할인 금액 |

## korea_absent

베트남에서 살 수 있지만 한국 사이트에는 없는 제품이다. 등급은 없다.

| Column | 내용 |
| :--- | :--- |
| `model_id`, `super_model_id`, `brand` | 제품의 모델 ID, 제품군 ID, 브랜드 |
| `vn_name`, `vn_url` | 베트남 상품명, 제품 페이지 주소 |
| `vn_price`, `vn_price_krw` | 베트남 판매가, 원화로 환산한 값 |
| `vn_price_before_discount`, `vn_discount_amount`, `vn_discount_pct` | 베트남 정가, 할인 금액, 할인율 |
| `vn_availability` | 베트남 재고 상태 |

## catalog

웹 조회용 사전 계산 table이다. 기본 키는 `model_id`다. 환율이 바뀌어도 table을 다시 쓰지 않도록 환산 금액 대신 현지 통화와 `vn_kr_ratio`만 저장한다.

| Column | Type | 내용 |
| :--- | :--- | :--- |
| `model_id` | TEXT | 데카트론 모델 ID. 기본 키 |
| `brand` | TEXT | 브랜드 |
| `kr_name` | TEXT | 한국어 상품명 |
| `kr_price` | REAL | 한국 판매가(원) |
| `kr_url` | TEXT | 한국 상품 페이지 주소 |
| `vn_name` | TEXT | 베트남(영어) 상품명 |
| `vn_price` | REAL | 베트남 판매가(동) |
| `vn_url` | TEXT | 베트남 상품 페이지 주소 |
| `display_name` | TEXT | `COALESCE(kr_name, vn_name)` |
| `vn_kr_ratio` | REAL | 양국에 있고 `kr_price > 0`일 때 `vn_price / kr_price` |
| `is_korea_absent` | INTEGER | `korea_absent` 포함 여부(`0` 또는 `1`) |

Index 3개:

- `idx_catalog_all (brand, display_name, model_id)` — 전체 비교 탭 정렬
- `idx_catalog_deals (vn_kr_ratio ASC, model_id) WHERE vn_kr_ratio IS NOT NULL` — 구매 추천 탭 비율 범위 검색·정렬
- `idx_catalog_vietnam (brand, vn_name, model_id) WHERE is_korea_absent = 1` — 한국 미판매 탭 정렬

## 계산 규칙

| 값 | 계산 |
| :--- | :--- |
| `vn_price_krw` | `vn_price × usd_krw ÷ usd_vnd` (`usd_krw`·`usd_vnd`는 최신 `fx_rate` 행의 `json_extract(rates_json, '$.KRW')`·`'$.VND'`) |
| `cheaper_pct` | `(kr_price - vn_price_krw) ÷ kr_price × 100`. 소수 첫째 자리에서 반올림 |
| `krw_saved` | `kr_price - vn_price_krw`. 정수로 반올림 |

| `cheaper_pct` | `grade` |
| :--- | :--- |
| 10 이상 20 미만 | 1 |
| 20 이상 30 미만 | 2 |
| 30 이상 40 미만 | 3 |
| 40 이상 50 미만 | 4 |
| 50 이상 | 5 |

포함 조건은 다음과 같다.

- `worth_buying`: `price_comparison` 중 `in_kr`이 1이고 `in_vn`이 1이고 `cheaper_pct`가 10 이상이고 `kr_price`가 `vn_price_krw × 10` 이하인 행
- `korea_absent`: `price_comparison` 중 `in_vn`이 1이고 `in_kr`이 0이고 `vn_availability`가 `Unavailable`이 아닌 행

[^schema-ddl]: decathlon SCHEMA 상수 (src/duoc_hoi/decathlon/scrape.py)
