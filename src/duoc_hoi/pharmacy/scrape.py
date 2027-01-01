"""약국 소스 수집·페어링·저장.

데카트론 scrape.py와 같은 SQLite 파일에 pharmacy_product·pharmacy_pair와 pharmacy_compare view를 둔다.
금액은 현지 통화 그대로 저장하고 환산은 view에서만 한다.
"""

import json
import random
import re
import sqlite3
import sys
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

from duoc_hoi.decathlon import scrape as decathlon
from duoc_hoi.pharmacy import pairs as pair_table
from duoc_hoi.pharmacy.pairs import PAIRS, parse_amount, resolve_side

DB_PATH = decathlon.DB_PATH

PHARMACY_PRODUCT_DDL = """
CREATE TABLE IF NOT EXISTS pharmacy_product (
    id          INTEGER PRIMARY KEY,
    source      TEXT NOT NULL,
    external_id TEXT NOT NULL,
    name        TEXT NOT NULL,
    brand       TEXT,
    price       REAL,
    price_high  REAL,
    unit        TEXT,
    amount      REAL,
    amount_unit TEXT,
    category    TEXT,
    url         TEXT NOT NULL,
    image_url   TEXT,
    scraped_at  TEXT NOT NULL,
    UNIQUE (source, external_id)
);
"""

PHARMACY_PAIR_DDL = """
CREATE TABLE IF NOT EXISTS pharmacy_pair (
    pair_id        TEXT PRIMARY KEY,
    category       TEXT NOT NULL,
    note           TEXT,
    kr_product_id  INTEGER REFERENCES pharmacy_product (id),
    vn_product_id  INTEGER REFERENCES pharmacy_product (id),
    matched        INTEGER NOT NULL
);
"""

PHARMACY_VIEW_DDL = """
CREATE VIEW pharmacy_compare AS
WITH converted AS (
    SELECT
        p.pair_id, p.category, p.note,
        kr.id IS NOT NULL AS in_kr,
        vn.id IS NOT NULL AS in_vn,
        kr.name AS kr_name, kr.price AS kr_price, kr.url AS kr_url,
        kr.amount AS kr_amount, kr.amount_unit AS kr_amount_unit,
        vn.name AS vn_name, vn.price AS vn_price, vn.url AS vn_url,
        vn.amount AS vn_amount, vn.amount_unit AS vn_amount_unit,
        CASE WHEN vn.price IS NULL THEN NULL ELSE
            vn.price * (SELECT CAST(json_extract(rates_json, '$.KRW') AS REAL) FROM fx_rate ORDER BY rate_date DESC LIMIT 1)
                    / (SELECT CAST(json_extract(rates_json, '$.VND') AS REAL) FROM fx_rate ORDER BY rate_date DESC LIMIT 1)
        END AS vn_price_krw
    FROM pharmacy_pair p
    LEFT JOIN pharmacy_product kr ON kr.id = p.kr_product_id
    LEFT JOIN pharmacy_product vn ON vn.id = p.vn_product_id
),
unit_priced AS (
    SELECT *,
        CASE WHEN kr_amount > 0 AND vn_amount > 0 AND kr_amount_unit = vn_amount_unit THEN kr_price / kr_amount END AS kr_unit_price,
        CASE WHEN kr_amount > 0 AND vn_amount > 0 AND kr_amount_unit = vn_amount_unit THEN vn_price_krw / vn_amount END AS vn_unit_price_krw
    FROM converted
),
-- 양쪽 단량 가격이 있으면 등급·싼 비율을 단량으로 잰다(포장 수가 다른 ED약은 총가격 비교가 무의미하다). 없으면 총가격.
based AS (
    SELECT *,
        CASE WHEN kr_unit_price IS NOT NULL THEN 'unit' ELSE 'total' END AS basis,
        COALESCE(kr_unit_price, kr_price) AS kr_basis,
        COALESCE(vn_unit_price_krw, vn_price_krw) AS vn_basis
    FROM unit_priced
)
SELECT
    pair_id, category, note, in_kr, in_vn,
    kr_name, kr_price, kr_url, kr_amount, kr_amount_unit,
    vn_name, vn_price, vn_url, vn_amount, vn_amount_unit, vn_price_krw,
    CASE WHEN in_kr AND in_vn AND kr_basis > 0 THEN ROUND((kr_basis - vn_basis) / kr_basis * 100, 1) END AS cheaper_pct,
    -- 데카트론 worth_buying과 같은 규칙: 10% 이상 싼 것만, 등급은 10%마다 1, 5가 최대, 한국가가 10배를 넘면 데이터 오류로 뺀다.
    CASE WHEN in_kr AND in_vn AND kr_basis > 0 AND vn_basis * 10 >= kr_basis
              AND (kr_basis - vn_basis) / kr_basis * 100 >= 10
         THEN MIN(CAST((kr_basis - vn_basis) / kr_basis * 10 AS INTEGER), 5) END AS grade,
    kr_unit_price, vn_unit_price_krw, basis
FROM based;
"""

