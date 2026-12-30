"""pharmacy sync.py의 push SQL 생성·push-pharmacy 테스트 (네트워크·wrangler 없음)."""

import subprocess
import sqlite3
import tempfile
import unittest
from pathlib import Path

from duoc_hoi.decathlon import scrape as decathlon_scrape
from duoc_hoi.pharmacy import pairs, scrape, sync

RATES = {"captured_at": "2026-12-31T10:00:00+09:00", "rates": {"USD": 1.0, "KRW": 1000.0, "VND": 10000.0}}
REMOTE_FX = ('{"USD": 1.0, "KRW": 1000.0, "VND": 10000.0}')
KR = ("barkiri", "p97", "비판텐 연고 30g", 9500.0, "30g")
VN = ("longchau", "thuoc/bepanthen-balm-30g.html", "Kem bôi Bepanthen Balm Bayer (30g)", 67450.0, "Tuýp x 30g")
SEED = pairs.Pair("bepanthen-cream", "skin", None, pairs.PairSide(query="비판텐 연고 30g"), pairs.PairSide(query="Bepanthen Balm"))


def product(source, external_id, name, price, unit):
    amount, amount_unit = scrape.parse_amount(unit)
    return {
        "source": source, "external_id": external_id, "name": name, "brand": "브랜드", "price": price, "price_high": None,
        "unit": unit, "amount": amount, "amount_unit": amount_unit, "category": "skin", "url": f"https://example.test/{external_id}",
        "image_url": None, "scraped_at": RATES["captured_at"],
    }


def fill(db_path: Path, products=None) -> None:
    products = products if products is not None else [product(*VN), product(*KR)]  # 의도적으로 정렬 아닌 순서
    pair_rows = scrape.build_pairs(products, pairs=[SEED], report=lambda note: None)
    scrape.store(db_path, products, pair_rows, RATES)


def remote_with_fx_history():
    remote = sqlite3.connect(":memory:")
    remote.executescript(decathlon_scrape.FX_RATE_DDL)
    remote.execute("INSERT INTO fx_rate (rate_date, captured_at, rates_json) VALUES ('2026-12-01', '2026-12-01T10:00:00+09:00', ?)", (REMOTE_FX,))
    return remote


class BuildPushPharmacySqlTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "src.sqlite"
        fill(self.src)

    def test_pushes_tables_view_and_rows_without_touching_fx_rate(self):
        remote = remote_with_fx_history()
        self.addCleanup(remote.close)
        with sqlite3.connect(self.src) as source:
            remote.executescript(sync.build_push_pharmacy_sql(source))

        self.assertEqual(remote.execute("SELECT COUNT(*) FROM pharmacy_product").fetchone()[0], 2)
        self.assertEqual(remote.execute("SELECT COUNT(*) FROM pharmacy_pair").fetchone()[0], 1)
        self.assertEqual(remote.execute("SELECT pair_id FROM pharmacy_compare").fetchall(), [("bepanthen-cream",)])
        self.assertEqual(remote.execute("SELECT rate_date FROM fx_rate").fetchall(), [("2026-12-01",)])

    def test_keeps_ids_so_pairs_still_point_at_products(self):
        remote = remote_with_fx_history()
        self.addCleanup(remote.close)
        with sqlite3.connect(self.src) as source:
            remote.executescript(sync.build_push_pharmacy_sql(source))

        self.assertEqual(
            remote.execute("SELECT id, source, external_id FROM pharmacy_product ORDER BY id").fetchall(),
            [(1, "barkiri", "p97"), (2, "longchau", "thuoc/bepanthen-balm-30g.html")],
        )
        self.assertEqual(remote.execute("SELECT kr_product_id, vn_product_id, matched FROM pharmacy_pair").fetchall(), [(1, 2, 1)])
        row = remote.execute("SELECT kr_name, kr_price, vn_price_krw, grade FROM pharmacy_compare").fetchone()
        self.assertEqual(row, ("비판텐 연고 30g", 9500.0, 6745.0, 2))  # 6,745원은 9,500원보다 29% 싸서 등급 2


class SyncCommandsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "src.sqlite"
        fill(self.src)
        self.calls = []

    def run_cmd(self, cmd, **kwargs):
        self.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="[]", stderr="")

    def test_push_pharmacy_uploads_sql_file(self):
        result = sync.push_pharmacy(self.src, run_cmd=self.run_cmd)

        self.assertEqual((result["product"], result["pair"]), (2, 1))
        self.assertEqual(len(self.calls), 1)
        self.assertIn("--file", self.calls[0])
        self.assertIn("shopping-db", self.calls[0])

    def test_push_pharmacy_dry_run_skips_upload(self):
        result = sync.push_pharmacy(self.src, dry_run=True, run_cmd=self.run_cmd)

        self.assertEqual((result["product"], result["pair"]), (2, 1))
        self.assertEqual(self.calls, [])

    def test_push_pharmacy_refuses_empty_db(self):
        with tempfile.TemporaryDirectory() as directory:
            empty = Path(directory) / "empty.sqlite"
            scrape.store(empty, [], [], RATES)

            with self.assertRaisesRegex(RuntimeError, "비어 있음"):
                sync.push_pharmacy(empty, dry_run=True, run_cmd=self.run_cmd)
