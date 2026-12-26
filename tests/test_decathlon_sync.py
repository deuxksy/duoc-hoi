"""sync.py의 테이블 단위 동기화 SQL 생성·병합 로직 테스트 (네트워크·wrangler 없음)."""

import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

from duoc_hoi.decathlon import scrape, sync


def product(country, model_id, price, name=None):
    return {
        "captured_at": "2026-12-20T04:00:00+09:00",
        "country": country,
        "model_id": model_id,
        "super_model_id": None,
        "brand": "KIPRUN",
        "name": name or f"{model_id}'s item",
        "url": f"https://example.com/{model_id}",
        "currency": "KRW" if country == "KR" else "VND",
        "price": price,
        "price_before_discount": price,
        "discount_amount": 0.0,
        "discount_pct": 0.0,
        "availability": "Available",
    }


def make_fx(rate_date, captured_at, krw=1350.0, vnd=26000.0):
    rates = {"USD": 1.0, "KRW": krw, "VND": vnd, "JPY": 161.71, "EUR": 0.936}
    return {
        "rate_date": rate_date,
        "captured_at": captured_at,
        "rates_json": json.dumps(rates, separators=(",", ":"), sort_keys=True),
    }


class SqlLiteralTest(unittest.TestCase):
    def test_formats_sql_values_safely(self):
        self.assertEqual(sync.sql_literal(None), "NULL")
        self.assertEqual(sync.sql_literal(True), "1")
        self.assertEqual(sync.sql_literal(False), "0")
        self.assertEqual(sync.sql_literal(42), "42")
        self.assertEqual(sync.sql_literal(1.5), "1.5")
        self.assertEqual(sync.sql_literal("Men's 'Pro'"), "'Men''s ''Pro'''")


