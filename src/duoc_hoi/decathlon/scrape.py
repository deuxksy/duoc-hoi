"""데카트론 전체 상품(한국/베트남)을 SQLite에 저장하고 국가 간 비교 view를 만든다. 실행: uv run python -m duoc_hoi.decathlon.scrape"""

import json
import math
import os
import random
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

SITES = {
    "KR": "https://www.decathlon.co.kr/",
    "VN": "https://www.decathlon.vn/en-VN",
}
# 싸다/비싸다 판정에 쓰는 환율은 매 실행마다 그 시점 값으로 가져온다.
FX_URL = "https://open.er-api.com/v6/latest/USD"
FX_AUTH_URL = "https://v6.exchangerate-api.com/v6/{api_key}/latest/USD"
KST = timezone(timedelta(hours=9))
FX_COLUMNS = ["rate_date", "captured_at", "rates_json"]
# 검색 API는 한 번의 query로 1,000건까지만 주지만, 1,000건 응답(약 2.7MB)은 회선 상태에 따라 10~15초 만에 끊긴다. 한 번에 250건씩 받는다.
PAGE_SIZE = 250
REQUEST_DELAY = (0.7, 1.6)
RETRYABLE = {429, 500, 502, 503, 504}
BACKOFF_SECONDS = (3, 10, 30)
# 브라우저 안에서 보낸 POST 가 드물게 빈 본문으로 도착한다. 원인은 아직 모르고 재전송하면 된다.
LOST_BODY = "No content in POST request"
# DB 는 결과물이라 소스 트리 밖, 프로젝트 루트의 data/ 에 둔다.
DB_PATH = Path(__file__).resolve().parents[3] / "data" / "decathlon.sqlite"
COLUMNS = [
    "captured_at",
    "country",
    "model_id",
    "super_model_id",
    "brand",
    "name",
    "url",
    "currency",
    "price",
    "price_before_discount",
    "discount_amount",
    "discount_pct",
    "availability",
]
ATTRIBUTES = [
    "modelId", "superModelId", "brand", "price", "priceBeforeDiscount", "percentage",
    "currency", "availability", "smallUrl", "rating", "count",
]
PRODUCT_IMAGE_COLUMNS = ["country", "model_id", "image_url"]
PRODUCT_REVIEW_COLUMNS = ["country", "model_id", "rating", "review_count"]
CATALOG_COLUMNS = [
    "model_id",
    "brand",
    "kr_name",
    "kr_price",
    "kr_url",
    "vn_name",
    "vn_price",
    "vn_url",
    "display_name",
    "vn_kr_ratio",
    "is_korea_absent",
]

PRODUCT_DDL = """
CREATE TABLE IF NOT EXISTS product (
    captured_at           TEXT NOT NULL,
    country               TEXT NOT NULL,
    model_id              TEXT NOT NULL,
    super_model_id        TEXT,
    brand                 TEXT,
    name                  TEXT,
    url                   TEXT,
    currency              TEXT NOT NULL,
    price                 REAL NOT NULL,
    price_before_discount REAL NOT NULL,
    discount_amount       REAL NOT NULL,
    discount_pct          REAL NOT NULL,
    availability          TEXT,
    PRIMARY KEY (country, model_id)
);
"""

FX_RATE_DDL = """
CREATE TABLE IF NOT EXISTS fx_rate (
    rate_date   TEXT PRIMARY KEY,
    captured_at TEXT NOT NULL,
    rates_json  TEXT NOT NULL
);
"""

PRODUCT_IMAGE_DDL = """
CREATE TABLE IF NOT EXISTS product_image (
    country   TEXT NOT NULL,
    model_id  TEXT NOT NULL,
    image_url TEXT NOT NULL,
    PRIMARY KEY (country, model_id)
);
"""

PRODUCT_REVIEW_DDL = """
CREATE TABLE IF NOT EXISTS product_review (
    country      TEXT NOT NULL,
    model_id     TEXT NOT NULL,
    rating       REAL NOT NULL,
    review_count INTEGER NOT NULL,
    PRIMARY KEY (country, model_id)
);
"""