SCHEMA = "\n".join((decathlon.FX_RATE_DDL, PHARMACY_PRODUCT_DDL, PHARMACY_PAIR_DDL, "DROP VIEW IF EXISTS pharmacy_compare;", PHARMACY_VIEW_DDL))

PHARMACY_PRODUCT_COLUMNS = (
    "source", "external_id", "name", "brand", "price", "price_high",
    "unit", "amount", "amount_unit", "category", "url", "image_url", "scraped_at",
)
PAIR_COLUMNS = ("pair_id", "category", "note", "kr_product_id", "vn_product_id", "matched")


# ---- 공통 요청 규칙 ----

RETRY_DELAYS = (3, 10, 30)
PAUSE_RANGE = (0.7, 1.6)
NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>', re.S)


def get_html(fetcher, url: str, sleep=time.sleep) -> str:
    """429·5xx는 3·10·30초 뒤 최대 세 번 다시 연다. 그 밖의 오류는 그대로 던진다."""
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            return fetcher.html(url)
        except RuntimeError as exc:
            status = getattr(exc, "status", None)
            retryable = status == 429 or (status is not None and 500 <= status < 600)
            if not retryable or attempt == len(RETRY_DELAYS):
                raise
            sleep(RETRY_DELAYS[attempt])


def next_data(html: str) -> dict:
    match = NEXT_DATA.search(html)
    if not match:
        raise RuntimeError("페이지에 __NEXT_DATA__가 없음")
    return json.loads(match.group(1))


# ---- Long Châu ----

LONGCHAU_BASE = "https://nhathuoclongchau.com.vn"


def longchau_row(item: dict, captured_at: str) -> dict:
    price = item.get("price") or {}
    sell = (price.get("discount") or {}).get("finalPrice")
    if sell is None:
        sell = price.get("price")
    specification = item.get("specification")
    amount, amount_unit = parse_amount(specification)
    categories = item.get("category") or []
    return {
        "source": "longchau",
        "external_id": item["slug"],
        "name": item.get("webName") or item["name"],
        "brand": item.get("brand"),
        "price": float(sell) if sell is not None else None,
        "price_high": None,
        "unit": specification,
        "amount": amount,
        "amount_unit": amount_unit,
        "category": categories[0]["slug"] if categories else None,
        "url": f"{LONGCHAU_BASE}/{item['slug']}",
        "image_url": item.get("image"),
        "scraped_at": captured_at,
    }


def parse_longchau_search(html: str, captured_at: str) -> list[dict]:
    """검색 페이지(/tim-kiem?s=)는 서버 렌더링이라 __NEXT_DATA__에 상품 16건이 그대로 있다. 처방약은 가격이 없다(None)."""
    page = next_data(html)["props"]["pageProps"]
    if "initProducts" not in page:
        raise RuntimeError("Long Châu 검색 결과를 찾을 수 없음")
    return [longchau_row(item, captured_at) for item in page["initProducts"].get("products") or []]


def parse_longchau_product(html: str, url: str, captured_at: str) -> dict:
    """상품 페이지(/thuoc/slug.html)의 pageProps.product를 검색 결과와 같은 행 모양으로 바꾼다. URL 오버라이드용."""
    page = next_data(html)["props"]["pageProps"]
    if "product" not in page:
        raise RuntimeError(f"Long Châu 상품 페이지가 아님(품절·경로 변경): {url}")
    product = page["product"]
    price = next((entry for entry in product.get("prices") or [] if entry.get("isDefault")), None) or (product.get("prices") or [{}])[0]
    return longchau_row(
        {
            "slug": product["slug"],
            "webName": product["webName"],
            "name": product["name"],
            "specification": product.get("specification"),
            "brand": product.get("brand"),
            "image": (product.get("primaryImage") or {}).get("url"),
            "category": product.get("categories") or [],
            "price": {"price": price.get("price")},
        },
        captured_at,
    )


