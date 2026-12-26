"""scrape.py의 순수 로직 테스트 (네트워크·브라우저 없음)."""

import json
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from duoc_hoi.decathlon import scrape

URL = "https://www.decathlon.co.kr/"


def home_html(locale="ko-KR"):
    data = {
        "runtimeConfig": {
            "NEXT_PUBLIC_ALGOLIA_APP_ID": "APP",
            "NEXT_PUBLIC_ALGOLIA_APP_KEY": "KEY",
            "NEXT_PUBLIC_ALGOLIA_DEFAULT_INDEX": "IDX",
        },
        "locale": locale,
    }
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></html>'


def site_config(**overrides):
    fields = {
        "country": "KR",
        "lang": "ko",
        "origin": "https://www.decathlon.co.kr",
        "app_id": "APP",
        "api_key": "KEY",
        "index": "IDX",
    }
    return scrape.SiteConfig(**{**fields, **overrides})


def hit(model_id, brand, price):
    return {
        "modelId": model_id,
        "brand": brand,
        "price": float(price),
        "priceBeforeDiscount": float(price) * 2,
        "percentage": 50.0,
        "currency": "KRW",
        "name_ko": model_id,
        "url_ko": f"/p/{model_id}.html",
        "availability": "Available",
    }


HIT = {
    "modelId": "8759614",
    "superModelId": "340804",
    "brand": "KIPRUN",
    "name_ko": "러닝 장갑",
    "url_ko": "/p/러닝-장갑-kiprun-8759614.html",
    "price": 15900.0,
    "priceBeforeDiscount": 17900.0,
    "percentage": 11.2,
    "currency": "KRW",
    "availability": "Available",
}


def product(country, model_id, price):
    return {
        "captured_at": "2026-12-20T01:30:00+09:00",
        "country": country,
        "model_id": model_id,
        "super_model_id": None,
        "brand": None,
        "name": model_id,
        "url": "",
        "currency": "KRW",
        "price": price,
        "price_before_discount": price * 2,
        "discount_amount": price,
        "discount_pct": 50.0,
        "availability": "Available",
    }


class FakeAlgolia:
    """fetcher.post_json 의 대역: 검색 조건을 메모리 상품 목록에 적용한다 (그룹 간 AND, 그룹 안 OR)."""

    def __init__(self, hits, inflate=0):
        self.hits = hits
        self.inflate = inflate
        self.bodies = []

    def post_json(self, url, headers, body):
        self.bodies.append(body)
        matched = self.hits
        for group in body.get("facetFilters", []):
            # Algolia 는 값이 - 로 시작하면 \- 로 이스케이프한다.
            allowed = {tuple(facet.replace("\\-", "-").split(":", 1)) for facet in group}
            matched = [h for h in matched if any(value in self.values_of(h, attribute) for attribute, value in allowed)]
        for expression in body.get("numericFilters", []):
            attribute, operator, bound = re.fullmatch(r"(\w+) (>=|<=) (\d+)", expression).groups()
            matched = [h for h in matched if (h[attribute] >= int(bound) if operator == ">=" else h[attribute] <= int(bound))]
        facets = {}
        for attribute in body.get("facets", []):
            facets[attribute] = {}
            for h in matched:
                for value in self.values_of(h, attribute):
                    facets[attribute][str(value)] = facets[attribute].get(str(value), 0) + 1 + self.inflate
        size = body.get("hitsPerPage", 0)
        # inflate 는 집계만 부풀리므로 전체 건수는 집계가 요청된 응답에서만 같은 비율로 부풀린다.
        total = len(matched) * (1 + self.inflate) if body.get("facets") else len(matched)
        return 200, {"hits": matched[:size] if size else [], "nbHits": total, "facets": facets}

    @staticmethod
    def values_of(item, attribute):
        """Algolia 처럼 없는 속성은 값이 없고, 리스트 속성은 값이 여러 개다."""
        value = item.get(attribute)
        return [] if value is None else value if isinstance(value, list) else [value]


