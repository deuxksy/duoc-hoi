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

    def test_unparsable(self):
        self.assertEqual(scrape.parse_amount("Tuýp"), (None, None))
        self.assertEqual(scrape.parse_amount(None), (None, None))
        self.assertEqual(scrape.parse_amount(""), (None, None))
        self.assertEqual(scrape.parse_amount("500mg"), (None, None))


class BuildPairsTest(unittest.TestCase):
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

        self.assertEqual((view["cheap"]["vn_price_krw"], view["cheap"]["cheaper_pct"], view["cheap"]["grade"]), (1200.0, 88.0, 5))
        self.assertEqual((view["marginal"]["vn_price_krw"], view["marginal"]["cheaper_pct"], view["marginal"]["grade"]), (9600.0, 4.0, None))
        self.assertEqual((view["outlier"]["vn_price_krw"], view["outlier"]["grade"]), (900.0, None))
        self.assertEqual((view["vn-only"]["in_kr"], view["vn-only"]["in_vn"], view["vn-only"]["grade"], view["vn-only"]["kr_name"]), (0, 1, None, None))

    def test_unit_price_requires_matching_units(self):
        kr_g = product("barkiri", "k1", "A연고 30g", 30000.0, unit="30g", amount=30.0, amount_unit="g")
        vn_g = product("longchau", "v1", "A 30g", 8000.0, unit="30g", amount=30.0, amount_unit="g")
        kr_mix = product("barkiri", "k2", "B연고 30g", 30000.0, unit="30g", amount=30.0, amount_unit="g")
        vn_mix = product("longchau", "v2", "B 30 viên", 8000.0, unit="30 viên", amount=30.0, amount_unit="정")
        pair_rows = [pair_row("gram", kr_g, vn_g), pair_row("mixed", kr_mix, vn_mix)]

        scrape.store(self.db_path, [kr_g, vn_g, kr_mix, vn_mix], pair_rows, RATES)
        view = {row["pair_id"]: row for row in self.query("SELECT * FROM pharmacy_compare")}

        self.assertEqual((view["gram"]["kr_unit_price"], view["gram"]["vn_unit_price_krw"]), (1000.0, 800.0 / 30))
        self.assertEqual((view["mixed"]["kr_unit_price"], view["mixed"]["vn_unit_price_krw"]), (None, None))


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
