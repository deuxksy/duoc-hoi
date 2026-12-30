"""큐레이션 페어 테이블과 이름 매칭.

데카트론과 달리 양쪽 사이트에 공유 키가 없어 "같은 제품" 판정은 사람이 내린다.
여기 있는 PAIRS가 그 판정 결과이고, match_product는 판정 뒤의 query 해석만 한다.
"""

from dataclasses import dataclass

KR_SOURCES = ("barkiri", "hanamedi")
VN_SOURCES = ("longchau",)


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


# query는 가설이다. 첫 수집 결과로 다듬고, 이름으로 못 찾으면 url로 직접 가리킨다.
PAIRS = (
    Pair("viagra", "ed", "브랜드약 대 제네릭, 성분 기준 비교", PairSide(query="비아그라"), PairSide(query="sildenafil")),
    Pair("cialis", "ed", "브랜드약 대 제네릭, 성분 기준 비교", PairSide(query="시알리스"), PairSide(query="tadalafil")),
    Pair("levitra", "ed", "브랜드약 대 제네릭, 성분 기준 비교", PairSide(query="레비트라"), PairSide(query="vardenafil")),
    Pair("kamagra", "ed", "브랜드약 대 제네릭, 성분 기준 비교", PairSide(query="카마그라"), PairSide(query="sildenafil")),
    Pair("priligy", "ed", "브랜드약 대 제네릭, VN 미판매 가능성", PairSide(query="프릴리지"), PairSide(query="dapoxetine")),
    Pair("bepanthen-cream", "skin", "한국은 약국 최저가", PairSide(query="비판텐 연고 30g"), PairSide(query="bepanthen")),
    Pair("bepanthen-sensidaily", "skin", "한국은 약국 최저가", PairSide(query="비판텐 센시데일리"), PairSide(query="sensidaily")),
    Pair("diphen-cream", "skin", "용량 차이(한국 15g 대 VN 30g)", PairSide(query="디페린크림"), PairSide(query="diphen")),
    Pair("dermaforte", "skin", "한국은 약국 최저가", PairSide(query="더마포르테"), PairSide(query="dermaforte")),
    Pair("dermatics-ultra", "skin", "한국은 약국 최저가", PairSide(query="더마틱스울트라"), PairSide(query="dermatics")),
    Pair("hushicot", "skin", "한국 미판매 예상", PairSide(query="후시코트"), PairSide(query="hushicot")),
    Pair("viapin", "skin", "용량 차이(한국 50g 대 VN 100g)", PairSide(query="비아핀"), PairSide(query="viapin")),
    Pair("voltaren-emulgel", "skin", "한국은 약국 최저가", PairSide(query="볼타렌 에멀겔"), PairSide(query="voltaren")),
    Pair("tigerbalm-white", "skin", "한국은 약국 최저가", PairSide(query="타이거밤 화이트"), PairSide(query="tiger balm")),
    Pair("canesten-cream", "skin", "한국은 약국 최저가", PairSide(query="카네스텐크림"), PairSide(query="canesten")),
)


def normalize_name(name: str) -> str:
    return "".join(char for char in name.lower() if char.isalnum())


def match_product(query: str, products: list[dict], report=lambda note: None) -> dict | None:
    needle = normalize_name(query)
    exact = [product for product in products if normalize_name(product["name"]) == needle]
    partial = exact or [
        product
        for product in products
        if needle in normalize_name(product["name"]) or normalize_name(product["name"]) in needle
    ]
    if not partial:
        return None
    if len(partial) > 1:
        names = ", ".join(product["name"] for product in partial)
        report(f"페어 매칭 모호: {query!r}이 {len(partial)}건과 맞아 첫 건을 쓴다 ({names})")
    return partial[0]


def resolve_side(side: PairSide, products: list[dict], report=lambda note: None) -> dict | None:
    if side.url:
        return next((product for product in products if product["url"] == side.url), None)
    return match_product(side.query, products, report)