class ScriptedFetcher:
    """미리 정한 응답 (status 또는 (status, data)) 순서를 돌려주는 fetcher 대역."""

    def __init__(self, *replies):
        self.replies = [reply if isinstance(reply, tuple) else (reply, {"nbHits": 1}) for reply in replies]
        self.paused = []

    def post_json(self, url, headers, body):
        return self.replies.pop(0)


class ParseSiteTest(unittest.TestCase):
    def test_home_page_yields_search_config(self):
        self.assertEqual(scrape.parse_site("KR", home_html(), URL), site_config())

    def test_language_is_taken_from_page_locale(self):
        cfg = scrape.parse_site("VN", home_html("en-VN"), "https://www.decathlon.vn/en-VN")

        self.assertEqual((cfg.country, cfg.lang, cfg.origin), ("VN", "en", "https://www.decathlon.vn"))

    def test_raises_clear_error_when_page_has_no_embedded_config(self):
        with self.assertRaisesRegex(RuntimeError, "검색 설정"):
            scrape.parse_site("KR", "<html></html>", URL)


class PriceRangesTest(unittest.TestCase):
    def test_cuts_so_each_range_stays_within_limit(self):
        self.assertEqual(scrape.price_ranges({"1000": 600, "2000": 500, "3000": 400}, 1000), [(1000.0, 1000.0), (2000.0, 3000.0)])
        self.assertEqual(scrape.price_ranges({"1000": 400, "2000": 400, "3000": 400}, 1000), [(1000.0, 2000.0), (3000.0, 3000.0)])

    def test_empty_counts_yield_no_ranges(self):
        self.assertEqual(scrape.price_ranges({}, 1000), [])


class SearchTest(unittest.TestCase):
    def test_returns_data_on_200(self):
        fake = FakeAlgolia([hit("m1", "A", 100)])

        self.assertEqual(scrape.search(fake, site_config(), {"hitsPerPage": 1})["nbHits"], 1)

    def test_retries_rate_limit_after_backoff(self):
        fetcher = ScriptedFetcher(429, 200)

        data = scrape.search(fetcher, site_config(), {}, pause=fetcher.paused.append)

        self.assertEqual(data, {"nbHits": 1})
        self.assertEqual(fetcher.paused, [scrape.BACKOFF_SECONDS[0]])

    def test_gives_up_after_last_backoff(self):
        fetcher = ScriptedFetcher(503, 503, 503, 503)

        with self.assertRaises(RuntimeError):
            scrape.search(fetcher, site_config(), {}, pause=fetcher.paused.append)

        self.assertEqual(fetcher.paused, list(scrape.BACKOFF_SECONDS))

    def test_retries_when_the_fetch_itself_fails(self):
        fetcher = ScriptedFetcher((0, {"message": "TypeError: Failed to fetch"}), 200)

        data = scrape.search(fetcher, site_config(), {}, pause=fetcher.paused.append)

        self.assertEqual(data, {"nbHits": 1})
        self.assertEqual(fetcher.paused, [scrape.BACKOFF_SECONDS[0]])

    def test_retries_when_the_request_body_arrives_empty(self):
        fetcher = ScriptedFetcher((400, {"message": "No content in POST request"}), 200)

        data = scrape.search(fetcher, site_config(), {}, pause=fetcher.paused.append)

        self.assertEqual(data, {"nbHits": 1})
        self.assertEqual(fetcher.paused, [scrape.BACKOFF_SECONDS[0]])

    def test_does_not_retry_other_client_errors(self):
        for reply in (403, (400, {"message": "Invalid record"})):
            with self.subTest(reply=reply):
                fetcher = ScriptedFetcher(reply)

                with self.assertRaises(RuntimeError):
                    scrape.search(fetcher, site_config(), {}, pause=fetcher.paused.append)

                self.assertEqual(fetcher.paused, [])

    def test_reports_each_retried_failure(self):
        fetcher = ScriptedFetcher(429, (0, {"message": "TypeError: Failed to fetch"}), 200)
        notes = []

        scrape.search(fetcher, site_config(), {}, pause=fetcher.paused.append, report=notes.append)

        self.assertEqual(notes, ["검색 API 재시도: HTTP 429", "검색 API 재시도: fetch 실패 (TypeError: Failed to fetch)"])


