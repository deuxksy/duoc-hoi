export const languages = {
  ko: { label: "한국어", flag: "🇰🇷" },
  vi: { label: "Tiếng Việt", flag: "🇻🇳" },
  en: { label: "English", flag: "🇺🇸" },
};

const messages = {
  ko: {
    locale: "ko-KR", siteName: "득템",
    language: "언어", all: "전체 비교", deals: "구매 추천", vietnam: "한국 미판매",
    byName: "브랜드·상품명순", bySavings: "절감액 큰 순", byDiscount: "할인율 높은 순", byPrice: "베트남 가격 낮은 순",
    korea: "한국", vietnamCountry: "베트남", collected: "상품 수집", exchangeRate: "환율 기준", updated: "수집 기준",
    cheaper: "저렴", moreExpensive: "비쌈", title: "데카트론 가격 비교", subtitle: "한국과 베트남의 판매가를 한눈에",
    catalog: "상품 목록", categories: "상품 분류", brand: "브랜드", allBrands: "브랜드 전체", sort: "정렬",
    searchHint: "상품명, 브랜드, 모델 ID", search: "검색",
    failure: "상품을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.", empty: "표시할 상품이 없습니다.",
    product: "상품", koreaPrice: "한국 판매가", vietnamPrice: "베트남 판매가", savings: "절감액",
    approximate: "약", pagination: "페이지 이동", previous: "이전", next: "다음", page: (n) => `${n} 페이지`,
    pharmacy: "약국", pharmacyTitle: "약국 가격 비교", unitPrice: "단량 가격", krOnly: "한국에만 판매", vnOnly: "베트남에만 판매",
    grade: "사기 좋은 등급", priceHidden: "가격 미공개", categoryEd: "ED약", categorySkin: "피부·상처", byUnit: "단량 기준",
  },
  vi: {
    locale: "vi-VN", siteName: "Săn Deal",
    language: "Ngôn ngữ", all: "Tất cả", deals: "Đáng mua", vietnam: "Không bán tại Hàn Quốc",
    byName: "Theo thương hiệu và tên sản phẩm", bySavings: "Tiết kiệm nhiều nhất",
    byDiscount: "Tỷ lệ giảm giá cao nhất", byPrice: "Giá tại Việt Nam thấp nhất",
    korea: "Hàn Quốc", vietnamCountry: "Việt Nam", collected: "Thu thập sản phẩm", exchangeRate: "Cập nhật tỷ giá", updated: "Cập nhật",
    cheaper: "rẻ hơn", moreExpensive: "đắt hơn", title: "So sánh giá Decathlon", subtitle: "So sánh giá bán tại Hàn Quốc và Việt Nam",
    catalog: "Danh sách sản phẩm", categories: "Nhóm sản phẩm", brand: "Thương hiệu", allBrands: "Tất cả thương hiệu", sort: "Sắp xếp",
    searchHint: "Tên sản phẩm, thương hiệu, mã mẫu", search: "Tìm kiếm",
    failure: "Không thể tải sản phẩm. Vui lòng thử lại sau.", empty: "Không có sản phẩm để hiển thị.",
    product: "Sản phẩm", koreaPrice: "Giá tại Hàn Quốc", vietnamPrice: "Giá tại Việt Nam", savings: "Tiết kiệm",
    approximate: "Khoảng", pagination: "Điều hướng trang", previous: "Trước", next: "Sau", page: (n) => `Trang ${n}`,
    pharmacy: "Nhà thuốc", pharmacyTitle: "So sánh giá nhà thuốc", unitPrice: "Giá trên đơn vị", krOnly: "Chỉ bán tại Hàn Quốc", vnOnly: "Chỉ bán tại Việt Nam",
    grade: "Cấp độ đáng mua", priceHidden: "Chưa công bố giá", categoryEd: "Thuốc ED", categorySkin: "Da liễu", byUnit: "Theo đơn vị",
  },
  en: {
    locale: "en", siteName: "Good Find",
    language: "Language", all: "Compare all", deals: "Best buys", vietnam: "Unavailable in Korea",
    byName: "Brand and product name", bySavings: "Highest savings", byDiscount: "Highest discount", byPrice: "Lowest Vietnam price",
    korea: "Korea", vietnamCountry: "Vietnam", collected: "Products collected", exchangeRate: "Exchange rate updated", updated: "Updated",
    cheaper: "cheaper", moreExpensive: "more expensive", title: "Decathlon price comparison", subtitle: "Compare prices in Korea and Vietnam",
    catalog: "Product list", categories: "Product categories", brand: "Brand", allBrands: "All brands", sort: "Sort",
    searchHint: "Product name, brand, model ID", search: "Search",
    failure: "Could not load products. Please try again later.", empty: "No products to display.",
    product: "Product", koreaPrice: "Price in Korea", vietnamPrice: "Price in Vietnam", savings: "Savings",
    approximate: "About", pagination: "Pagination", previous: "Previous", next: "Next", page: (n) => `Page ${n}`,
    pharmacy: "Pharmacy", pharmacyTitle: "Pharmacy price comparison", unitPrice: "Unit price", krOnly: "Korea only", vnOnly: "Vietnam only",
    grade: "Value grade", priceHidden: "Price not listed", categoryEd: "ED drugs", categorySkin: "Skin care", byUnit: "per unit",
  },
};

export const locales = Object.fromEntries(Object.entries(messages).map(([lang, { locale, ...copy }]) => [
  lang, {
    ...copy,
    number: new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }),
    rating: new Intl.NumberFormat(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
    percent: new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 }),
    date: new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Seoul" }),
  },
]));
