"""pharmacy scrape.py의 스키마·저장·수집기 테스트 (네트워크·브라우저 없음)."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from duoc_hoi.decathlon.fetchers import PageError
from duoc_hoi.pharmacy import pairs, scrape

# 1 USD = 1,000 KRW = 10,000 VND, 즉 1 VND = 0.1 KRW
RATES = {"captured_at": "2026-12-31T10:00:00+09:00", "rates": {"USD": 1.0, "KRW": 1000.0, "VND": 10000.0}}


def product(source, external_id, name, price, *, unit=None, amount=None, amount_unit=None):
    return {
        "source": source,
        "external_id": external_id,
        "name": name,
        "brand": "브랜드",
        "price": price,
        "price_high": None,
        "unit": unit,
        "amount": amount,
        "amount_unit": amount_unit,
        "category": "skin",
        "url": f"https://example.test/{source}/{external_id}",
        "image_url": None,
        "scraped_at": RATES["captured_at"],
    }


def pair_row(pair_id, kr, vn):
    return {"pair_id": pair_id, "category": "skin", "note": None, "kr_product": kr, "vn_product": vn}


class ParseAmountTest(unittest.TestCase):
    def test_weight_and_volume_units(self):
        self.assertEqual(scrape.parse_amount("30g"), (30.0, "g"))
        self.assertEqual(scrape.parse_amount("Tuýp X 82g"), (82.0, "g"))
        self.assertEqual(scrape.parse_amount("100ml"), (100.0, "ml"))

    def test_count_units(self):
        self.assertEqual(scrape.parse_amount("Hộp 12 Cái"), (12.0, "개"))
        self.assertEqual(scrape.parse_amount("30정"), (30.0, "정"))
        self.assertEqual(scrape.parse_amount("Hộp 1 vỉ 4 viên"), (4.0, "정"))

    def test_multiplies_pack_sizes(self):
        self.assertEqual(scrape.parse_amount("Hộp 2 Vỉ x 2 Viên"), (4.0, "정"))
        self.assertEqual(scrape.parse_amount("Hộp 10 Vỉ x 10 Viên"), (100.0, "정"))
        self.assertEqual(scrape.parse_amount("Hộp 30 Gói X 5ml"), (150.0, "ml"))
        self.assertEqual(scrape.parse_amount("Hộp 12 Chai X 20g"), (240.0, "g"))
        # 곱셈 앞의 다른 숫자(강도)는 곱하지 않는다.
        self.assertEqual(scrape.parse_amount("Thuốc Daygra 50mg điều trị (1 vỉ x 4 viên)"), (4.0, "정"))

    def test_sums_plus_joined_counts(self):
        self.assertEqual(scrape.parse_amount("30정+30정"), (60.0, "정"))
        self.assertEqual(scrape.parse_amount("7팩+7팩"), (14.0, "팩"))

    def test_keeps_sachet_capsule_sheet_units_distinct(self):
        self.assertEqual(scrape.parse_amount("7팩"), (7.0, "팩"))
        self.assertEqual(scrape.parse_amount("30캡슐"), (30.0, "캡슐"))
        self.assertEqual(scrape.parse_amount("10매"), (10.0, "매"))
        self.assertEqual(scrape.parse_amount("Hộp 24 Gói"), (24.0, "포"))

    def test_unparsable(self):
        self.assertEqual(scrape.parse_amount("Tuýp"), (None, None))
        self.assertEqual(scrape.parse_amount(None), (None, None))
        self.assertEqual(scrape.parse_amount(""), (None, None))
        self.assertEqual(scrape.parse_amount("500mg"), (None, None))
        self.assertEqual(scrape.parse_amount("3개월"), (None, None))


class BuildPairsTest(unittest.TestCase):
    def test_url_override_resolves_to_the_fetched_product(self):
        kr = product("hanamedi", "product-2", "비아그라 30정+비아그라 30정", 160000.0, amount=60.0, amount_unit="정")
        vn = product("pharmacity", "daygra-50mg", "Thuốc Daygra 50mg (1 vỉ x 4 viên)", 112000.0, unit="4정", amount=4.0, amount_unit="정")
        vn["url"] = DAYGRA50_URL
        seed = pairs.Pair("viagra", "ed", None, pairs.PairSide(query="비아그라 60정"), pairs.PairSide(url=DAYGRA50_URL))

        rows = scrape.build_pairs([kr, vn], pairs=[seed], report=lambda note: None)

        self.assertEqual((rows[0]["matched"], rows[0]["kr_product"], rows[0]["vn_product"]), (1, kr, vn))

    def test_kr_url_override_resolves_online_mall_product(self):
        # 발키리에 없는 병행수입품은 한국 온라인 몰 상품을 URL로 가리킨다.
        kr = product("medic10", "sensidaily", "비판텐 센시데일리 모이스처라이저 Bepanthen SensiDaily 200ml", 35900.0, unit="200ml", amount=200.0, amount_unit="ml")
        kr["url"] = MEDIC10_URL
        vn = product("pharmacity", "bepanthen-sensidaily", "Kem Bepanthen Sensidaily dưỡng ẩm, bảo vệ da nhạy cảm (200ml)", 599000.0, unit="200ml", amount=200.0, amount_unit="ml")
        seed = pairs.Pair("bepanthen-sensidaily", "skin", None, pairs.PairSide(url=MEDIC10_URL), pairs.PairSide(url=vn["url"]))

        rows = scrape.build_pairs([kr, vn], pairs=[seed], report=lambda note: None)

        self.assertEqual((rows[0]["matched"], rows[0]["kr_product"], rows[0]["vn_product"]), (1, kr, vn))

    def test_marks_unmatched_pairs(self):
        kr = product("barkiri", "p97", "비판텐 연고 30g", 9500.0)
        seed = pairs.Pair("only-kr", "skin", None, pairs.PairSide(query="비판텐 연고 30g"), pairs.PairSide(query="bepanthen"))
        notes = []

        rows = scrape.build_pairs([kr], pairs=[seed], report=notes.append)

        self.assertEqual(rows[0]["matched"], 0)
        self.assertIs(rows[0]["kr_product"], kr)
        self.assertIsNone(rows[0]["vn_product"])
        self.assertTrue(any("only-kr" in note for note in notes), notes)

    def test_matches_each_side_from_its_own_sources(self):
        # 이름이 같아도 베트남 소스 상품은 한국 쪽으로 묶이면 안 된다.
        vn_decoy = product("longchau", "x", "비판텐 연고 30g", 1.0)
        kr = product("barkiri", "p97", "비판텐 연고 30g", 9500.0)
        vn = product("longchau", "bepanthen", "Bepanthen Cream 30g", 3600.0)
        seed = pairs.Pair("bepanthen", "skin", None, pairs.PairSide(query="비판텐 연고 30g"), pairs.PairSide(query="bepanthen"))

        rows = scrape.build_pairs([vn_decoy, kr, vn], pairs=[seed])

        self.assertEqual(rows[0]["matched"], 1)
        self.assertIs(rows[0]["kr_product"], kr)
        self.assertIs(rows[0]["vn_product"], vn)


class StoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db_path = Path(tmp.name) / "test.sqlite"

    def query(self, sql):
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(sql)]

    def test_assigns_ids_in_source_order(self):
        products = [product("longchau", "b", "B", 1.0), product("barkiri", "a", "A", 2.0), product("hanamedi", "c", "C", 3.0)]
        expected = [("barkiri", "a", 1), ("hanamedi", "c", 2), ("longchau", "b", 3)]

        scrape.store(self.db_path, products, [], RATES)
        scrape.store(self.db_path, list(reversed(products)), [], RATES)

        rows = self.query("SELECT source, external_id, id FROM pharmacy_product ORDER BY id")
        self.assertEqual([(row["source"], row["external_id"], row["id"]) for row in rows], expected)

    def test_store_keeps_previous_rows_on_integrity_error(self):
        first = product("barkiri", "a", "A", 1.0)
        scrape.store(self.db_path, [first], [], RATES)

        with self.assertRaises(sqlite3.IntegrityError):
            scrape.store(self.db_path, [product("barkiri", "z", "Z", 9.0), first, first], [], RATES)

        rows = self.query("SELECT source, external_id, id FROM pharmacy_product ORDER BY id")
        self.assertEqual([(row["source"], row["external_id"], row["id"]) for row in rows], [("barkiri", "a", 1)])

    def test_pharmacy_compare_grades_worth_buying(self):
        # 12,000동 = 1,200원: 88% 싸고 한국가의 10배를 넘지 않아 등급 5.
        cheap_kr, cheap_vn = product("barkiri", "k1", "싼약", 10000.0), product("longchau", "v1", "Cheap", 12000.0)
        marginal_kr, marginal_vn = product("barkiri", "k2", "그냥약", 10000.0), product("longchau", "v2", "Marginal", 96000.0)
        outlier_kr, outlier_vn = product("barkiri", "k3", "이상약", 100000.0), product("longchau", "v3", "Outlier", 9000.0)
        vn_only = product("longchau", "v4", "VnOnly", 5000.0)
        products = [cheap_kr, cheap_vn, marginal_kr, marginal_vn, outlier_kr, outlier_vn, vn_only]
        pair_rows = [pair_row("cheap", cheap_kr, cheap_vn), pair_row("marginal", marginal_kr, marginal_vn), pair_row("outlier", outlier_kr, outlier_vn), pair_row("vn-only", None, vn_only)]

        scrape.store(self.db_path, products, pair_rows, RATES)
        view = {row["pair_id"]: row for row in self.query("SELECT * FROM pharmacy_compare")}

        self.assertEqual((view["cheap"]["vn_price_krw"], view["cheap"]["cheaper_pct"], view["cheap"]["grade"], view["cheap"]["basis"]), (1200.0, 88.0, 5, "total"))
        self.assertEqual((view["marginal"]["vn_price_krw"], view["marginal"]["cheaper_pct"], view["marginal"]["grade"]), (9600.0, 4.0, None))
        self.assertEqual((view["outlier"]["vn_price_krw"], view["outlier"]["grade"]), (900.0, None))
        self.assertEqual((view["vn-only"]["in_kr"], view["vn-only"]["in_vn"], view["vn-only"]["grade"], view["vn-only"]["kr_name"]), (0, 1, None, None))

    def test_grades_on_unit_price_when_both_sides_parse(self):
        # 한국 1+1 60정(2,667원/정) 대 베트남 2정(1,000원/정): 총가격으로는 98.8%라 10배 규칙에 걸리지만 단량으로는 62.5%라 등급 5.
        kr = product("hanamedi", "product-5", "시알리스 30정+시알리스 30정", 160000.0, unit="60정", amount=60.0, amount_unit="정")
        vn = product("pharmacity", "stella10", "Thuốc Tadalafil 10mg (1 vỉ x 2 viên)", 20000.0, unit="2정", amount=2.0, amount_unit="정")
        # 볼타렌: 총가격은 26.5% 싸지만 g당(96원 vs 176원)은 베트남이 더 비싸다.
        kr_g = product("barkiri", "p544", "볼타렌 에멀겔 50g", 4800.0, unit="50g", amount=50.0, amount_unit="g")
        vn_g = product("longchau", "voltaren", "Gel Voltaren Emulgel (20g)", 35280.0, unit="20g", amount=20.0, amount_unit="g")
        pair_rows = [pair_row("stella", kr, vn), pair_row("voltaren", kr_g, vn_g)]

        scrape.store(self.db_path, [kr, vn, kr_g, vn_g], pair_rows, RATES)
        view = {row["pair_id"]: row for row in self.query("SELECT * FROM pharmacy_compare")}

        self.assertEqual((view["stella"]["basis"], view["stella"]["kr_unit_price"], view["stella"]["vn_unit_price_krw"]), ("unit", 160000.0 / 60, 1000.0))
        self.assertEqual((view["stella"]["cheaper_pct"], view["stella"]["grade"]), (62.5, 5))
        self.assertEqual((view["voltaren"]["basis"], view["voltaren"]["cheaper_pct"], view["voltaren"]["grade"]), ("unit", -83.8, None))

    def test_unit_price_requires_matching_units(self):
        kr_g = product("barkiri", "k1", "A연고 30g", 30000.0, unit="30g", amount=30.0, amount_unit="g")
        vn_g = product("longchau", "v1", "A 30g", 8000.0, unit="30g", amount=30.0, amount_unit="g")
        kr_mix = product("barkiri", "k2", "B연고 30g", 30000.0, unit="30g", amount=30.0, amount_unit="g")
        vn_mix = product("longchau", "v2", "B 30 viên", 8000.0, unit="30 viên", amount=30.0, amount_unit="정")
        pair_rows = [pair_row("gram", kr_g, vn_g), pair_row("mixed", kr_mix, vn_mix)]

        scrape.store(self.db_path, [kr_g, vn_g, kr_mix, vn_mix], pair_rows, RATES)
        view = {row["pair_id"]: row for row in self.query("SELECT * FROM pharmacy_compare")}

        self.assertEqual((view["gram"]["kr_unit_price"], view["gram"]["vn_unit_price_krw"]), (1000.0, 800.0 / 30))
        self.assertEqual((view["mixed"]["kr_unit_price"], view["mixed"]["vn_unit_price_krw"], view["mixed"]["basis"]), (None, None, "total"))


class ScriptedFetcher:
    """미리 정한 응답 (HTML 또는 예외)을 순서대로 돌려주는 fetcher 대역. replies가 URL dict면 URL별로 돌려준다."""

    def __init__(self, *replies):
        self.by_url = isinstance(replies[0], dict) if replies else False
        self.pages = replies[0] if self.by_url else None
        self.replies = [] if self.by_url else list(replies)
        self.requests = []

    def html(self, url):
        self.requests.append(url)
        reply = self.pages[url] if self.by_url else self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class GetHtmlTest(unittest.TestCase):
    def test_retries_429_and_5xx_then_succeeds(self):
        fetcher = ScriptedFetcher(PageError("HTTP 429", 429), PageError("HTTP 503", 503), "<html>ok</html>")
        sleeps = []

        html = scrape.get_html(fetcher, "https://example.test/a", sleep=sleeps.append)

        self.assertEqual(html, "<html>ok</html>")
        self.assertEqual(len(fetcher.requests), 3)
        self.assertEqual(sleeps, [3, 10])

    def test_gives_up_after_three_retries(self):
        fetcher = ScriptedFetcher(*[PageError("HTTP 500", 500)] * 4)
        sleeps = []

        with self.assertRaises(PageError):
            scrape.get_html(fetcher, "https://example.test/a", sleep=sleeps.append)

        self.assertEqual(len(fetcher.requests), 4)
        self.assertEqual(sleeps, [3, 10, 30])

    def test_does_not_retry_other_errors(self):
        for error in (PageError("HTTP 404", 404), RuntimeError("차단 가능성")):
            with self.subTest(error=error):
                fetcher = ScriptedFetcher(error, "<html>never</html>")
                sleeps = []

                with self.assertRaises(type(error)):
                    scrape.get_html(fetcher, "https://example.test/a", sleep=sleeps.append)

                self.assertEqual(len(fetcher.requests), 1)
                self.assertEqual(sleeps, [])


def longchau_item(slug, name, price, spec, *, brand="Bayer", final=None):
    return {
        "sku": "00000001",
        "name": name.upper(),
        "webName": name,
        "image": f"https://cdn.example/{slug}.jpg",
        "slug": slug,
        "specification": spec,
        "brand": brand,
        "category": [{"name": "Thuốc", "slug": "thuoc"}],
        "price": {"measureUnitName": "Hộp", "price": price, "discount": {"finalPrice": price if final is None else final, "price": price, "discountPrice": 0}},
    }


def longchau_search_html(products, keyword="sildenafil"):
    data = {"props": {"pageProps": {"keyword": keyword, "initProducts": {"products": products, "totalCount": len(products)}}}}
    return f'<html><head></head><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(data, ensure_ascii=False)}</script></body></html>'


VIAGRA = longchau_item("thuoc/viagra-100mg-pfizer-1x1-19983.html", "Thuốc Viagra 100mg Viatris điều trị rối loạn cương dương (1 vỉ x 1 viên)", None, "Hộp 1 Vỉ x 1 Viên", brand="VIATRIS")
CANESTEN = longchau_item("thuoc/canesten-cream-4398.html", "Kem bôi Canesten Cream Bayer điều trị nấm da, nấm men (20g)", 59000, "Tuýp X 20g", final=49000)
DAYGRA = longchau_item("thuoc/daygra-50-4066.html", "Thuốc Daygra 50 Abbott điều trị rối loạn cương dương (4 viên)", None, "Hộp 4 Viên", brand="Abbott")


class LongchauParseTest(unittest.TestCase):
    def test_parses_search_results(self):
        rows = scrape.parse_longchau_search(longchau_search_html([CANESTEN, VIAGRA]), "2026-12-31T10:00:00+09:00")

        canesten, viagra = rows
        self.assertEqual(canesten["source"], "longchau")
        self.assertEqual(canesten["external_id"], "thuoc/canesten-cream-4398.html")
        self.assertEqual(canesten["name"], "Kem bôi Canesten Cream Bayer điều trị nấm da, nấm men (20g)")
        self.assertEqual((canesten["price"], canesten["price_high"]), (49000.0, None))
        self.assertEqual((canesten["unit"], canesten["amount"], canesten["amount_unit"]), ("Tuýp X 20g", 20.0, "g"))
        self.assertEqual(canesten["url"], "https://nhathuoclongchau.com.vn/thuoc/canesten-cream-4398.html")
        self.assertEqual((canesten["brand"], canesten["category"], canesten["scraped_at"]), ("Bayer", "thuoc", "2026-12-31T10:00:00+09:00"))
        self.assertEqual((viagra["price"], viagra["amount"], viagra["amount_unit"]), (None, 1.0, "정"))

    def test_raises_when_page_has_no_data(self):
        with self.assertRaisesRegex(RuntimeError, "NEXT_DATA"):
            scrape.parse_longchau_search("<html></html>", "2026-12-31T10:00:00+09:00")
        with self.assertRaisesRegex(RuntimeError, "검색 결과"):
            scrape.parse_longchau_search(longchau_search_html([], keyword="zzz").replace("initProducts", "something"), "2026-12-31T10:00:00+09:00")


class LongchauCollectTest(unittest.TestCase):
    def test_searches_each_unique_query_and_dedupes(self):
        pages = {
            "https://nhathuoclongchau.com.vn/tim-kiem?s=sildenafil": longchau_search_html([VIAGRA, DAYGRA]),
            "https://nhathuoclongchau.com.vn/tim-kiem?s=tiger+balm": longchau_search_html([CANESTEN, VIAGRA], keyword="tiger balm"),
        }
        fetcher = ScriptedFetcher(pages)
        pauses, notes = [], []

        rows = scrape.collect_longchau(fetcher, ["sildenafil", "tiger balm", "sildenafil"], "2026-12-31T10:00:00+09:00", pause=pauses.append, report=notes.append)

        self.assertEqual(sorted(row["external_id"] for row in rows), sorted([VIAGRA["slug"], DAYGRA["slug"], CANESTEN["slug"]]))
        self.assertEqual(fetcher.requests, list(pages))
        self.assertEqual(len(pauses), 2)
        self.assertTrue(any("sildenafil" in note and "2건" in note for note in notes), notes)

    def test_stops_when_nothing_found(self):
        fetcher = ScriptedFetcher({"https://nhathuoclongchau.com.vn/tim-kiem?s=zzz": longchau_search_html([], keyword="zzz")})

        with self.assertRaisesRegex(RuntimeError, "Long Châu"):
            scrape.collect_longchau(fetcher, ["zzz"], "2026-12-31T10:00:00+09:00", pause=lambda seconds: None)


def barkiri_search_html(items):
    cards = "".join(
        f'<a class="product-card block my-8" href="/products/{external_id}"><div><p class="mb-0.5 truncate">피부·여드름·상처</p>'
        f'<h3 class="font-semibold text-gray-900 text-sm mb-1 truncate">{name}</h3><span class="text-lg font-bold">4,800<!-- -->원</span></div></a>'
        for external_id, name in items
    )
    return f'<html><body><h1 class="sr-only">검색 결과</h1><div class="space-y-4">{cards}</div></body></html>'


def barkiri_product_html(*, name="비판텐 연고 30g", low=9500, high=15000, brand="비판텐", url="https://barkiri.com/products/p97", single=False):
    if single:
        offers = {"@type": "Offer", "priceCurrency": "KRW", "price": low}
    else:
        offers = {"@type": "AggregateOffer", "priceCurrency": "KRW", "price": low, "lowPrice": low, "highPrice": high, "offerCount": 66}
    data = {
        "@context": "https://schema.org", "@type": ["Product", "Drug"], "name": name,
        "image": "https://imagedelivery.net/x/barkiri/product/p97/w=1200", "url": url, "category": "일반의약품(OTC)",
        "brand": {"@type": "Brand", "name": brand}, "manufacturer": {"@type": "Organization", "name": "바이엘코리아(주)"},
        "offers": offers,
    }
    return f'<html><head><script type="application/ld+json">{json.dumps(data, ensure_ascii=False)}</script></head><body></body></html>'


class BarkiriParseTest(unittest.TestCase):
    def test_parses_search_cards(self):
        html = barkiri_search_html([("p544", "볼타렌 에멀겔 50g"), ("p816", "비아핀 에멀젼 46.5g"), ("p544", "볼타렌 에멀겔 50g")])

        self.assertEqual(scrape.parse_barkiri_search(html), [("p544", "볼타렌 에멀겔 50g"), ("p816", "비아핀 에멀젼 46.5g")])

    def test_parses_product_page(self):
        row = scrape.parse_barkiri_product(barkiri_product_html(), "https://barkiri.com/products/p97", "2026-12-31T10:00:00+09:00")

        self.assertEqual(row["source"], "barkiri")
        self.assertEqual(row["external_id"], "p97")
        self.assertEqual(row["name"], "비판텐 연고 30g")
        self.assertEqual((row["price"], row["price_high"]), (9500.0, 15000.0))
        self.assertEqual((row["unit"], row["amount"], row["amount_unit"]), ("30g", 30.0, "g"))
        self.assertEqual((row["brand"], row["category"], row["image_url"]), ("비판텐", "일반의약품(OTC)", "https://imagedelivery.net/x/barkiri/product/p97/w=1200"))
        self.assertEqual((row["url"], row["scraped_at"]), ("https://barkiri.com/products/p97", "2026-12-31T10:00:00+09:00"))

    def test_parses_single_offer_page(self):
        # 약국이 한 곳이면 AggregateOffer 대신 Offer 하나만 온다.
        html = barkiri_product_html(name="비스텐 연고 50g", low=6000, url="https://barkiri.com/products/p1701", single=True)

        row = scrape.parse_barkiri_product(html, "https://barkiri.com/products/p1701", "2026-12-31T10:00:00+09:00")

        self.assertEqual((row["price"], row["price_high"]), (6000.0, None))

    def test_raises_when_price_missing(self):
        html = barkiri_product_html(low=None, high=None)

        with self.assertRaisesRegex(RuntimeError, "가격"):
            scrape.parse_barkiri_product(html, "https://barkiri.com/products/p97", "2026-12-31T10:00:00+09:00")


class BarkiriCollectTest(unittest.TestCase):
    def test_searches_queries_then_fetches_each_candidate_once(self):
        pages = {
            "https://barkiri.com/search?term=%EB%B9%84%ED%8C%90%ED%85%90": barkiri_search_html([("p97", "비판텐 연고 30g"), ("p802", "비판텐 연고 100g")]),
            "https://barkiri.com/products/p97": barkiri_product_html(),
            "https://barkiri.com/products/p802": barkiri_product_html(name="비판텐 연고 100g", low=20900, high=25000, url="https://barkiri.com/products/p802"),
            "https://barkiri.com/search?term=%ED%83%80%EC%9D%B4%EA%B1%B0%EB%B0%A4": barkiri_search_html([]),
        }
        fetcher = ScriptedFetcher(pages)
        pauses, notes = [], []

        rows = scrape.collect_barkiri(fetcher, ["비판텐", "타이거밤", "비판텐"], "2026-12-31T10:00:00+09:00", pause=pauses.append, report=notes.append)

        self.assertEqual([row["external_id"] for row in rows], ["p97", "p802"])
        self.assertEqual(fetcher.requests, list(pages))
        self.assertEqual(len(pauses), 4)  # 요청마다 한 번: 검색 2 + 상품 페이지 2
        self.assertTrue(any("타이거밤" in note and "0건" in note for note in notes), notes)

    def test_fetches_only_top_five_candidates_per_query(self):
        ids = [f"p{n}" for n in range(1, 8)]
        pages = {"https://barkiri.com/search?term=%EB%B9%84%ED%8C%90%ED%85%90": barkiri_search_html([(i, f"약 {i}") for i in ids])}
        for external_id in ids[:5]:
            url = f"https://barkiri.com/products/{external_id}"
            pages[url] = barkiri_product_html(url=url)

        rows = scrape.collect_barkiri(ScriptedFetcher(pages), ["비판텐"], "2026-12-31T10:00:00+09:00", pause=lambda seconds: None)

        self.assertEqual([row["external_id"] for row in rows], ids[:5])

    def test_skips_product_pages_without_price(self):
        pages = {
            "https://barkiri.com/search?term=%EB%B9%84%ED%8C%90%ED%85%90": barkiri_search_html([("p97", "비판텐 연고 30g"), ("p1701", "비스텐 연고 50g")]),
            "https://barkiri.com/products/p97": barkiri_product_html(),
            "https://barkiri.com/products/p1701": barkiri_product_html(low=None, high=None, url="https://barkiri.com/products/p1701"),
        }
        notes = []

        rows = scrape.collect_barkiri(ScriptedFetcher(pages), ["비판텐"], "2026-12-31T10:00:00+09:00", pause=lambda seconds: None, report=notes.append)

        self.assertEqual([row["external_id"] for row in rows], ["p97"])
        self.assertTrue(any("p1701" in note for note in notes), notes)


def hanamedi_card(external_id, name, price, image="/img/product/2.webp"):
    onclick = f"openOrderModal('{name}', '{price:,}원', '{image}')" if price is not None else ""
    bold = f'<span class="font-extrabold">{price:,}<span>원</span></span>' if price is not None else ""
    return (
        f'<article id="{external_id}" class="group bg-slate-50">'
        f'<span class="text-blue-600">남성 활력 강화</span><h3 class="font-bold text-slate-900">{name}</h3>'
        f'<span class="line-through">300,000원</span>{bold}'
        f'<button onclick="{onclick}">주문하기</button></article>'
    )


def hanamedi_home_html(cards, section="male-vitality"):
    return f'<html><body><section id="{section}"><div class="grid">{"".join(cards)}</div></section></body></html>'


class HanamediParseTest(unittest.TestCase):
    def test_prefers_sale_price(self):
        html = hanamedi_home_html([hanamedi_card("product-2", "비아그라 30정+비아그라 30정", 160000)])

        row = scrape.parse_hanamedi_listing(html, "https://hanamedi.com", "2026-12-31T10:00:00+09:00", report=lambda note: None)[0]

        self.assertEqual((row["price"], row["price_high"]), (160000.0, None))

    def test_parses_name_unit_and_links(self):
        html = hanamedi_home_html([hanamedi_card("product-2", "비아그라 30정+비아그라 30정", 160000)])

        row = scrape.parse_hanamedi_listing(html, "https://hanamedi.com", "2026-12-31T10:00:00+09:00", report=lambda note: None)[0]

        self.assertEqual((row["source"], row["external_id"]), ("hanamedi", "product-2"))
        self.assertEqual((row["name"], row["brand"]), ("비아그라 30정+비아그라 30정", "비아그라"))
        self.assertEqual((row["unit"], row["amount"], row["amount_unit"]), ("60정", 60.0, "정"))
        self.assertEqual((row["url"], row["image_url"]), ("https://hanamedi.com/#product-2", "https://hanamedi.com/img/product/2.webp"))
        self.assertEqual((row["category"], row["scraped_at"]), ("male-vitality", "2026-12-31T10:00:00+09:00"))

    def test_skips_cards_without_price(self):
        html = hanamedi_home_html([hanamedi_card("product-2", "비아그라 30정+비아그라 30정", 160000), hanamedi_card("product-9", "아이코스 30캡슐+30캡슐", None)])
        notes = []

        rows = scrape.parse_hanamedi_listing(html, "https://hanamedi.com", "2026-12-31T10:00:00+09:00", report=notes.append)

        self.assertEqual([row["external_id"] for row in rows], ["product-2"])
        self.assertTrue(any("product-9" in note for note in notes), notes)


class HanamediCollectTest(unittest.TestCase):
    def test_fetches_home_once(self):
        pages = {"https://hanamedi.com": hanamedi_home_html([hanamedi_card("product-2", "비아그라 30정+비아그라 30정", 160000)])}
        fetcher = ScriptedFetcher(pages)

        rows = scrape.collect_hanamedi(fetcher, "2026-12-31T10:00:00+09:00", report=lambda note: None)

        self.assertEqual([row["external_id"] for row in rows], ["product-2"])
        self.assertEqual(fetcher.requests, ["https://hanamedi.com"])

    def test_stops_when_no_products(self):
        with self.assertRaisesRegex(RuntimeError, "하나약국"):
            scrape.collect_hanamedi(ScriptedFetcher({"https://hanamedi.com": "<html></html>"}), "2026-12-31T10:00:00+09:00")


def longchau_product_html(slug="thuoc/canesten-cream-4398.html", name="Kem bôi Canesten Cream Bayer (20g)", price=59000, spec="Tuýp X 20g"):
    product = {
        "sku": "00001554", "name": name.upper(), "webName": name, "slug": slug, "specification": spec, "brand": "Bayer",
        "primaryImage": {"url": f"https://cdn.example/{slug}.png"},
        "categories": [{"name": "Thuốc", "slug": "thuoc"}],
        "prices": [{"measureUnitName": "Tuýp", "isDefault": True, "isSellDefault": True, "price": price, "productSpecs": spec}],
    }
    data = {"props": {"pageProps": {"product": product}}}
    return f'<html><head><script id="__NEXT_DATA__" type="application/json">{json.dumps(data, ensure_ascii=False)}</script></head><body></body></html>'


class UrlOverrideTest(unittest.TestCase):
    """PairSide(url=...)은 검색에 안 나오는 상품을 직접 연다."""

    def test_barkiri_fetches_override_url_directly(self):
        pages = {
            "https://barkiri.com/search?term=%ED%83%80%EC%9D%B4%EA%B1%B0%EB%B0%A4": barkiri_search_html([]),
            "https://barkiri.com/products/p4242": barkiri_product_html(name="타이거밤 화이트 30g", low=12000, high=15000, url="https://barkiri.com/products/p4242"),
        }
        notes = []

        rows = scrape.collect_barkiri(ScriptedFetcher(pages), ["타이거밤"], "2026-12-31T10:00:00+09:00", pause=lambda s: None, report=notes.append, urls=["https://barkiri.com/products/p4242"])

        self.assertEqual([(row["external_id"], row["name"], row["price"]) for row in rows], [("p4242", "타이거밤 화이트 30g", 12000.0)])
        self.assertTrue(any("4242" in note for note in notes), notes)

    def test_longchau_override_must_be_a_product_page(self):
        with self.assertRaisesRegex(RuntimeError, "상품 페이지가 아님"):
            scrape.parse_longchau_product('<script id="__NEXT_DATA__" type="application/json">{"props": {"pageProps": {"home": {}}}}</script>', "https://nhathuoclongchau.com.vn/x.html", "2026-12-31T10:00:00+09:00")

    def test_longchau_fetches_override_url_directly(self):
        pages = {
            "https://nhathuoclongchau.com.vn/tim-kiem?s=zzz": longchau_search_html([], keyword="zzz"),
            "https://nhathuoclongchau.com.vn/thuoc/canesten-cream-4398.html": longchau_product_html(),
        }

        rows = scrape.collect_longchau(ScriptedFetcher(pages), ["zzz"], "2026-12-31T10:00:00+09:00", pause=lambda s: None, urls=["https://nhathuoclongchau.com.vn/thuoc/canesten-cream-4398.html"])

        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["external_id"], rows[0]["price"], rows[0]["amount"], rows[0]["amount_unit"]), ("thuoc/canesten-cream-4398.html", 59000.0, 20.0, "g"))
        self.assertEqual(rows[0]["image_url"], "https://cdn.example/thuoc/canesten-cream-4398.html.png")


class BarkiriRobustnessTest(unittest.TestCase):
    def test_sums_plus_joined_counts_in_product_name(self):
        html = barkiri_product_html(name="더마틱스 리페어 스팟패치 듀오팩 (6매+15매)", low=14000, high=14000)

        row = scrape.parse_barkiri_product(html, "https://barkiri.com/products/p2406", "2026-12-31T10:00:00+09:00")

        self.assertEqual((row["unit"], row["amount"], row["amount_unit"]), ("21매", 21.0, "매"))

    def test_product_page_http_error_aborts_instead_of_skipping(self):
        # 차단·404는 "가격 없음"과 달리 수집 전체를 멈춰야 한다. 부분 결과로 DB를 덮으면 안 된다.
        pages = {
            "https://barkiri.com/search?term=%EB%B9%84%ED%8C%90%ED%85%90": barkiri_search_html([("p97", "비판텐 연고 30g"), ("p404", "사라진 약")]),
            "https://barkiri.com/products/p97": barkiri_product_html(),
            "https://barkiri.com/products/p404": PageError("HTTP 404", 404),
        }

        with self.assertRaises(PageError):
            scrape.collect_barkiri(ScriptedFetcher(pages), ["비판텐"], "2026-12-31T10:00:00+09:00", pause=lambda s: None)


DAYGRA50_URL = "https://www.pharmacity.vn/daygra-50mg-1-vi-x-4-vienhop.html"


def pharmacity_product_html(*, title="Thuốc Daygra 50mg điều trị rối loạn cương dương ở nam giới (1 vỉ x 4 viên)", price=112000, url=DAYGRA50_URL):
    variant = "" if price is None else f'\\"variants\\":{{\\"Hop\\":{{\\"unit\\":\\"Hop\\",\\"price\\":{price},\\"limit_quantity\\":50,\\"price_format\\":\\"112.000 ₫\\"}}}}'
    return (
        f"<html><head><title>{title}</title>"
        f'<meta property="og:title" content="{title}"><meta property="og:image" content="https://prod-cdn.pharmacity.io/x.png">'
        f'<link rel="canonical" href="{url}"></head><body><h1>Thuốc Daygra 50 Abbott điều trị rối loạn cương dương (4 viên)</h1>'
        f'<script>self.__next_f.push([1,"{variant}"])</script></body></html>'
    )


class PharmacityParseTest(unittest.TestCase):
    def test_parses_product_page(self):
        row = scrape.parse_pharmacity_product(pharmacity_product_html(), DAYGRA50_URL, "2026-12-31T10:00:00+09:00")

        self.assertEqual((row["source"], row["external_id"]), ("pharmacity", "daygra-50mg-1-vi-x-4-vienhop.html"))
        self.assertEqual((row["name"], row["brand"]), ("Thuốc Daygra 50mg điều trị rối loạn cương dương ở nam giới (1 vỉ x 4 viên)", "Daygra"))
        self.assertEqual((row["price"], row["price_high"]), (112000.0, None))
        self.assertEqual((row["unit"], row["amount"], row["amount_unit"]), ("4정", 4.0, "정"))
        self.assertEqual((row["url"], row["image_url"], row["category"]), (DAYGRA50_URL, "https://prod-cdn.pharmacity.io/x.png", "pharmacity"))
        self.assertEqual(row["scraped_at"], "2026-12-31T10:00:00+09:00")

    def test_keeps_product_without_price(self):
        # 팜시티도 일부 처방약은 "Liên hệ"로 가격을 숨긴다. 상품은 있으니 가격만 비운다.
        row = scrape.parse_pharmacity_product(pharmacity_product_html(price=None), DAYGRA50_URL, "2026-12-31T10:00:00+09:00")

        self.assertIsNone(row["price"])


class PharmacityCollectTest(unittest.TestCase):
    def test_fetches_each_url_once_and_reports_missing_price(self):
        stella = "https://www.pharmacity.vn/thuoc-dieu-tri-roi-loan-cuong-duong-tadalafil-10mg.html"
        pages = {
            DAYGRA50_URL: pharmacity_product_html(),
            stella: pharmacity_product_html(title="Thuốc Tadalafil 10mg điều trị rối loạn cương dương (1 vỉ x 2 viên)", price=None, url=stella),
        }
        fetcher = ScriptedFetcher(pages)
        pauses, notes = [], []

        rows = scrape.collect_pharmacity(fetcher, [DAYGRA50_URL, stella, DAYGRA50_URL], "2026-12-31T10:00:00+09:00", pause=pauses.append, report=notes.append)

        self.assertEqual([row["external_id"] for row in rows], ["daygra-50mg-1-vi-x-4-vienhop.html", "thuoc-dieu-tri-roi-loan-cuong-duong-tadalafil-10mg.html"])
        self.assertEqual((rows[1]["price"], rows[1]["unit"]), (None, "2정"))
        self.assertEqual((len(fetcher.requests), len(pauses)), (2, 2))
        self.assertTrue(any("가격 없음" in note and "tadalafil-10mg" in note for note in notes), notes)

    def test_stops_when_nothing_fetched(self):
        with self.assertRaisesRegex(RuntimeError, "팜시티"):
            scrape.collect_pharmacity(ScriptedFetcher({DAYGRA50_URL: "<html></html>"}), [DAYGRA50_URL], "2026-12-31T10:00:00+09:00", pause=lambda s: None)

    def test_stops_on_empty_discovery(self):
        pages = {"https://barkiri.com/search?term=%ED%83%80%EC%9D%B4%EA%B1%B0%EB%B0%A4": barkiri_search_html([])}
        fetcher = ScriptedFetcher(pages)

        with self.assertRaisesRegex(RuntimeError, "발키리 상품 목록"):
            scrape.collect_barkiri(fetcher, ["타이거밤"], "2026-12-31T10:00:00+09:00", pause=lambda seconds: None)


MEDIC10_URL = "https://medic10.com/products/%eb%b9%84%ed%8c%90%ed%85%90-200ml-1"


def medic10_product_html(*, price="35900"):
    # 한국 온라인 몰(Shopify)은 Product 블록을 두 개 싣는다. 가격은 첫 블록의 Offer에만 있다.
    offer = "" if price is None else f'"offers":{{"@type":"Offer","price":"{price}","priceCurrency":"KRW"}},'
    product = (
        '{"@context":"http://schema.org","@type":"Product","name":"비판텐 센시데일리 모이스처라이저 Bepanthen SensiDaily 200ml","category":"로션/보습제",'
        '"brand":{"@type":"Brand","name":"Medic10"},"image":"https://medic10.com/cdn/shop/files/8093.webp",'
    )
    return (
        f'<html><head><script type="application/ld+json">{product}{offer}"sku":"8093"}}</script>'
        f'<script type="application/ld+json">{product}"offers":null}}</script></head><body></body></html>'
    )


class Medic10ParseTest(unittest.TestCase):
    def test_parses_offer_price_from_the_first_product_block(self):
        row = scrape.parse_medic10_product(medic10_product_html(), MEDIC10_URL, "2027-01-01T10:00:00+09:00")

        self.assertEqual((row["source"], row["external_id"]), ("medic10", "%eb%b9%84%ed%8c%90%ed%85%90-200ml-1"))
        self.assertEqual((row["name"], row["brand"], row["category"]), ("비판텐 센시데일리 모이스처라이저 Bepanthen SensiDaily 200ml", "Medic10", "로션/보습제"))
        self.assertEqual((row["price"], row["price_high"]), (35900.0, None))
        self.assertEqual((row["unit"], row["amount"], row["amount_unit"]), ("200ml", 200.0, "ml"))
        self.assertEqual((row["url"], row["image_url"], row["scraped_at"]), (MEDIC10_URL, "https://medic10.com/cdn/shop/files/8093.webp", "2027-01-01T10:00:00+09:00"))

    def test_raises_when_no_block_has_an_offer(self):
        with self.assertRaisesRegex(RuntimeError, "가격"):
            scrape.parse_medic10_product(medic10_product_html(price=None), MEDIC10_URL, "2027-01-01T10:00:00+09:00")


class Medic10CollectTest(unittest.TestCase):
    def test_fetches_each_url_once(self):
        fetcher = ScriptedFetcher({MEDIC10_URL: medic10_product_html()})
        pauses = []

        rows = scrape.collect_medic10(fetcher, [MEDIC10_URL, MEDIC10_URL], "2027-01-01T10:00:00+09:00", pause=pauses.append, report=lambda note: None)

        self.assertEqual([row["price"] for row in rows], [35900.0])
        self.assertEqual((len(fetcher.requests), len(pauses)), (1, 1))

    def test_stops_when_nothing_fetched(self):
        with self.assertRaisesRegex(RuntimeError, "메딕10"):
            scrape.collect_medic10(ScriptedFetcher({}), [], "2027-01-01T10:00:00+09:00", pause=lambda seconds: None)