class CollectTest(unittest.TestCase):
    HITS = [hit("m1", "A", 1000), hit("m2", "A", 2000), hit("m3", "B", 1000), hit("m4", "B", 3000), hit("m5", "B", 9000)]

    def collect(self, fake):
        return scrape.collect(site_config(), fake, "2026-12-20T02:30:00+09:00", limit=2, pause=lambda seconds: None)

    def test_small_brands_are_fetched_whole_and_oversized_ones_by_price_range(self):
        fake = FakeAlgolia(self.HITS)

        rows = self.collect(fake)

        self.assertEqual(sorted(row["model_id"] for row in rows), ["m1", "m2", "m3", "m4", "m5"])
        self.assertEqual(fake.bodies[0].get("facets"), ["brand"])
        self.assertEqual([body.get("facetFilters") for body in fake.bodies[1:]], [[["brand:A"]], [["brand:B"]], [["brand:B"]], [["brand:B"]]])
        self.assertEqual(fake.bodies[2].get("facets"), ["price"])
        self.assertEqual(
            [body.get("numericFilters") for body in fake.bodies[3:]],
            [["price >= 1000", "price <= 3000"], ["price >= 9000", "price <= 9000"]],
        )

    def test_raises_when_query_result_is_truncated(self):
        class Truncating(FakeAlgolia):
            def post_json(self, url, headers, body):
                status, response = super().post_json(url, headers, body)
                if body.get("hitsPerPage"):
                    response["nbHits"] += 1
                return status, response

        with self.assertRaises(RuntimeError):
            self.collect(Truncating(self.HITS))

    def test_raises_when_fetched_rows_do_not_cover_the_brand_counts(self):
        with self.assertRaises(RuntimeError):
            self.collect(FakeAlgolia(self.HITS, inflate=1))

    def test_raises_when_a_product_has_no_brand(self):
        no_brand = {key: value for key, value in hit("m0", "A", 1000).items() if key != "brand"}

        with self.assertRaisesRegex(RuntimeError, "전체 건수"):
            self.collect(FakeAlgolia([hit("m1", "A", 1000), no_brand]))

    def test_raises_when_a_product_has_two_brands(self):
        with self.assertRaisesRegex(RuntimeError, "전체 건수"):
            self.collect(FakeAlgolia([hit("m1", ["A", "B"], 1000)]))

    def test_raises_clear_error_when_brand_facet_is_missing(self):
        fetcher = ScriptedFetcher((200, {"hits": [], "nbHits": 0, "facets": {}}))

        with self.assertRaisesRegex(RuntimeError, "브랜드"):
            scrape.collect(site_config(), fetcher, "t", pause=lambda seconds: None)

    def test_brand_name_starting_with_dash_is_escaped(self):
        fake = FakeAlgolia([hit("m1", "-BRAND", 1000)])

        rows = scrape.collect(site_config(), fake, "2026-12-20T02:30:00+09:00", pause=lambda seconds: None)

        self.assertEqual([row["model_id"] for row in rows], ["m1"])
        self.assertEqual(fake.bodies[1]["facetFilters"], [["brand:\\-BRAND"]])

    def test_forwards_retries_to_the_report(self):
        class Flaky(FakeAlgolia):
            def __init__(self, hits):
                super().__init__(hits)
                self.flaked = False

            def post_json(self, url, headers, body):
                if not self.flaked:
                    self.flaked = True
                    return 0, {"message": "TypeError: Failed to fetch"}
                return super().post_json(url, headers, body)

        notes = []
        rows = scrape.collect(site_config(), Flaky(self.HITS), "2026-12-20T02:30:00+09:00", limit=2, pause=lambda seconds: None, report=notes.append)

        self.assertEqual(sorted(row["model_id"] for row in rows), ["m1", "m2", "m3", "m4", "m5"])
        self.assertEqual(notes, ["검색 API 재시도: fetch 실패 (TypeError: Failed to fetch)"])

    def test_default_unit_keeps_every_query_at_most_250_hits(self):
        hits = [hit(f"m{number}", "A", number) for number in range(1, 252)]
        fake = FakeAlgolia(hits)

        rows = scrape.collect(site_config(), fake, "2026-12-20T02:30:00+09:00", pause=lambda seconds: None)

        self.assertEqual(sorted(row["model_id"] for row in rows), sorted(f"m{number}" for number in range(1, 252)))
        queries = [body for body in fake.bodies if body.get("facetFilters") and not body.get("facets")]
        self.assertGreater(len(queries), 1)
        self.assertLessEqual(max(body["hitsPerPage"] for body in queries), 250)

    def test_raises_when_one_price_holds_more_than_the_query_unit(self):
        hits = [hit(f"m{number}", "A", 1000) for number in range(1, 252)]

        with self.assertRaisesRegex(RuntimeError, "잘림"):
            scrape.collect(site_config(), FakeAlgolia(hits), "2026-12-20T02:30:00+09:00", pause=lambda seconds: None)