def collect_longchau(fetcher, queries: list[str], captured_at: str, pause=time.sleep, report=lambda note: None, urls=()) -> list[dict]:
    """페어의 VN query마다 한 번 검색하고, url로 직접 가리킨 상품은 상품 페이지를 연다. 수집 단위는 페어라 카테고리 크롤은 하지 않는다."""
    rows, seen = [], set()

    def add(product):
        if product["external_id"] not in seen:
            seen.add(product["external_id"])
            rows.append(product)

    for query in dict.fromkeys(queries):
        url = f"{LONGCHAU_BASE}/tim-kiem?{urllib.parse.urlencode({'s': query})}"
        products = parse_longchau_search(get_html(fetcher, url), captured_at)
        report(f"longchau 검색 {query!r}: {len(products)}건")
        for product in products:
            add(product)
        pause(random.uniform(*PAUSE_RANGE))
    for url in dict.fromkeys(urls):
        add(parse_longchau_product(get_html(fetcher, url), url, captured_at))
        report(f"longchau 상품 페이지: {url}")
        pause(random.uniform(*PAUSE_RANGE))
    if not rows:
        raise RuntimeError("Long Châu 상품을 하나도 찾지 못함")
    return rows


# ---- 팜시티 ----

# 처방약(ED 제네릭)도 가격을 공개하는 체인. 검색은 클라이언트 전용이라 페어의 URL로 상품 페이지를 직접 연다.
PHARMACY_BASE = "https://www.pharmacity.vn"
PHARMACY_META = re.compile(r'<meta property="og:(title|image)" content="([^"]+)"')
PHARMACY_CANONICAL = re.compile(r'<link rel="canonical" href="([^"]+)"')
PHARMACY_PRICE = re.compile(r'"price":(\d+),"limit_quantity"')
PHARMACY_NON_BRAND = {"thuốc", "viên", "nén", "bao", "phim", "kem", "gel", "hard"}


def parse_pharmacity_product(html: str, url: str, captured_at: str) -> dict:
    """상품 페이지의 og:title·og:image와 페이지 스크립트에 이스케이프돼 박힌 variants JSON의 price를 읽는다. 가격은 없을 수 있다(None)."""
    meta = dict(PHARMACY_META.findall(html))
    title = meta.get("title")
    if not title:
        raise RuntimeError(f"팜시티 상품 페이지를 찾을 수 없음: {url}")
    price = PHARMACY_PRICE.search(html.replace('\\"', '"'))
    amount, amount_unit = parse_amount(title)
    words = title.split()
    return {
        "source": "pharmacity",
        "external_id": (PHARMACY_CANONICAL.search(html).group(1) if PHARMACY_CANONICAL.search(html) else url).rsplit("/", 1)[-1],
        "name": title,
        "brand": next((word for word in words if word.lower() not in PHARMACY_NON_BRAND), words[0]),
        "price": float(price.group(1)) if price else None,
        "price_high": None,
        "unit": f"{amount:g}{amount_unit}" if amount is not None else None,
        "amount": amount,
        "amount_unit": amount_unit,
        "category": "pharmacity",
        "url": url,
        "image_url": meta.get("image"),
        "scraped_at": captured_at,
    }


def collect_pharmacity(fetcher, urls: list[str], captured_at: str, pause=time.sleep, report=lambda note: None) -> list[dict]:
    rows = []
    for url in dict.fromkeys(urls):
        row = parse_pharmacity_product(get_html(fetcher, url), url, captured_at)
        if row["price"] is None:
            report(f"팜시티 가격 없음: {row['external_id']}")
        rows.append(row)
        pause(random.uniform(*PAUSE_RANGE))
    if not rows:
        raise RuntimeError("팜시티 상품을 찾을 수 없음")
    return rows


# ---- 발키리 ----

BARKIRI_BASE = "https://barkiri.com"
BARKIRI_CARD = re.compile(r'<a class="product-card[^"]*" href="/products/(p\d+)".*?<h3[^>]*>([^<]+)</h3>', re.S)


def parse_barkiri_search(html: str) -> list[tuple[str, str]]:
    """검색(/search?term=)은 서버 렌더링이다. 같은 상품이 두 번 나오면 한 번만 남긴다."""
    return list(dict.fromkeys((external_id, name.strip()) for external_id, name in BARKIRI_CARD.findall(html)))