class BuildPushSqlTest(unittest.TestCase):
    def test_sync_keeps_ratings_by_country_and_removes_old_ratings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.sqlite"
            rates = {"captured_at": "2026-12-20T04:00:00+09:00", "rates": {"USD": 1, "KRW": 1000, "VND": 10000}}
            rows = [
                scrape.to_product(
                    {"modelId": "m1", "price": 1000, "currency": currency, "rating": rating, "count": count},
                    scrape.SiteConfig(country, lang, "https://example.test", "", "", ""),
                    rates["captured_at"],
                )
                for country, lang, currency, rating, count in [("KR", "ko", "KRW", 4.81, 1908), ("VN", "en", "VND", 4.78, 13248)]
            ]
            with sqlite3.connect(path) as source, sqlite3.connect(":memory:") as remote:
                remote.executescript(scrape.PRODUCT_DDL)
                self.assertEqual([(row["rating"], row["review_count"]) for row in rows], [(4.81, 1908), (4.78, 13248)])
                scrape.store(path, rows, rates)
                remote.executescript(sync.build_push_sql(source, fx_state="missing"))
                self.assertEqual(remote.execute("SELECT country, rating, review_count FROM product_review ORDER BY country").fetchall(),
                                 [("KR", 4.81, 1908), ("VN", 4.78, 13248)])
                scrape.store(path, [product("VN", "m1", 1000)], rates)
                remote.executescript(sync.build_push_sql(source))
                self.assertEqual(remote.execute("SELECT COUNT(*) FROM product_review").fetchone()[0], 0)

    def test_sync_keeps_one_image_per_country_for_the_same_model(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.sqlite"
            kr = "https://contents.mediadecathlon.com/kr.jpg"
            vn = "https://contents.mediadecathlon.com/vn.jpg"
            rates = {"captured_at": "2026-12-20T04:00:00+09:00", "rates": {"USD": 1, "KRW": 1000, "VND": 10000}}
            with sqlite3.connect(path) as source, sqlite3.connect(":memory:") as remote:
                source.executescript(scrape.SCHEMA.replace(scrape.PRODUCT_IMAGE_DDL, ""))
                remote.executescript(scrape.SCHEMA.replace(scrape.PRODUCT_IMAGE_DDL, ""))
                remote.executescript(sync.build_push_sql(source))
                self.assertEqual(remote.execute("SELECT COUNT(*) FROM product_image").fetchone()[0], 0)
                rows = [{**product("KR", "m1", 1000), "image_url": kr}, {**product("VN", "m1", 1000), "image_url": vn}]
                scrape.store(path, rows, rates)
                remote.executescript(sync.build_push_sql(source))
                self.assertEqual(remote.execute("SELECT country, image_url FROM product_image ORDER BY country").fetchall(),
                                 [("KR", kr), ("VN", vn)])
                scrape.store(path, [product("VN", "m1", 1000)], rates)
                remote.executescript(sync.build_push_sql(source))
                self.assertEqual(remote.execute("SELECT COUNT(*) FROM product_image").fetchone()[0], 0)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src_path = Path(self.tmp.name) / "src.sqlite"
        self.dst_path = Path(self.tmp.name) / "dst.sqlite"
        scrape.store(
            self.src_path,
            [product("KR", "m1", 10000.0, "Men's shoe"), product("VN", "m1", 100000.0), product("VN", "m2", 50000.0)],
            make_fx("2026-12-20", "2026-12-20T04:00:00+09:00", 1000.0, 10000.0),
        )

    def test_current_fx_state_preserves_multi_day_fx_rate_and_has_no_tx(self):
        with sqlite3.connect(self.dst_path) as dst:
            dst.executescript(scrape.SCHEMA)
            for row in (
                make_fx("2026-12-20", "2026-12-20T04:00:00+09:00", 1340.0, 26000.0),
                make_fx("2026-12-21", "2026-12-20T21:00:00Z", 1345.0, 26050.0),
                make_fx("2026-12-22", "2026-12-21T21:00:00Z", 1350.0, 26100.0),
            ):
                dst.execute(
                    "INSERT INTO fx_rate (rate_date, captured_at, rates_json) VALUES (?, ?, ?)",
                    (row["rate_date"], row["captured_at"], row["rates_json"]),
                )
            dst.execute(
                f"INSERT INTO product ({', '.join(scrape.COLUMNS)}) VALUES ({', '.join('?' * len(scrape.COLUMNS))})",
                [product("KR", "stale", 1.0)[c] for c in scrape.COLUMNS],
            )

        with sqlite3.connect(self.src_path) as src:
            sql = sync.build_push_sql(src, fx_state="current", batch_size=2)

        self.assertNotIn("BEGIN", sql)
        self.assertNotIn("COMMIT", sql)
        self.assertNotIn("fx_rate", sql.split("CREATE VIEW")[0])

        with sqlite3.connect(self.dst_path) as dst:
            dst.executescript(sql)
            dates = [r[0] for r in dst.execute("SELECT rate_date FROM fx_rate ORDER BY rate_date")]
            products = sorted(r[:2] for r in dst.execute("SELECT country, model_id FROM product"))
            catalog = sorted(r[0] for r in dst.execute("SELECT model_id FROM catalog"))
            indexes = {r[0] for r in dst.execute("SELECT name FROM sqlite_schema WHERE type = 'index' AND tbl_name = 'catalog'")}
            views = {r[0] for r in dst.execute("SELECT name FROM sqlite_schema WHERE type = 'view'")}

        self.assertEqual(dates, ["2026-12-20", "2026-12-21", "2026-12-22"])
        self.assertEqual(products, [("KR", "m1"), ("VN", "m1"), ("VN", "m2")])
        self.assertEqual(catalog, ["m1", "m2"])
        self.assertTrue({"idx_catalog_all", "idx_catalog_deals", "idx_catalog_vietnam"}.issubset(indexes))
        self.assertEqual(views, {"price_comparison", "worth_buying", "korea_absent"})

    def test_legacy_fx_state_migrates_old_table_and_preserves_row(self):
        with sqlite3.connect(self.dst_path) as dst:
            dst.execute("CREATE TABLE fx_rate (captured_at TEXT NOT NULL, usd_krw REAL NOT NULL, usd_vnd REAL NOT NULL)")
            dst.execute("INSERT INTO fx_rate VALUES ('2026-12-19T19:00:00Z', 1343.96, 26026.4)")

        with sqlite3.connect(self.src_path) as src:
            sql = sync.build_push_sql(src, fx_state="legacy")

        with sqlite3.connect(self.dst_path) as dst:
            dst.executescript(sql)
            cols = [r[1] for r in dst.execute("PRAGMA table_info(fx_rate)")]
            rows = dst.execute("SELECT rate_date, captured_at, rates_json FROM fx_rate").fetchall()

        self.assertEqual(cols, sync.FX_COLUMNS)
        self.assertEqual(rows[0][:2], ("2026-12-19", "2026-12-19T19:00:00Z"))
        self.assertEqual(json.loads(rows[0][2]), {"USD": 1.0, "KRW": 1343.96, "VND": 26026.4})

    def test_missing_fx_state_creates_and_seeds_fx_rate(self):
        with sqlite3.connect(self.src_path) as src:
            sql = sync.build_push_sql(src, fx_state="missing")

        with sqlite3.connect(self.dst_path) as dst:
            dst.executescript(sql)
            row = dst.execute("SELECT rate_date, rates_json FROM fx_rate").fetchone()

        self.assertEqual(row[0], "2026-12-20")
        self.assertEqual(json.loads(row[1])["KRW"], 1000.0)


class SyncCommandsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "local.sqlite"
        scrape.store(
            self.db_path,
            [product("KR", "m1", 10000.0), product("VN", "m1", 100000.0)],
            make_fx("2026-12-20", "2026-12-20T04:00:00+09:00", 1340.0, 26000.0),
        )

    def test_pull_fx_merges_rows_without_touching_product_or_catalog(self):
        remote_rows = [
            make_fx("2026-12-20", "2026-12-20T21:00:00Z", 1342.0, 26010.0),
            make_fx("2026-12-21", "2026-12-21T21:00:00Z", 1348.0, 26050.0),
        ]
        commands = []

        def fake_run(cmd, **_kwargs):
            commands.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps([{"results": remote_rows}]), stderr="")

        count = sync.pull_fx(self.db_path, run_cmd=fake_run)

        self.assertEqual(count, 2)
        self.assertIn("--json", commands[0])
        self.assertIn("--remote", commands[0])
        with sqlite3.connect(self.db_path) as conn:
            fx = [(r[0], json.loads(r[1])["KRW"]) for r in conn.execute("SELECT rate_date, rates_json FROM fx_rate ORDER BY rate_date")]
            products = conn.execute("SELECT COUNT(*) FROM product").fetchone()[0]
            catalog = conn.execute("SELECT COUNT(*) FROM catalog").fetchone()[0]
        self.assertEqual(fx, [("2026-12-20", 1342.0), ("2026-12-21", 1348.0)])
        self.assertEqual((products, catalog), (2, 1))

    def test_push_catalog_inspects_fx_schema_and_uploads_sql_file(self):
        seen = []

        def fake_run(cmd, **_kwargs):
            if "--command" in cmd:
                seen.append(("command", cmd[cmd.index("--command") + 1]))
                return subprocess.CompletedProcess(
                    cmd,
                    0,
                    stdout=json.dumps([{"results": [{"name": "rate_date"}, {"name": "captured_at"}, {"name": "rates_json"}]}]),
                    stderr="",
                )
            file_arg = Path(cmd[cmd.index("--file") + 1])
            seen.append(("file", file_arg.read_text(encoding="utf-8")))
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        info = sync.push_catalog(self.db_path, run_cmd=fake_run)

        self.assertEqual((info["product"], info["catalog"], info["fx_state"]), (2, 1, "current"))
        self.assertEqual(seen[0], ("command", "PRAGMA table_info(fx_rate)"))
        self.assertEqual(seen[1][0], "file")
        self.assertIn("DELETE FROM product;", seen[1][1])
        self.assertIn("INSERT INTO catalog", seen[1][1])
        self.assertNotIn("DELETE FROM fx_rate", seen[1][1])


if __name__ == "__main__":
    unittest.main()