class ToProductTest(unittest.TestCase):
    def test_uses_primary_thumbnail(self):
        primary = "https://contents.mediadecathlon.com/primary.jpg"
        item = {**HIT, "smallUrl": primary, "otherImages": ["https://contents.mediadecathlon.com/other.jpg"]}
        for value, expected in [(primary, primary), ("", None), (None, None)]:
            with self.subTest(value=value):
                row = scrape.to_product({**item, "smallUrl": value}, site_config(), "2026-12-20T01:30:00+09:00")
                self.assertEqual(row["image_url"], expected)

    def test_records_local_amounts_including_discount_amount(self):
        row = scrape.to_product(HIT, site_config(), "2026-12-20T01:30:00+09:00")

        self.assertEqual(
            (row["price"], row["price_before_discount"], row["discount_amount"], row["discount_pct"], row["currency"]),
            (15900.0, 17900.0, 2000.0, 11.2, "KRW"),
        )
        self.assertEqual((row["name"], row["url"]), ("러닝 장갑", "https://www.decathlon.co.kr/p/러닝-장갑-kiprun-8759614.html"))

    def test_item_without_discount_has_zero_discount_amount(self):
        # 실제 응답: 할인 없는 상품은 priceBeforeDiscount가 price와 같고 percentage는 0이다.
        no_discount = {**HIT, "percentage": 0}
        shapes = [
            {**no_discount, "priceBeforeDiscount": 15900.0},
            {key: value for key, value in no_discount.items() if key != "priceBeforeDiscount"},
        ]

        for item in shapes:
            with self.subTest(priceBeforeDiscount=item.get("priceBeforeDiscount")):
                row = scrape.to_product(item, site_config(), "2026-12-20T01:30:00+09:00")

                self.assertEqual((row["price_before_discount"], row["discount_amount"], row["discount_pct"]), (15900.0, 0.0, 0.0))


class ParseRatesTest(unittest.TestCase):
    def test_extracts_all_positive_numeric_currencies(self):
        payload = {
            "date": "2026-12-20",
            "rates": {
                "USD": 1,
                "KRW": 1342.84,
                "VND": 26020.27,
                "JPY": 161.71,
                "BAD": 0,
                "NEG": -1,
                "FLAG": True,
                "TEXT": "12",
            },
        }

        self.assertEqual(
            scrape.parse_rates(payload),
            {"USD": 1.0, "KRW": 1342.84, "VND": 26020.27, "JPY": 161.71},
        )

    def test_raises_when_a_rate_is_missing(self):
        with self.assertRaisesRegex(RuntimeError, "환율"):
            scrape.parse_rates({"rates": {"KRW": 1343.96}})

    def test_raises_when_v6_response_reports_error(self):
        with self.assertRaisesRegex(RuntimeError, "unsupported-code"):
            scrape.parse_rates({"result": "error", "error-type": "unsupported-code"})

    def test_extracts_v6_conversion_rates_and_builds_url(self):
        payload = {"result": "success", "conversion_rates": {"USD": 1, "KRW": 1343.25, "VND": 25928.52}}
        parsed = scrape.parse_rates(payload)
        self.assertEqual((parsed["KRW"], parsed["VND"]), (1343.25, 25928.52))
        self.assertEqual(scrape.fx_url(""), scrape.FX_URL)
        self.assertEqual(scrape.fx_url("my-key"), "https://v6.exchangerate-api.com/v6/my-key/latest/USD")


