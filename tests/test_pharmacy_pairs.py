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

    def test_refuses_when_no_candidate_has_the_query_size(self):
        # 검색 순위가 바뀌어 원하는 용량이 빠지면 다른 용량을 묶지 말고 실패로 남긴다.
        notes = []
        products = [
            product("longchau", "a", "Gel Dermatix Ultra cải thiện hiệu quả sẹo lồi (7g)", amount=7.0, amount_unit="g"),
            product("longchau", "b", "Gel bôi sẹo Dermatix Ultra Kids Menarini (Hộp 5g)", amount=5.0, amount_unit="g"),
        ]

        matched = pairs.match_product("Dermatix Ultra 15g", products, report=notes.append)

        self.assertIsNone(matched)
        self.assertTrue(any("15g" in note for note in notes), notes)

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
        self.assertEqual(len(pairs.PAIRS), 17)
        ids = [pair.pair_id for pair in pairs.PAIRS]
        self.assertEqual(len(set(ids)), 17)
        self.assertTrue({pair.category for pair in pairs.PAIRS} <= {"ed", "skin"})
        for pair in pairs.PAIRS:
            for side in (pair.kr, pair.vn):
                self.assertTrue(side.query or side.url, pair.pair_id)
        # 팜시티 상품은 검색이 클라이언트라 URL로 직접 가리킨다.
        # 검색 순위에 따라 용량이 다른 상품이 first로 나오는 ED·보습제 페어는 가격을 공개하는 팜시티 상품을 URL로 고정한다.
        self.assertEqual(sorted(pair.pair_id for pair in pairs.PAIRS if pair.vn.url), ["bepanthen-sensidaily", "cialis", "cialis-5", "viagra", "viagra-100"])
        self.assertTrue(all("pharmacity.vn/" in pair.vn.url for pair in pairs.PAIRS if pair.vn.url))
        self.assertIn("pharmacity", pairs.VN_SOURCES)
        # 발키리에 없는 병행수입품(비판텐 센시데일리)은 한국 온라인 몰 상품을 URL로 가리킨다.
        self.assertEqual([pair.pair_id for pair in pairs.PAIRS if pair.kr.url], ["bepanthen-sensidaily"])
        self.assertTrue(all("medic10.com/" in pair.kr.url for pair in pairs.PAIRS if pair.kr.url))
        self.assertIn("medic10", pairs.KR_SOURCES)