class PriceMissing(RuntimeError):
    """상품 페이지는 열렸지만 가격이 없다(판매 중단 등). HTTP 오류·차단은 PageError라 이것과 구분된다."""


def parse_jsonld_product(html: str, url: str, captured_at: str, source: str) -> dict:
    """JSON-LD Product가 실린 상품 페이지. 발키리와 한국 온라인 몰이 같이 쓴다 — 가격이 든 첫 Product 블록을 읽는다(Shopify 몰은
    가격 없는 Product 블록을 하나 더 싣는다). brand·category는 사이트가 적은 값 그대로다(몰은 store명을 brand로 적기도 한다)."""
    for raw in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S):
        data = json.loads(raw)
        types = data.get("@type") if isinstance(data, dict) else None
        types = types if isinstance(types, list) else [types]
        if "Product" not in types:
            continue
        offers = data.get("offers") or {}
        # 약국이 여러 곳이면 AggregateOffer(lowPrice·highPrice), 한 곳이면 Offer(price) 하나만 온다.
        low = offers.get("lowPrice", offers.get("price"))
        if low is None:
            continue
        name = data["name"]
        amount, amount_unit = parse_amount(name)
        return {
            "source": source,
            "external_id": url.rsplit("/", 1)[-1],
            "name": name,
            "brand": (data.get("brand") or {}).get("name"),
            "price": float(low),
            "price_high": float(offers["highPrice"]) if offers.get("highPrice") is not None else None,
            "unit": f"{amount:g}{amount_unit}" if amount is not None else None,
            "amount": amount,
            "amount_unit": amount_unit,
            "category": data.get("category"),
            "url": url,
            "image_url": data.get("image"),
            "scraped_at": captured_at,
        }
    raise PriceMissing(f"{source} 상품 가격을 찾을 수 없음: {url}")


def parse_barkiri_product(html: str, url: str, captured_at: str) -> dict:
    return parse_jsonld_product(html, url, captured_at, "barkiri")


def parse_medic10_product(html: str, url: str, captured_at: str) -> dict:
    return parse_jsonld_product(html, url, captured_at, "medic10")


def collect_barkiri(fetcher, queries: list[str], captured_at: str, pause=time.sleep, report=lambda note: None, limit: int = 5, urls=()) -> list[dict]:
    """페어의 한국 query마다 검색하고, 상위 limit건의 상품 페이지를 JSON-LD에서 읽는다(약국 최저가·최고가).
    검색은 퍼지해서 한 query에 20건까지 나오므로 상한을 둔다. 가격 없는 상품만 건너뛰고 리포트한다 —
    HTTP 오류·차단(PageError)은 그대로 던져 수집 전체를 멈춘다(부분 결과로 DB를 덮으면 안 된다)."""
    rows, seen = [], set()
    for query in dict.fromkeys(queries):
        url = f"{BARKIRI_BASE}/search?{urllib.parse.urlencode({'term': query})}"
        found = parse_barkiri_search(get_html(fetcher, url))[:limit]
        report(f"barkiri 검색 {query!r}: {len(found)}건")
        for external_id, _ in found:
            if external_id in seen:
                continue
            seen.add(external_id)
            product_url = f"{BARKIRI_BASE}/products/{external_id}"
            try:
                rows.append(parse_barkiri_product(get_html(fetcher, product_url), product_url, captured_at))
            except PriceMissing as exc:
                report(f"건너뜀: {exc}")
            pause(random.uniform(*PAUSE_RANGE))
        pause(random.uniform(*PAUSE_RANGE))
    for url in dict.fromkeys(urls):
        if url.rsplit("/", 1)[-1] in seen:
            continue
        seen.add(url.rsplit("/", 1)[-1])
        rows.append(parse_barkiri_product(get_html(fetcher, url), url, captured_at))
        report(f"barkiri 상품 페이지: {url}")
        pause(random.uniform(*PAUSE_RANGE))
    if not rows:
        raise RuntimeError("발키리 상품 목록을 찾을 수 없음")
    return rows


# ---- 메딕10 ----

# 발키리에 없는 병행수입품(비판텐 센시데일리)을 파는 한국 온라인 몰. 쿠팡은 실제 Chrome으로도 403을 돌려주어 JSON-LD를 내는 독립 몰을 쓴다.
# 검색은 쓰지 않고 페어의 URL로 상품 페이지를 직접 연다.


