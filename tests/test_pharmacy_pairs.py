"""pairs.py의 페어 시드와 이름 매칭 테스트 (네트워크·브라우저 없음)."""

import unittest

from duoc_hoi.pharmacy import pairs


def product(source, external_id, name, url=None, amount=None, amount_unit=None):
    return {
        "source": source,
        "external_id": external_id,
        "name": name,
        "brand": None,
        "price": 1000.0,
        "price_high": None,
        "unit": None,
        "amount": amount,
        "amount_unit": amount_unit,
        "category": None,
        "url": url or f"https://example.test/{source}/{external_id}",
        "image_url": None,
        "scraped_at": "2026-12-31T00:00:00+09:00",
    }


class NormalizeNameTest(unittest.TestCase):
    def test_lowercases_and_strips_separators(self):
        self.assertEqual(pairs.normalize_name("Bepanthen 연고 30g"), "bepanthen연고30g")
        self.assertEqual(pairs.normalize_name(" Voltaren-Emulgel "), "voltarenemulgel")


class MatchProductTest(unittest.TestCase):
    def test_prefers_exact_match(self):
        # 부분일치 후보를 앞에 두어 "첫 건"이 아니라 완전일치가 이기는지 확인한다.
        products = [product("barkiri", "p1", "비판텐 연고 30g 세트"), product("barkiri", "p98", "비판텐 연고 30g")]

        matched = pairs.match_product("비판텐 연고 30g", products)

        self.assertEqual(matched["external_id"], "p98")

    def test_falls_back_to_substring(self):
        products = [product("barkiri", "p97", "비판텐 연고 100g"), product("longchau", "canesten", "카네스텐크림 20g")]

        matched = pairs.match_product("카네스텐", products)

        self.assertEqual(matched["name"], "카네스텐크림 20g")

    def test_reports_and_takes_first_when_ambiguous(self):
        notes = []
        products = [product("barkiri", "p1", "볼타렌 에멀겔 50g"), product("barkiri", "p2", "볼타렌 젤 100g")]

        matched = pairs.match_product("볼타렌", products, report=notes.append)

        self.assertEqual(matched["external_id"], "p1")
        self.assertEqual(len(notes), 1)
        self.assertIn("볼타렌", notes[0])

    def test_returns_none_when_no_match(self):
        products = [product("barkiri", "p97", "비판텐 연고 100g")]

        self.assertIsNone(pairs.match_product("없는약", products))

    def test_matches_every_query_word_even_with_words_in_between(self):
        notes = []
        products = [
            product("longchau", "a", "Cao xoa Tiger Balm White Ointment Haw Par giảm đau đầu (19.4g)", amount=19.4, amount_unit="g"),
            product("longchau", "b", "Cao xoa Tiger Balm White Ointment Haw Par giảm đau đầu (30g)", amount=30.0, amount_unit="g"),
        ]

        matched = pairs.match_product("Tiger Balm White 30g", products, report=notes.append)

        self.assertEqual(matched["external_id"], "b")
        self.assertEqual(notes, [])

    def test_prefers_candidate_with_the_query_size(self):
        notes = []
        products = [
            product("hanamedi", "p3", "비아그라 60정+비아그라 60정", amount=120.0, amount_unit="정"),
            product("hanamedi", "p2", "비아그라 30정+비아그라 30정", amount=60.0, amount_unit="정"),
        ]

        matched = pairs.match_product("비아그라 60정", products, report=notes.append)

        self.assertEqual(matched["external_id"], "p2")
        self.assertEqual(notes, [])

    def test_returns_none_for_symbol_only_query(self):
        # 기호만 있는 query는 정규화하면 비어서 모든 상품과 맞게 된다.
        self.assertIsNone(pairs.match_product("***", [product("barkiri", "p97", "비판텐 연고 100g")]))


class ResolveSideTest(unittest.TestCase):
    def test_url_override_wins(self):
        target = product("barkiri", "p97", "비판텐 연고 30g", url="https://example.test/p97")
        decoy = product("barkiri", "p1", "가", url="https://example.test/p1")

        matched = pairs.resolve_side(pairs.PairSide(query="가", url="https://example.test/p97"), [decoy, target])

        self.assertIs(matched, target)

    def test_query_matches_product(self):
        target = product("longchau", "bepanthen", "Bepanthen Derm 30g")

        matched = pairs.resolve_side(pairs.PairSide(query="bepanthen"), [target])

        self.assertIs(matched, target)


class PairsSeedTest(unittest.TestCase):
    def test_seed_shape(self):
        self.assertEqual(len(pairs.PAIRS), 15)
        ids = [pair.pair_id for pair in pairs.PAIRS]
        self.assertEqual(len(set(ids)), 15)
        self.assertTrue({pair.category for pair in pairs.PAIRS} <= {"ed", "skin"})
        for pair in pairs.PAIRS:
            for side in (pair.kr, pair.vn):
                self.assertTrue(side.query or side.url, pair.pair_id)
