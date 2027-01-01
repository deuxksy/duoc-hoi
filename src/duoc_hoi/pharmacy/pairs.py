"""큐레이션 페어 테이블과 이름 매칭.

데카트론과 달리 양쪽 사이트에 공유 키가 없어 "같은 제품" 판정은 사람이 내린다.
여기 있는 PAIRS가 그 판정 결과이고, match_product는 판정 뒤의 query 해석만 한다.
"""

import re
from dataclasses import dataclass

KR_SOURCES = ("barkiri", "hanamedi", "medic10")
VN_SOURCES = ("longchau", "pharmacity")


@dataclass(frozen=True)
class PairSide:
    query: str | None = None
    url: str | None = None


@dataclass(frozen=True)
class Pair:
    pair_id: str
    category: str
    note: str | None
    kr: PairSide
    vn: PairSide


# query는 첫 수집(2026-12-31)으로 확정한 값이다. 검색이 퍼지해서 용량까지 적는다 — 매칭은 query의 단어가 모두 들고
# 용량(amount·unit)이 같은 후보를 우선한다. 발키리에 없는 것: 센시데일리·디페린크림·더마포르테·후시코트·타이거밤 화이트.
# 센시데일리는 발키리 대신 한국 온라인 몰(메딕10) 상품 페이지를 URL로 가리킨다.
# Long Châu에 없는 것: 센시데일리·더마포르테·후시코트·비아핀. Long Châu는 처방약(ED 제네릭·Differin) 가격을 공개하지 않아서
# ED 제네릭은 가격을 공개하는 팜시티 상품 페이지를 URL로 직접 가리킨다(팜시티 검색은 클라이언트 전용이다).
PAIRS = (
    Pair("viagra", "ed", "한국 하나약국 1+1 60정(2,667원/정) 대 베트남 제네릭 데이그라 50(팜시티). 성분 기준", PairSide(query="비아그라 60정"), PairSide(url="https://www.pharmacity.vn/daygra-50mg-1-vi-x-4-vienhop.html")),
    Pair("cialis", "ed", "한국 하나약국 1+1 60정(2,667원/정) 대 타다라필 제네릭 STELLA 10mg(팜시티). 타다라필 기준 제품", PairSide(query="시알리스 60정"), PairSide(url="https://www.pharmacity.vn/thuoc-dieu-tri-roi-loan-cuong-duong-tadalafil-10mg.html")),
    Pair("cialis-5", "ed", "한국 시알리스 1+1과 저용량(일일 복용용) STELLA 5mg 30정 비교(팜시티)", PairSide(query="시알리스 60정"), PairSide(url="https://www.pharmacity.vn/tadalafil-5mg-stella-hop-3-vi-x-10-vien.html")),
    Pair("viagra-100", "ed", "한국 비아그라 1+1 60정 대 실데나필 100 제네릭 데이그라 100(팜시티)", PairSide(query="비아그라 60정"), PairSide(url="https://www.pharmacity.vn/daygra-100mg-hop-4vien.html")),
    Pair("levitra", "ed", "브랜드약(한국 1+1 60정) 대 제네릭, 성분 기준 비교. Long Châu는 처방약 가격 미공개", PairSide(query="레비트라 60정"), PairSide(query="Levina 20mg")),
    Pair("kamagra", "ed", "한국은 젤 7팩+7팩, 베트남은 실데나필 정제. 팜시티에 카마그라 없음, Long Châu는 처방약 가격 미공개", PairSide(query="카마그라"), PairSide(query="Erecfil-100")),
    Pair("priligy", "ed", "브랜드약(한국 1+1 20정) 대 제네릭(다포세틴), 성분 기준 비교. Long Châu는 처방약 가격 미공개", PairSide(query="프릴리지 20정"), PairSide(query="Priligy 30mg")),
    Pair("bepanthen-cream", "skin", "한국은 약국 최저가, 베트남은 Bepanthen Balm 30g", PairSide(query="비판텐 연고 30g"), PairSide(query="Bepanthen Balm")),
    Pair("bepanthen-sensidaily", "skin", "발키리에 없는 보습제. 한국은 온라인 몰(메딕10) 판매가, 베트남은 팜시티 웹가 — 팜시티 앱은 voucher가가 더 쌀 수 있다", PairSide(url="https://medic10.com/products/비판텐-센시데일리-모이스처라이저-bepanthen-sensidaily-200ml-1"), PairSide(url="https://www.pharmacity.vn/bepanthen-sensidaily-kem-duong-am-diu-nhe-danh-cho-da-kho-nhay-cam-va-de-bi-cham-200mlchai.html")),
    Pair("diphen-cream", "skin", "한국은 처방약이라 발키리에 없음. 베트남 Differin 30g도 처방약이라 가격 미공개", PairSide(query="디페린크림"), PairSide(query="Differin")),
    Pair("dermaforte", "skin", "두 소스 모두 미판매", PairSide(query="더마포르테"), PairSide(query="dermaforte")),
    Pair("dermatics-ultra", "skin", "더마틱스 울트라겔 15g 대 Dermatix Ultra 15g(베트남 품절이면 베트남 쪽이 비어 있음)", PairSide(query="더마틱스 울트라겔 15g"), PairSide(query="Dermatix Ultra 15g")),
    Pair("hushicot", "skin", "두 소스 모두 미판매", PairSide(query="후시코트"), PairSide(query="hushicot")),
    Pair("viapin", "skin", "한국 약국 최저가. 베트남 Long Châu 미판매", PairSide(query="비아핀 에멀젼"), PairSide(query="viapin")),
    Pair("voltaren-emulgel", "skin", "한국 50g 대 베트남 20g이라 단량 가격으로 본다. 한국은 약국 최저가", PairSide(query="볼타렌 에멀겔"), PairSide(query="Voltaren Emulgel")),
    Pair("tigerbalm-white", "skin", "발키리에 없음. 베트남 Tiger Balm White 30g", PairSide(query="타이거밤 화이트"), PairSide(query="Tiger Balm White 30g")),
    Pair("canesten-cream", "skin", "카네스텐 크림 20g. 한국은 약국 최저가", PairSide(query="카네스텐 크림 20g"), PairSide(query="Canesten Cream")),
)