VIEWS_DDL = """
DROP VIEW IF EXISTS price_comparison;

CREATE VIEW price_comparison AS
SELECT
    COALESCE(kr.model_id, vn.model_id) AS model_id,
    COALESCE(kr.super_model_id, vn.super_model_id) AS super_model_id,
    COALESCE(kr.brand, vn.brand) AS brand,
    kr.model_id IS NOT NULL AS in_kr,
    vn.model_id IS NOT NULL AS in_vn,
    kr.name AS kr_name,
    kr.price AS kr_price,
    kr.price_before_discount AS kr_price_before_discount,
    kr.discount_amount AS kr_discount_amount,
    kr.discount_pct AS kr_discount_pct,
    kr.currency AS kr_currency,
    kr.availability AS kr_availability,
    kr.url AS kr_url,
    vn.name AS vn_name,
    vn.price AS vn_price,
    vn.price * (SELECT CAST(json_extract(rates_json, '$.KRW') AS REAL) FROM fx_rate ORDER BY rate_date DESC LIMIT 1) / (SELECT CAST(json_extract(rates_json, '$.VND') AS REAL) FROM fx_rate ORDER BY rate_date DESC LIMIT 1) AS vn_price_krw,
    vn.price_before_discount AS vn_price_before_discount,
    vn.discount_amount AS vn_discount_amount,
    vn.discount_pct AS vn_discount_pct,
    vn.currency AS vn_currency,
    vn.availability AS vn_availability,
    vn.url AS vn_url
FROM (
    SELECT model_id FROM product WHERE country = 'KR'
    UNION
    SELECT model_id FROM product WHERE country = 'VN'
) models
LEFT JOIN product kr ON kr.country = 'KR' AND kr.model_id = models.model_id
LEFT JOIN product vn ON vn.country = 'VN' AND vn.model_id = models.model_id;

DROP VIEW IF EXISTS worth_buying;

-- 사기 좋은: 실행 시점 환율로 환산한 베트남 판매가가 한국 판매가보다 10% 이상 싼 제품.
-- 한국 가격이 베트남 환산 가격의 10배를 넘는 제품은 같은 제품일 리 없어 데이터 오류로 보고 뺀다.
-- grade 는 싼 비율이 10% 마다 하나씩 올라가고 50% 이상은 5다.
CREATE VIEW worth_buying AS
SELECT
    model_id,
    brand,
    kr_name,
    kr_price,
    vn_price,
    vn_price_krw,
    ROUND(kr_price - vn_price_krw) AS krw_saved,
    cheaper_pct,
    MIN(CAST(cheaper_pct / 10 AS INTEGER), 5) AS grade,
    kr_discount_amount,
    vn_discount_amount,
    kr_url,
    vn_url
FROM (
    SELECT *, ROUND((kr_price - vn_price_krw) / kr_price * 100, 1) AS cheaper_pct
    FROM price_comparison
    WHERE in_kr AND in_vn AND (kr_price - vn_price_krw) / kr_price * 100 >= 10 AND vn_price_krw * 10 >= kr_price
);

DROP VIEW IF EXISTS korea_absent;

-- 한국에 없는 제품: 베트남에서 살 수 있지만 한국 사이트에는 없는 제품. 가격을 비교할 수 없어 등급이 없다.
CREATE VIEW korea_absent AS
SELECT
    model_id,
    super_model_id,
    brand,
    vn_name,
    vn_price,
    vn_price_krw,
    vn_price_before_discount,
    vn_discount_amount,
    vn_discount_pct,
    vn_availability,
    vn_url
FROM price_comparison
WHERE in_vn AND NOT in_kr AND vn_availability <> 'Unavailable';
"""

CATALOG_DDL = """
CREATE TABLE IF NOT EXISTS catalog (
    model_id        TEXT PRIMARY KEY,
    brand           TEXT,
    kr_name         TEXT,
    kr_price        REAL,
    kr_url          TEXT,
    vn_name         TEXT,
    vn_price        REAL,
    vn_url          TEXT,
    display_name    TEXT,
    vn_kr_ratio     REAL,
    is_korea_absent INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_catalog_all
    ON catalog (brand, display_name, model_id);

CREATE INDEX IF NOT EXISTS idx_catalog_deals
    ON catalog (vn_kr_ratio ASC, model_id)
    WHERE vn_kr_ratio IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_catalog_vietnam
    ON catalog (brand, vn_name, model_id)
    WHERE is_korea_absent = 1;
"""