def collect_medic10(fetcher, urls: list[str], captured_at: str, pause=time.sleep, report=lambda note: None) -> list[dict]:
    rows = []
    for url in dict.fromkeys(urls):
        rows.append(parse_medic10_product(get_html(fetcher, url), url, captured_at))
        report(f"메딕10 상품 페이지: {url}")
        pause(random.uniform(*PAUSE_RANGE))
    if not rows:
        raise RuntimeError("메딕10 상품을 찾을 수 없음")
    return rows


# ---- 하나약국 ----

HANAMEDI_BASE = "https://hanamedi.com"
HANAMEDI_BLOCK = re.compile(r'<section[^>]*id="([^"]+)"|<article[^>]*id="(product-\d+)"[^>]*>(.*?)</article>', re.S)
HANAMEDI_MODAL = re.compile(r"openOrderModal\('([^']*)',\s*'([\d,]+)원',\s*'([^']*)'\)")


def hanamedi_row(external_id: str, card: str, section: str, base_url: str, captured_at: str) -> dict | None:
    """1+1 기획전 카드: 취소선은 정가, 주문 버튼의 인자가 판매가다. "30정+30정"은 1+1이라 parse_amount가 60정으로 합친다."""
    modal = HANAMEDI_MODAL.search(card)
    if not modal:
        return None
    name, price, image = modal.groups()
    amount, amount_unit = parse_amount(name)
    return {
        "source": "hanamedi",
        "external_id": external_id,
        "name": name,
        "brand": re.sub(r"[\d(].*$", "", name).strip(),
        "price": float(price.replace(",", "")),
        "price_high": None,
        "unit": f"{amount:g}{amount_unit}" if amount is not None else None,
        "amount": amount,
        "amount_unit": amount_unit,
        "category": section,
        "url": f"{base_url}/#{external_id}",
        "image_url": urllib.parse.urljoin(base_url, image) if image else None,
        "scraped_at": captured_at,
    }


def parse_hanamedi_listing(html: str, base_url: str, captured_at: str, report=lambda note: None) -> list[dict]:
    rows, section = [], None
    for section_id, external_id, card in HANAMEDI_BLOCK.findall(html):
        if section_id:
            section = section_id
            continue
        row = hanamedi_row(external_id, card, section, base_url, captured_at)
        if row is None:
            report(f"하나약국 가격 없는 카드: {external_id}")
        else:
            rows.append(row)
    return rows


def collect_hanamedi(fetcher, captured_at: str, report=lambda note: None) -> list[dict]:
    """홈 페이지 하나에 1+1 기획전 상품이 다 실려 있다."""
    rows = parse_hanamedi_listing(get_html(fetcher, HANAMEDI_BASE), HANAMEDI_BASE, captured_at, report)
    if not rows:
        raise RuntimeError("하나약국 상품을 찾을 수 없음")
    return rows


def build_pairs(products: list[dict], pairs=PAIRS, report=lambda note: None) -> list[dict]:
    kr_products = [product for product in products if product["source"] in pair_table.KR_SOURCES]
    vn_products = [product for product in products if product["source"] in pair_table.VN_SOURCES]
    rows = []
    for pair in pairs:
        kr = resolve_side(pair.kr, kr_products, report)
        vn = resolve_side(pair.vn, vn_products, report)
        if kr is None or vn is None:
            report(f"페어 매칭 실패: {pair.pair_id} (한국 {'있음' if kr else '없음'}, 베트남 {'있음' if vn else '없음'})")
        rows.append({"pair_id": pair.pair_id, "category": pair.category, "note": pair.note, "kr_product": kr, "vn_product": vn, "matched": int(kr is not None and vn is not None)})
    return rows