def normalize_name(name: str) -> str:
    return "".join(char for char in name.lower() if char.isalnum())


def _words(text: str) -> list[str]:
    return [word for word in (normalize_name(part) for part in re.split(r"\s+", text.strip())) if word]


# ---- 용량 파싱 ----

# 단량으로 셀 단위 어휘. 강도 표기(mg)는 넣지 않는다 — "500mg"은 용량이 아니라 함량이다. 포·팩·캡슐·매는 서로 다른 제형이라 합치지 않는다.
UNIT_WORDS = {"g": "g", "ml": "ml", "cái": "개", "viên": "정", "정": "정", "포": "포", "gói": "포", "개": "개", "팩": "팩", "캡슐": "캡슐", "매": "매"}
_QUANTITY = re.compile(r"(\d+(?:[.,]\d+)?)\s*([^\W\d_]+)", re.UNICODE)
# "Hộp 10 Vỉ x 10 Viên", "Hộp 12 Chai X 20g" 같은 포장 곱셈: 곱셈 기호 양옆의 두 수와 뒤쪽 단위어. 앞 숫자는 반드시 단위어 뒤에 와야 해서 "Tuýp X 82g"에는 안 걸린다.
_MULTIPLIED = re.compile(r"(\d+(?:[.,]\d+)?)\s*[^\W\d_]+\s*[xX*]\s*(\d+(?:[.,]\d+)?)\s*([^\W\d_]+)", re.UNICODE)


def parse_amount(text: str | None) -> tuple[float | None, str | None]:
    """'30g', 'Tuýp X 82g', 'Hộp 10 Vỉ x 10 Viên'(100정), '30정+30정'(60정)에서 총량 (수치, 정규화 단위)을 뽑는다. 못 하면 (None, None)."""
    text = text or ""
    found = [(float(value.replace(",", ".")), word.lower()) for value, word in _QUANTITY.findall(text)]
    measured = [pair for pair in found if pair[1] in UNIT_WORDS]
    if not measured:
        return None, None
    multiplied = _MULTIPLIED.search(text)
    if multiplied and multiplied.group(3).lower() in UNIT_WORDS:
        return round(float(multiplied.group(1).replace(",", ".")) * float(multiplied.group(2).replace(",", ".")), 3), UNIT_WORDS[multiplied.group(3).lower()]
    amount, unit = measured[-1]
    if "+" in text and len({word for _, word in measured}) == 1:
        amount = sum(value for value, _ in measured)
    return round(amount, 3), UNIT_WORDS[unit]


# ---- 이름 매칭 ----

def _matches(plain_words: list[str], product_name: str, needle: str) -> bool:
    haystack = normalize_name(product_name)
    if plain_words and all(word in haystack for word in plain_words):
        return True
    name_words = _words(product_name)
    return bool(name_words) and all(word in needle for word in name_words)


def match_product(query: str, products: list[dict], report=lambda note: None) -> dict | None:
    """query의 단어(용량 표기 제외)가 모두 든 상품을 찾고, 용량이 같은 쪽을 우선한다. 복수면 경고하고 첫 건."""
    words = _words(query)
    if not words:
        return None
    size = parse_amount(query)
    plain_words = [word for word in words if parse_amount(word)[0] is None]
    needle = normalize_name(query)
    exact = [product for product in products if normalize_name(product["name"]) == needle]
    candidates = exact or [product for product in products if _matches(plain_words, product["name"], needle)]
    if not candidates:
        return None
    if not exact and size[0] is not None:
        same_size = [product for product in candidates if (product.get("amount"), product.get("amount_unit")) == size]
        if not same_size:
            report(f"페어 매칭 실패(용량 불일치): {query!r}과 용량이 같은 상품이 없다 ({', '.join(product['name'] for product in candidates)})")
            return None
        candidates = same_size
    if len(candidates) > 1:
        names = ", ".join(product["name"] for product in candidates)
        report(f"페어 매칭 모호: {query!r}이 {len(candidates)}건과 맞아 첫 건을 쓴다 ({names})")
    return candidates[0]


def resolve_side(side: PairSide, products: list[dict], report=lambda note: None) -> dict | None:
    if side.url:
        return next((product for product in products if product["url"] == side.url), None)
    return match_product(side.query, products, report)