SCHEMA = "\n".join((PRODUCT_DDL, PRODUCT_IMAGE_DDL, PRODUCT_REVIEW_DDL, FX_RATE_DDL, VIEWS_DDL, CATALOG_DDL))

POPULATE_CATALOG = """
INSERT INTO catalog (
    model_id, brand,
    kr_name, kr_price, kr_url,
    vn_name, vn_price, vn_url,
    display_name, vn_kr_ratio, is_korea_absent
)
SELECT
    p.model_id, p.brand,
    p.kr_name, p.kr_price, p.kr_url,
    p.vn_name, p.vn_price, p.vn_url,
    COALESCE(p.kr_name, p.vn_name),
    CASE WHEN p.in_kr AND p.in_vn AND p.kr_price > 0 THEN p.vn_price / p.kr_price END,
    k.model_id IS NOT NULL
FROM price_comparison p
LEFT JOIN korea_absent k ON k.model_id = p.model_id
"""


@dataclass(frozen=True)
class SiteConfig:
    country: str
    lang: str
    origin: str
    app_id: str
    api_key: str
    index: str


def parse_site(country: str, html: str, url: str) -> SiteConfig:
    match = re.search(r'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>', html, re.S)
    if not match:
        raise RuntimeError("페이지에서 검색 설정을 찾을 수 없음")
    data = json.loads(match.group(1))
    runtime_config = data["runtimeConfig"]
    parts = urllib.parse.urlsplit(url)
    # 검색용 공개 키가 바뀌어도 동작하도록 하드코딩하지 않고 페이지에서 읽는다.
    return SiteConfig(
        country=country,
        lang=data["locale"].split("-")[0],
        origin=f"{parts.scheme}://{parts.netloc}",
        app_id=runtime_config["NEXT_PUBLIC_ALGOLIA_APP_ID"],
        api_key=runtime_config["NEXT_PUBLIC_ALGOLIA_APP_KEY"],
        index=runtime_config["NEXT_PUBLIC_ALGOLIA_DEFAULT_INDEX"],
    )


def describe_failure(status: int, data: dict | None) -> str:
    # status 0 은 브라우저 안에서 fetch 자체가 실패한 것이다. 큰 응답이 중간에 끊길 때 나타난다.
    if status == 0:
        return f"fetch 실패 ({(data or {}).get('message', '')})"
    return f"HTTP {status} {(data or {}).get('message', '')}".rstrip()


def is_retryable(status: int, data: dict | None) -> bool:
    # 검색은 읽기 전용이라 다시 보내도 안전하다.
    return status in RETRYABLE or status == 0 or (status == 400 and (data or {}).get("message") == LOST_BODY)


def search(fetcher, cfg: SiteConfig, body: dict, pause=time.sleep, report=lambda note: None) -> dict:
    """일시 오류는 backoff 후 다시 시도하고, 나머지 오류는 바로 멈춘다."""
    url = f"https://{cfg.app_id}-dsn.algolia.net/1/indexes/{cfg.index}/query"
    headers = {"content-type": "application/json", "x-algolia-application-id": cfg.app_id, "x-algolia-api-key": cfg.api_key}
    for backoff in (*BACKOFF_SECONDS, None):
        status, data = fetcher.post_json(url, headers, {**body, "analytics": False})
        if status == 200:
            return data
        if not is_retryable(status, data):
            raise RuntimeError(f"검색 API {describe_failure(status, data)}: {url}")
        report(f"검색 API 재시도: {describe_failure(status, data)}")
        if backoff is None:
            raise RuntimeError(f"검색 API {len(BACKOFF_SECONDS)}회 재시도 후 중단: {describe_failure(status, data)}")
        pause(backoff)


def hits_of(response: dict) -> list[dict]:
    # 1,000건 상한을 넘으면 오류 없이 잘려서 오므로 건수가 맞는지 확인한다.
    if len(response["hits"]) != response["nbHits"]:
        raise RuntimeError(f"조회 결과가 잘림: {response['nbHits']}건 중 {len(response['hits'])}건")
    return response["hits"]


