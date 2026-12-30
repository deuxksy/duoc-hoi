"""pharmacy scrape.py의 스키마·저장·비교 view 테스트 (네트워크·브라우저 없음)."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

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
