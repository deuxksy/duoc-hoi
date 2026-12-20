# 결과 조회하고 내보내기

- [DB 열기](#db-열기)
- [사기 좋은 제품 상위 N개 보기](#사기-좋은-제품-상위-n개-보기)
- [등급별로 세기](#등급별로-세기)
- [특정 브랜드만 보기](#특정-브랜드만-보기)
- [이름으로 제품 찾기](#이름으로-제품-찾기)
- [한국에 없는 제품 보기](#한국에-없는-제품-보기)
- [제품 페이지 주소 보기](#제품-페이지-주소-보기)
- [CSV로 내보내기](#csv로-내보내기)
- [적용된 환율 확인하기](#적용된-환율-확인하기)

수집을 한 번이라도 실행해 `data/decathlon.sqlite`가 있어야 합니다. 아직 없으면 [시작하기](../tutorials/getting-started.md)를 먼저 따라 하세요. Column의 뜻은 [DB 스키마](../reference/schema.md)에 있습니다.

아래 SQL은 DB를 연 상태에서 입력하는 것이고, `sqlite3`로 시작하는 줄은 terminal에서 바로 실행하는 것입니다.

## DB 열기

```bash
sqlite3 -header -column data/decathlon.sqlite
```

`-header`는 column 이름을 보여 주고 `-column`은 표 형태로 맞춰 줍니다. 나갈 때는 `.quit`를 입력합니다.

## 사기 좋은 제품 상위 N개 보기

등급이 높고 아끼는 돈이 많은 것부터 봅니다. `LIMIT`의 숫자를 바꾸면 개수가 달라집니다.

```sql
SELECT kr_price, ROUND(vn_price_krw) AS vn_price_krw, cheaper_pct, grade, kr_name
FROM worth_buying
ORDER BY grade DESC, krw_saved DESC
LIMIT 20;
```

## 등급별로 세기

```sql
SELECT grade, COUNT(*) FROM worth_buying GROUP BY grade ORDER BY grade;
```

## 특정 브랜드만 보기

브랜드 이름은 대문자로 저장되어 있지만 `COLLATE NOCASE`가 있어 대소문자는 가리지 않습니다.

```sql
SELECT kr_price, ROUND(vn_price_krw) AS vn_price_krw, cheaper_pct, grade, kr_name
FROM worth_buying
WHERE brand = 'QUECHUA' COLLATE NOCASE
ORDER BY krw_saved DESC;
```

## 이름으로 제품 찾기

두 나라 가격을 나란히 봅니다. 한쪽에만 있는 제품은 그쪽 값이 비어 있고 `in_kr` 또는 `in_vn`이 0입니다.

```sql
SELECT model_id, kr_price, vn_price, ROUND(vn_price_krw) AS vn_price_krw, in_kr, in_vn, kr_name, vn_name
FROM price_comparison
WHERE kr_name LIKE '%백팩%'
LIMIT 10;
```

## 한국에 없는 제품 보기

한국 사이트에는 없지만 베트남에서 살 수 있는 제품입니다.

```sql
SELECT vn_price, ROUND(vn_price_krw) AS vn_price_krw, brand, vn_name
FROM korea_absent
ORDER BY vn_price_krw DESC
LIMIT 10;
```

## 제품 페이지 주소 보기

나온 주소를 브라우저 주소 창에 붙여 넣으면 됩니다.

```sql
SELECT kr_url, vn_url FROM worth_buying LIMIT 5;
```

## CSV로 내보내기

`data` folder에 `worth_buying.csv` 파일을 만듭니다. 첫 줄은 column 이름입니다. `-header`는 `-csv`보다 뒤에 써야 합니다. `-csv`가 header를 끄기 때문에 순서가 바뀌면 첫 줄이 사라집니다.

```bash
sqlite3 -csv -header data/decathlon.sqlite "SELECT kr_price, ROUND(vn_price_krw) AS vn_price_krw, cheaper_pct, grade, kr_name, kr_url, vn_url FROM worth_buying ORDER BY grade DESC, krw_saved DESC;" > data/worth_buying.csv
```

## 적용된 환율 확인하기

DB에 든 판정은 이 환율로 계산한 것입니다.

```sql
SELECT
  rate_date,
  captured_at,
  json_extract(rates_json, '$.KRW') AS usd_krw,
  json_extract(rates_json, '$.VND') AS usd_vnd
FROM fx_rate
ORDER BY rate_date DESC
LIMIT 5;
```

`usd_krw`는 1달러당 원화이고 `usd_vnd`는 1달러당 베트남 동입니다. 최신 날짜부터 최대 5일치를 보여 줍니다.