def price_ranges(price_counts: dict[str, int], limit: int) -> list[tuple[float, float]]:
    """가격별 건수를 누적해 각 범위의 합이 limit 이하가 되도록 [최솟값, 최댓값] 범위로 자른다."""
    ranges = []
    low = high = None
    total = 0
    for price, count in sorted((float(price), count) for price, count in price_counts.items()):
        if total and total + count > limit:
            ranges.append((low, high))
            total = 0
        if not total:
            low = price
        high = price
        total += count
    if total:
        ranges.append((low, high))
    return ranges


def to_product(hit: dict, cfg: SiteConfig, captured_at: str) -> dict:
    price = hit["price"]
    price_before_discount = hit.get("priceBeforeDiscount") or price
    return {
        "captured_at": captured_at,
        "country": cfg.country,
        "model_id": hit["modelId"],
        "super_model_id": hit.get("superModelId"),
        "brand": hit.get("brand"),
        "name": hit.get(f"name_{cfg.lang}"),
        "url": cfg.origin + hit.get(f"url_{cfg.lang}", ""),
        "currency": hit["currency"],
        "price": price,
        "price_before_discount": price_before_discount,
        "discount_amount": round(price_before_discount - price, 2),
        "discount_pct": hit.get("percentage") or 0.0,
        "availability": hit.get("availability"),
        "image_url": hit.get("smallUrl") or None,
        "rating": hit.get("rating"),
        "review_count": hit.get("count"),
    }


def collect(
    cfg: SiteConfig, fetcher, captured_at: str, limit: int = PAGE_SIZE, pause=time.sleep, report=lambda note: None
) -> list[dict]:
    """브랜드는 상품마다 값이 하나라 전체를 빠짐없이 겹치지 않게 나눈다. limit 을 넘는 브랜드는 가격대로 더 나눈다."""
    page = {"page": 0, "hitsPerPage": limit, "attributesToRetrieve": [*ATTRIBUTES, f"name_{cfg.lang}", f"url_{cfg.lang}"]}

    def request(body: dict) -> dict:
        pause(random.uniform(*REQUEST_DELAY))
        return search(fetcher, cfg, body, pause, report)

    catalog = request({"hitsPerPage": 0, "facets": ["brand"], "maxValuesPerFacet": 1000})
    brands = catalog.get("facets", {}).get("brand")
    if brands is None:
        raise RuntimeError("검색 응답에 브랜드 집계가 없음")
    # 브랜드가 없는 상품은 어떤 브랜드 조회에도 잡히지 않고, 브랜드가 둘인 상품은 두 번 잡힌다. 둘 다 집계 합계를 전체 건수와 어긋나게 하므로 조회를 시작하기 전에 멈춘다.
    brand_total = sum(brands.values())
    if catalog.get("nbHits") != brand_total:
        raise RuntimeError(f"{cfg.country} 브랜드 집계 합계 {brand_total}건이 검색 index 전체 건수 {catalog.get('nbHits')}건과 다름")
    hits = []
    for brand, count in brands.items():
        # Algolia 는 값이 - 로 시작하는 facet filter 를 부정으로 읽는다. 사이트와 같이 이스케이프한다.
        brand_filter = [[f"brand:{brand}".replace(":-", ":\\-")]]
        if count <= limit:
            hits += hits_of(request({**page, "facetFilters": brand_filter}))
            continue
        prices = request({"hitsPerPage": 0, "facets": ["price"], "maxValuesPerFacet": 1000, "facetFilters": brand_filter})["facets"]["price"]
        for low, high in price_ranges(prices, limit):
            numeric = [f"price >= {low:g}", f"price <= {high:g}"]
            hits += hits_of(request({**page, "facetFilters": brand_filter, "numericFilters": numeric}))
    if len(hits) != sum(brands.values()):
        raise RuntimeError(f"{cfg.country} 수집 불완전: 브랜드 집계 {sum(brands.values())}건, 조회 {len(hits)}건")
    return [to_product(hit, cfg, captured_at) for hit in hits]


def fx_url(api_key: str | None = None) -> str:
    key = (os.environ.get("EXCHANGERATE_API_KEY", "") if api_key is None else api_key).strip()
    if key:
        return FX_AUTH_URL.format(api_key=urllib.parse.quote(key, safe=""))
    return FX_URL


