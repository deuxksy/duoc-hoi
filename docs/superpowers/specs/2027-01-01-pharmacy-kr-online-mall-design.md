# 비판텐 센시데일리: 한국 온라인 몰 가격과 팜시티 앱 voucher가

`bepanthen-sensidaily` 페어는 베트남(팜시티) 가격만 있고 한국 쪽이 비어 있어 등급이 없었다. 발키리에는 이 제품이 없고 한국에서는 병행수입 몰이 판다. 한국 가격을 온라인 몰 상품 페이지에서 받아 페어에 등급을 낸다. 팜시티 앱이 웹보다 싼 가격을 보이는 일은 `note`에만 남긴다.

## 소스 선택

2027-01-01 스파이크(BrowserFetcher, 실제 Chrome):

| 후보 | 결과 |
| :--- | :--- |
| 쿠팡 | 403 Access Denied. 차단 우회는 하지 않으므로 제외 |
| 번개장터·당근 | 중고 거래라 가격 기준이 되지 않는다 |
| medic10.com (Shopify) | 200. JSON-LD Product에 `offers.price`("35900")가 있다. 상품명에 200ml가 들어 있다 |
| leeyam.co.kr (Cafe24) | 200. JSON-LD Product에 `offers.price`가 있지만 상품명에 용량이 없다 |

medic10을 쓴다. 용량이 파싱돼 단량 가격이 나오고, 쿠팡(36,900원)·리얌(35,700원)과 같은 가격대(35,900원)다.

## 동작

- `pairs.py`: `KR_SOURCES`에 `medic10`을 더하고, `bepanthen-sensidaily`의 한국 쪽을 `PairSide(url=...)`로 바꾼다. 발키리 검색 query는 버린다 — 4건이 나오지만 모두 다른 제품이다. `note`에 "팜시티 앱은 voucher가가 더 쌀 수 있다"를 적는다.
- `scrape.py`: 발키리 파서를 `parse_jsonld_product(html, url, captured_at, source)`로 바꿔 두 소스가 같이 쓴다. 가격이 든 첫 Product 블록을 읽는다 — Shopify는 가격 없는 Product 블록을 하나 더 싣는다. `brand`·`category`는 사이트가 적은 값 그대로 저장한다(medic10은 store명을 brand로 적는다).
- `collect_medic10`은 페어의 URL을 중복 없이 열고 하나도 없으면 실패한다. `main()`은 한국 쪽 URL 오버라이드를 host로 나눠 barkiri와 medic10에 분배한다(베트남 쪽을 Long Châu·팜시티로 나누는 방식과 같다).
- 저장·view·웹은 바꾸지 않는다. `pharmacy_compare`가 그대로 등급을 낸다.

## 확인

- 팜시티 웹가 599,000₫, 앱 529,000₫. 페이지 JSON의 `is_voucher_price`(웹은 미정의)로 보아 앱 전용 voucher가라 웹에서는 받을 수 없다.
- 환산(1 USD = 1,329.67 KRW = 26,007 VND)이면 베트남 30,625원으로 14.7% 싸서 등급 1. ml당 179.5원 대 153.1원.

## 하지 않는 것

- 쿠팡·번개장터·당근 수집, 검색 기반 몰 수집, 여러 몰의 최저가 집계, 앱 가격 수집.
