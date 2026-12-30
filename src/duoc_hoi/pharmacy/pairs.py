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


# query는 첫 수집(2026-12-31)으로 확정한 값이다. 발키리·Long Châu 둘 다 검색이 퍼지해서 용량까지 적는다.
# 발키리에 없는 것: 센시데일리·디페린크림·더마포르테·후시코트·타이거밤 화이트. Long Châu에 없는 것: 센시데일리·더마포르테·후시코트·비아핀.
# Long Châu는 처방약(ED 제네릭·Differin) 가격을 공개하지 않아 그 페어의 VN 가격은 비어 있다.
PAIRS = (
    Pair("viagra", "ed", "브랜드약(한국 1+1 60정) 대 제네릭, 성분 기준 비교. Long Châu는 처방약 가격 미공개", PairSide(query="비아그라"), PairSide(query="Sildenafil 50 DHG")),
    Pair("cialis", "ed", "브랜드약(한국 1+1 60정) 대 제네릭, 성분 기준 비교. Long Châu는 처방약 가격 미공개", PairSide(query="시알리스"), PairSide(query="Tadalafil 20mg Davipharm")),
    Pair("levitra", "ed", "브랜드약(한국 1+1 60정) 대 제네릭, 성분 기준 비교. Long Châu는 처방약 가격 미공개", PairSide(query="레비트라"), PairSide(query="Levina 20mg")),
    Pair("kamagra", "ed", "한국은 젤 7팩+7팩, 베트남은 실데나필 정제. 제형이 다르고 Long Châu는 처방약 가격 미공개", PairSide(query="카마그라"), PairSide(query="Erecfil-100")),
    Pair("priligy", "ed", "브랜드약 대 제네릭(다포세틴), 성분 기준 비교. Long Châu는 처방약 가격 미공개", PairSide(query="프릴리지"), PairSide(query="Priligy 30mg")),
    Pair("bepanthen-cream", "skin", "한국은 약국 최저가, 베트남은 Bepanthen Balm 30g", PairSide(query="비판텐 연고 30g"), PairSide(query="Bepanthen Balm")),
    Pair("bepanthen-sensidaily", "skin", "두 소스 모두 미판매", PairSide(query="비판텐 센시데일리"), PairSide(query="sensidaily")),
    Pair("diphen-cream", "skin", "한국은 처방약이라 발키리에 없음. 베트남 Differin 30g도 처방약이라 가격 미공개", PairSide(query="디페린크림"), PairSide(query="Differin")),
    Pair("dermaforte", "skin", "두 소스 모두 미판매", PairSide(query="더마포르테"), PairSide(query="dermaforte")),
    Pair("dermatics-ultra", "skin", "더마틱스 울트라겔 15g 대 Dermatix Ultra 15g", PairSide(query="더마틱스 울트라겔 15g"), PairSide(query="Dermatix Ultra")),
    Pair("hushicot", "skin", "두 소스 모두 미판매", PairSide(query="후시코트"), PairSide(query="hushicot")),
    Pair("viapin", "skin", "한국 약국 최저가. 베트남 Long Châu 미판매", PairSide(query="비아핀 에멀젼"), PairSide(query="viapin")),
    Pair("voltaren-emulgel", "skin", "한국 50g 대 베트남 20g이라 단량 가격으로 본다. 한국은 약국 최저가", PairSide(query="볼타렌 에멀겔"), PairSide(query="Voltaren Emulgel")),
    Pair("tigerbalm-white", "skin", "발키리에 없음. 베트남 Tiger Balm White 30g", PairSide(query="타이거밤 화이트"), PairSide(query="Tiger Balm White")),
    Pair("canesten-cream", "skin", "카네스텐 크림 20g. 한국은 약국 최저가", PairSide(query="카네스텐 크림 20g"), PairSide(query="Canesten Cream")),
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