def parse_rates(payload: dict) -> dict[str, float]:
    if payload.get("result") not in (None, "success"):
        raise RuntimeError(f"환율 API 오류: {payload.get('error-type') or payload.get('result')}")
    raw = payload.get("conversion_rates") or payload.get("rates") or {}
    parsed = {
        str(code): float(value)
        for code, value in raw.items()
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0
    }
    if "KRW" not in parsed or "VND" not in parsed:
        raise RuntimeError("환율 응답에 KRW 또는 VND가 없음")
    return parsed


def fetch_rates(api_key: str | None = None) -> dict:
    # 공개 JSON API라 브라우저 없이 바로 부른다.
    request = urllib.request.Request(fx_url(api_key), headers={"User-Agent": "shopping/0.1"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return parse_rates(json.loads(response.read()))


def rebuild_catalog(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM catalog")
    conn.execute(POPULATE_CATALOG)


def store(db_path: Path, rows: list[dict], rates: dict) -> None:
    rate_date = rates.get("rate_date") or datetime.fromisoformat(rates["captured_at"]).astimezone(KST).date().isoformat()
    rates_json = rates["rates_json"] if "rates_json" in rates else json.dumps(rates["rates"], separators=(",", ":"), sort_keys=True)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)
        # 두 사이트 조회가 모두 끝난 뒤에만 실행되므로, 실패 시 기존 데이터는 그대로 남는다.
        conn.execute("DELETE FROM product")
        conn.executemany(
            f"INSERT INTO product ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
            [[row[column] for column in COLUMNS] for row in rows],
        )
        conn.execute("DELETE FROM product_image")
        conn.executemany(
            "INSERT INTO product_image (country, model_id, image_url) VALUES (?, ?, ?)",
            [(row["country"], row["model_id"], row["image_url"]) for row in rows if row.get("image_url")],
        )
        conn.execute("DELETE FROM product_review")
        conn.executemany(
            "INSERT INTO product_review (country, model_id, rating, review_count) VALUES (?, ?, ?, ?)",
            [
                (row["country"], row["model_id"], row["rating"], row["review_count"])
                for row in rows
                if type(row.get("rating")) in (int, float) and 0 < row["rating"] <= 5
                and type(row.get("review_count")) is int and row["review_count"] > 0
            ],
        )
        conn.execute(
            "INSERT INTO fx_rate (rate_date, captured_at, rates_json) VALUES (?, ?, ?) "
            "ON CONFLICT(rate_date) DO UPDATE SET captured_at = excluded.captured_at, rates_json = excluded.rates_json",
            (rate_date, rates["captured_at"], rates_json),
        )
        rebuild_catalog(conn)


def main() -> None:
    # playwright는 실행 시점에만 필요하다.
    from .fetchers import BrowserFetcher

    captured_at = datetime.now().astimezone().isoformat(timespec="seconds")
    rates = fetch_rates()
    started = time.time()
    rows = []
    with BrowserFetcher() as fetcher:

        def report(note: str) -> None:
            print(f"{note}\n{fetcher.diagnostics()}", file=sys.stderr, flush=True)

        for country, url in SITES.items():
            cfg = parse_site(country, fetcher.html(url), url)
            rows += collect(cfg, fetcher, captured_at, report=report)
            print(f"{country} 수집 완료: 누적 {len(rows)}건, {time.time() - started:.0f}초", flush=True)
    store(DB_PATH, rows, {"captured_at": captured_at, "rates": rates})
    with sqlite3.connect(DB_PATH) as conn:
        kr, vn, both = conn.execute("SELECT SUM(in_kr), SUM(in_vn), SUM(in_kr AND in_vn) FROM price_comparison").fetchone()
        worth = conn.execute("SELECT COUNT(*) FROM worth_buying").fetchone()[0]
    print(f"KR {kr}개, VN {vn}개, 양쪽에 모두 있는 제품 {both}개")
    print(f"사기 좋은 제품(한국보다 10% 이상 싼 것) {worth}개, 1 USD = {rates['KRW']} KRW = {rates['VND']} VND")
    print(f"DB: {DB_PATH}")


if __name__ == "__main__":
    main()