def store(db_path: Path, products: list[dict], pair_rows: list[dict], rates: dict) -> None:
    rate_date = rates.get("rate_date") or datetime.fromisoformat(rates["captured_at"]).astimezone(decathlon.KST).date().isoformat()
    rates_json = rates["rates_json"] if "rates_json" in rates else json.dumps(rates["rates"], separators=(",", ":"), sort_keys=True)
    # id는 (source, external_id) 정렬 순서로 1부터 붙는다. D1에 옮길 때도 같은 순서라 페어의 id 참조가 그대로 맞는다.
    ordered = sorted(products, key=lambda product: (product["source"], product["external_id"]))
    ids = {(product["source"], product["external_id"]): index for index, product in enumerate(ordered, start=1)}

    def product_id(product):
        return ids[(product["source"], product["external_id"])] if product else None

    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)
        # 세 소스 수집이 모두 끝난 뒤에만 실행되므로, 실패 시 트랜잭션째 롤백되어 기존 데이터는 그대로 남는다.
        conn.execute("DELETE FROM pharmacy_pair")
        conn.execute("DELETE FROM pharmacy_product")
        conn.executemany(
            f"INSERT INTO pharmacy_product (id, {', '.join(PHARMACY_PRODUCT_COLUMNS)}) VALUES ({', '.join('?' * (len(PHARMACY_PRODUCT_COLUMNS) + 1))})",
            [[product_id(product), *(product[column] for column in PHARMACY_PRODUCT_COLUMNS)] for product in ordered],
        )
        conn.executemany(
            f"INSERT INTO pharmacy_pair ({', '.join(PAIR_COLUMNS)}) VALUES ({', '.join('?' * len(PAIR_COLUMNS))})",
            [
                (
                    row["pair_id"], row["category"], row["note"],
                    product_id(row["kr_product"]), product_id(row["vn_product"]),
                    int(row["kr_product"] is not None and row["vn_product"] is not None),
                )
                for row in pair_rows
            ],
        )
        conn.execute(
            "INSERT INTO fx_rate (rate_date, captured_at, rates_json) VALUES (?, ?, ?) "
            "ON CONFLICT(rate_date) DO UPDATE SET captured_at = excluded.captured_at, rates_json = excluded.rates_json",
            (rate_date, rates["captured_at"], rates_json),
        )


def main() -> None:
    # playwright는 실행 시점에만 필요하다.
    from duoc_hoi.decathlon.fetchers import BrowserFetcher

    captured_at = datetime.now().astimezone().isoformat(timespec="seconds")
    rates = decathlon.fetch_rates()
    started = time.time()
    products = []
    with BrowserFetcher() as fetcher:

        def report(note: str) -> None:
            print(f"{note}\n{fetcher.diagnostics()}", file=sys.stderr, flush=True)

        vn_urls = [pair.vn.url for pair in PAIRS if pair.vn.url]
        kr_urls = [pair.kr.url for pair in PAIRS if pair.kr.url]
        steps = (
            ("longchau", lambda: collect_longchau(fetcher, [pair.vn.query for pair in PAIRS if pair.vn.query], captured_at, report=report, urls=[url for url in vn_urls if "nhathuoclongchau.com.vn" in url])),
            ("pharmacity", lambda: collect_pharmacity(fetcher, [url for url in vn_urls if "pharmacity.vn" in url], captured_at, report=report)),
            ("barkiri", lambda: collect_barkiri(fetcher, [pair.kr.query for pair in PAIRS if pair.kr.query], captured_at, report=report, urls=[url for url in kr_urls if "barkiri.com" in url])),
            ("medic10", lambda: collect_medic10(fetcher, [url for url in kr_urls if "medic10.com" in url], captured_at, report=report)),
            ("hanamedi", lambda: collect_hanamedi(fetcher, captured_at, report=report)),
        )
        for label, collect in steps:
            products += collect()
            print(f"{label} 수집 완료: 누적 {len(products)}건, {time.time() - started:.0f}초", flush=True)
        pair_rows = build_pairs(products, report=report)
    store(DB_PATH, products, pair_rows, {"captured_at": captured_at, "rates": rates})
    with sqlite3.connect(DB_PATH) as conn:
        counts = dict(conn.execute("SELECT source, COUNT(*) FROM pharmacy_product GROUP BY source").fetchall())
        worth = conn.execute("SELECT COUNT(*) FROM pharmacy_compare WHERE grade IS NOT NULL").fetchone()[0]
    matched = [row["pair_id"] for row in pair_rows if row["matched"]]
    print(f"소스별 건수: {counts}")
    print(f"페어 {len(pair_rows)}개 중 양쪽 매칭 {len(matched)}개, 한쪽이라도 없음: {[row['pair_id'] for row in pair_rows if not row['matched']]}")
    print(f"사기 좋은 페어(한국보다 10% 이상 싼 것) {worth}개, 1 USD = {rates['KRW']} KRW = {rates['VND']} VND")
    print(f"DB: {DB_PATH}")


if __name__ == "__main__":
    main()