class StoreTest(unittest.TestCase):
    ROWS = [product("KR", "m1", 1000.0), product("KR", "m2", 500.0), product("VN", "m2", 900.0), product("VN", "m3", 700.0)]
    # 1 USD = 1,000 KRW = 10,000 VND, 즉 1 VND = 0.1 KRW
    RATES = {"captured_at": "2026-12-20T04:00:00+09:00", "rates": {"USD": 1.0, "KRW": 1000.0, "VND": 10000.0}}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "test.sqlite"

    def count(self):
        with sqlite3.connect(self.db_path) as conn:
            return conn.execute("SELECT COUNT(*) FROM product").fetchone()[0]

    def test_rerun_replaces_previous_rows(self):
        scrape.store(self.db_path, self.ROWS, self.RATES)
        scrape.store(self.db_path, self.ROWS, self.RATES)
        self.assertEqual(self.count(), 4)

        scrape.store(self.db_path, self.ROWS[:1], self.RATES)
        self.assertEqual(self.count(), 1)

    def test_store_keeps_previous_rows_when_model_id_is_duplicated(self):
        scrape.store(self.db_path, self.ROWS, self.RATES)

        with self.assertRaises(sqlite3.IntegrityError):
            scrape.store(self.db_path, [product("KR", "m9", 1.0), product("KR", "m9", 2.0)], self.RATES)

        self.assertEqual(self.count(), 4)

    def test_stores_the_exchange_rate_used_for_this_run(self):
        scrape.store(self.db_path, self.ROWS, self.RATES)

        with sqlite3.connect(self.db_path) as conn:
            self.assertEqual(
                conn.execute("SELECT rate_date, captured_at, rates_json FROM fx_rate").fetchall(),
                [("2026-12-20", "2026-12-20T04:00:00+09:00", '{"KRW":1000.0,"USD":1.0,"VND":10000.0}')],
            )

    def test_worth_buying_lists_items_at_least_10_percent_cheaper_in_won(self):
        rows = [
            product("KR", "cheap", 1000.0),
            product("VN", "cheap", 8000.0),
            product("KR", "close", 1000.0),
            product("VN", "close", 9600.0),
            product("VN", "vn_only", 1000.0),
        ]

        scrape.store(self.db_path, rows, self.RATES)

        with sqlite3.connect(self.db_path) as conn:
            worth = conn.execute("SELECT model_id, vn_price_krw, krw_saved, cheaper_pct FROM worth_buying").fetchall()
            close = conn.execute("SELECT vn_price_krw FROM price_comparison WHERE model_id = 'close'").fetchone()
        self.assertEqual(worth, [("cheap", 800.0, 200.0, 20.0)])
        self.assertEqual(close, (960.0,))

    def test_worth_buying_grade_steps_up_every_10_percent(self):
        # 한국 1,000원일 때 베트남 가격 8,500동은 15% 싸고, 8,000동은 정확히 20% 싸다.
        vn_prices = [("g1", 8500.0), ("g2", 8000.0), ("g3", 6500.0), ("g4", 5500.0), ("g5", 4500.0), ("g5_more", 4000.0)]
        rows = [product("KR", model_id, 1000.0) for model_id, _ in vn_prices]
        rows += [product("VN", model_id, vn_price) for model_id, vn_price in vn_prices]

        scrape.store(self.db_path, rows, self.RATES)

        with sqlite3.connect(self.db_path) as conn:
            grades = conn.execute("SELECT model_id, cheaper_pct, grade FROM worth_buying ORDER BY model_id").fetchall()
        self.assertEqual(grades, [("g1", 15.0, 1), ("g2", 20.0, 2), ("g3", 35.0, 3), ("g4", 45.0, 4), ("g5", 55.0, 5), ("g5_more", 60.0, 5)])

    def test_worth_buying_drops_items_whose_korean_price_is_over_ten_times_the_vietnamese_price(self):
        # 6,000동짜리는 정상(40% 싼)이고, 1,000동짜리는 정확히 10배(경계), 900동짜리는 11.1배라 데이터 오류로 본다.
        vn_prices = [("normal", 6000.0), ("boundary", 1000.0), ("too_good", 900.0)]
        rows = [product("KR", model_id, 1000.0) for model_id, _ in vn_prices]
        rows += [product("VN", model_id, vn_price) for model_id, vn_price in vn_prices]

        scrape.store(self.db_path, rows, self.RATES)

        with sqlite3.connect(self.db_path) as conn:
            listed = [row[0] for row in conn.execute("SELECT model_id FROM worth_buying ORDER BY model_id")]
        self.assertEqual(listed, ["boundary", "normal"])

    def test_korea_absent_lists_buyable_items_missing_in_korea(self):
        rows = [
            product("VN", "available", 5000.0),
            product("VN", "partial", 5000.0),
            product("VN", "unavailable", 5000.0),
            product("VN", "in_korea_too", 5000.0),
            product("KR", "in_korea_too", 900.0),
        ]
        rows[1]["availability"] = "Partially Available"
        rows[2]["availability"] = "Unavailable"

        scrape.store(self.db_path, rows, self.RATES)

        with sqlite3.connect(self.db_path) as conn:
            listed = conn.execute("SELECT model_id, vn_price, vn_price_krw, vn_availability FROM korea_absent ORDER BY model_id").fetchall()
        self.assertEqual(listed, [("available", 5000.0, 500.0, "Available"), ("partial", 5000.0, 500.0, "Partially Available")])

    def test_comparison_view_joins_countries_by_model_id(self):
        scrape.store(self.db_path, self.ROWS, self.RATES)

        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT model_id, kr_price, kr_discount_amount, vn_price, vn_discount_amount FROM price_comparison ORDER BY model_id"
            ).fetchall()

        self.assertEqual(
            rows,
            [("m1", 1000.0, 1000.0, None, None), ("m2", 500.0, 500.0, 900.0, 900.0), ("m3", None, None, 700.0, 700.0)],
        )

    def test_catalog_matches_views_and_flags(self):
        rows = [
            product("KR", "cheap", 1000.0),
            product("VN", "cheap", 8000.0),
            product("KR", "close", 1000.0),
            product("VN", "close", 9600.0),
            product("VN", "vn_only", 5000.0),
            product("VN", "vn_unavail", 5000.0),
        ]
        rows[-1]["availability"] = "Unavailable"
        rows[0]["name"] = "싼 상품"
        rows[4]["name"] = "베트남 전용"

        scrape.store(self.db_path, rows, self.RATES)
        rate = self.RATES["rates"]["KRW"] / self.RATES["rates"]["VND"]

        with sqlite3.connect(self.db_path) as conn:
            expected_all = conn.execute(
                """
                SELECT p.model_id, p.brand, p.kr_name, p.kr_price, p.kr_url,
                       p.vn_name, p.vn_price, p.vn_url,
                       COALESCE(p.kr_name, p.vn_name),
                       CASE WHEN p.in_kr AND p.in_vn AND p.kr_price > 0 THEN p.vn_price / p.kr_price END,
                       k.model_id IS NOT NULL
                FROM price_comparison p
                LEFT JOIN korea_absent k ON k.model_id = p.model_id
                ORDER BY p.model_id
                """
            ).fetchall()
            actual_all = conn.execute(
                """
                SELECT model_id, brand, kr_name, kr_price, kr_url,
                       vn_name, vn_price, vn_url,
                       display_name, vn_kr_ratio, is_korea_absent
                FROM catalog
                ORDER BY model_id
                """
            ).fetchall()
            deals = [
                r[0]
                for r in conn.execute(
                    "SELECT model_id FROM catalog WHERE vn_kr_ratio IS NOT NULL AND vn_kr_ratio >= ? AND vn_kr_ratio <= ? ORDER BY model_id",
                    (0.1 / rate, 0.9 / rate),
                )
            ]
            vietnam = [r[0] for r in conn.execute("SELECT model_id FROM catalog WHERE is_korea_absent = 1 ORDER BY model_id")]
            view_deals = [r[0] for r in conn.execute("SELECT model_id FROM worth_buying ORDER BY model_id")]
            view_vietnam = [r[0] for r in conn.execute("SELECT model_id FROM korea_absent ORDER BY model_id")]

        self.assertEqual(actual_all, expected_all)
        self.assertEqual(deals, view_deals)
        self.assertEqual(vietnam, view_vietnam)

    def test_catalog_browse_queries_use_sort_indexes_without_temp_btree(self):
        scrape.store(self.db_path, self.ROWS, self.RATES)
        cases = [
            (
                "idx_catalog_deals",
                "SELECT model_id FROM catalog WHERE vn_kr_ratio IS NOT NULL AND vn_kr_ratio >= ?1 AND vn_kr_ratio <= ?2 ORDER BY vn_kr_ratio ASC, model_id LIMIT 26 OFFSET 0",
                (1.0, 9.0),
            ),
            (
                "idx_catalog_all",
                "SELECT model_id FROM catalog ORDER BY brand, display_name, model_id LIMIT 26 OFFSET 0",
                (),
            ),
            (
                "idx_catalog_vietnam",
                "SELECT model_id FROM catalog WHERE is_korea_absent = 1 ORDER BY brand, vn_name, model_id LIMIT 26 OFFSET 0",
                (),
            ),
        ]

        with sqlite3.connect(self.db_path) as conn:
            for index_name, sql, params in cases:
                with self.subTest(index=index_name):
                    plan = "\n".join(row[3] for row in conn.execute(f"EXPLAIN QUERY PLAN {sql}", params))
                    self.assertIn(index_name, plan)
                    self.assertNotIn("TEMP B-TREE", plan)

    def test_store_keeps_previous_catalog_when_model_id_is_duplicated(self):
        scrape.store(self.db_path, self.ROWS, self.RATES)
        with sqlite3.connect(self.db_path) as conn:
            before = conn.execute("SELECT model_id FROM catalog ORDER BY model_id").fetchall()

        with self.assertRaises(sqlite3.IntegrityError):
            scrape.store(self.db_path, [product("KR", "m9", 1.0), product("KR", "m9", 2.0)], self.RATES)

        with sqlite3.connect(self.db_path) as conn:
            after = conn.execute("SELECT model_id FROM catalog ORDER BY model_id").fetchall()
        self.assertEqual(after, before)

    def test_fx_rate_keeps_daily_history_and_views_use_latest_date(self):
        rows = [product("KR", "item", 1000.0), product("VN", "item", 8000.0)]
        day1 = {"captured_at": "2026-12-20T04:00:00+09:00", "rates": {"USD": 1.0, "KRW": 1000.0, "VND": 10000.0}}
        day2 = {"captured_at": "2026-12-21T06:00:00+09:00", "rates": {"USD": 1.0, "KRW": 1000.0, "VND": 20000.0}}

        scrape.store(self.db_path, rows, day1)
        scrape.store(self.db_path, rows, day2)

        with sqlite3.connect(self.db_path) as conn:
            dates = [r[0] for r in conn.execute("SELECT rate_date FROM fx_rate ORDER BY rate_date")]
            vn_price_krw = conn.execute("SELECT vn_price_krw FROM price_comparison WHERE model_id = 'item'").fetchone()[0]
            worth = conn.execute("SELECT vn_price_krw, cheaper_pct FROM worth_buying WHERE model_id = 'item'").fetchone()
            plan = "\n".join(
                r[3] for r in conn.execute("EXPLAIN QUERY PLAN SELECT captured_at, rates_json FROM fx_rate ORDER BY rate_date DESC LIMIT 1")
            )

        self.assertEqual(dates, ["2026-12-20", "2026-12-21"])
        self.assertEqual(vn_price_krw, 400.0)
        self.assertEqual(worth, (400.0, 60.0))
        self.assertIn("sqlite_autoindex_fx_rate_1", plan)
        self.assertNotIn("TEMP B-TREE", plan)


if __name__ == "__main__":
    unittest.main()
