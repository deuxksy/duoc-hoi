const pageSize = 25;
const cacheTtlSeconds = 604_800;
const renderVersion = 18;
const runningBrands = ["KIPRUN", "KALENJI", "EVADICT"];
const defaultBrand = runningBrands[0];
const vietnamPriceSort = { label: "베트남 가격 낮은 순", order: "vn_price IS NULL, vn_price, model_id" };
const tabs = {
  all: {
    label: "전체 비교",
    nameCol: "display_name",
    filter: "",
    searchCols: "COALESCE(kr_name, '') || ' ' || COALESCE(vn_name, '')",
    order: "brand, display_name, model_id",
    sortLabel: "브랜드·상품명순",
  },
  deals: {
    label: "구매 추천",
    nameCol: "kr_name",
    filter: "",
    dealsRange: true,
    searchCols: "kr_name",
    order: "vn_kr_ratio ASC, model_id",
    sortLabel: "절감액 큰 순",
  },
  vietnam: {
    label: "한국 미판매",
    nameCol: "vn_name",
    filter: "is_korea_absent = 1",
    searchCols: "vn_name",
    order: "brand, vn_name, model_id",
    sortLabel: "브랜드·상품명순",
  },
};

const number = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 0 });
const ratingNumber = new Intl.NumberFormat("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nameSegments = new Intl.Segmenter("ko-KR", { granularity: "grapheme" });
const date = new Intl.DateTimeFormat("ko-KR", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Seoul",
});

function escape(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function price(value, unit, url) {
  if (value == null) return '<span class="muted">—</span>';
  const amount = `${number.format(value)} ${unit}`;
  if (!/^https?:\/\//i.test(url ?? "")) return amount;
  return `<a href="${escape(url)}" target="_blank" rel="noopener noreferrer">${amount}<span class="price-link-arrow" aria-hidden="true"> ↗</span></a>`;
}

function thumbnail(row) {
  const url = [row.kr_image_url, row.vn_image_url].find((value) => /^https:\/\//i.test(value ?? ""));
  return url ? `<img class="product-image" src="${escape(url)}" alt="" width="80" height="80" loading="lazy">` : "";
}

function productName(row) {
  const name = String(row.name || row.model_id);
  const characters = Array.from(nameSegments.segment(name), ({ segment }) => segment);
  if (characters.length <= 15) return `<strong class="product-name">${escape(name)}</strong>`;
  const shortName = characters.slice(0, 15).join("").trimEnd();
  return `<strong class="product-name" title="${escape(name)}"><span class="product-name-full">${escape(name)}</span><span class="product-name-short" aria-hidden="true">${escape(shortName)}...</span></strong>`;
}

function ratings(row, tab) {
  const labels = [
    ["🇰🇷", "한국", row.kr_rating, row.kr_review_count, tab !== "vietnam"],
    ["🇻🇳", "베트남", row.vn_rating, row.vn_review_count, tab !== "deals"],
  ].filter(([, , rating, count, visible]) => visible && Number.isFinite(rating) && count > 0);
  if (!labels.length) return "";
  return `<small class="product-ratings">${labels.map(([flag, country, rating, count]) =>
    `<span><span role="img" aria-label="${country}">${flag}</span> ${ratingNumber.format(rating)}(${number.format(count)})</span>`
  ).join(" ")}</small>`;
}

function catalogParams({ tab, query, brand, sort, page = 1 }) {
  const params = new URLSearchParams({ tab });
  if (query) params.set("q", query);
  if (brand !== undefined) params.set("brand", brand);
  if (sort) params.set("sort", sort);
  if (page > 1) params.set("page", page);
  return params;
}

function link(state) {
  return `/?${escape(catalogParams(state).toString())}`;
}

function sortOptions(tab) {
  const options = { "": { label: tabs[tab].sortLabel, order: tabs[tab].order } };
  if (tab === "deals") options.discount = { label: "할인율 높은 순", order: tabs.deals.order };
  options.price = vietnamPriceSort;
  return options;
}

function option(value, label, selected) {
  return `<option value="${escape(value)}"${value === selected ? " selected" : ""}>${escape(label)}</option>`;
}

function formatTime(label, iso) {
  if (!iso) return "";
  const parsed = new Date(iso);
  if (!Number.isFinite(parsed.valueOf())) return "";
  return `<p class="updated">${label} <time datetime="${escape(iso)}">${date.format(parsed)} (KST)</time></p>`;
}

function renderTimestamps(productCapturedAt, fxCapturedAt) {
  const productHtml = formatTime("상품 수집", productCapturedAt);
  const fxHtml = formatTime("환율 기준", fxCapturedAt);
  if (productHtml && fxHtml && productCapturedAt !== fxCapturedAt) {
    return `<div>${productHtml}${fxHtml}</div>`;
  }
  return formatTime("수집 기준", productHtml ? productCapturedAt : fxCapturedAt);
}

function enrich(row, rate) {
  if (row.vn_price == null) return { ...row, vn_price_krw: null, krw_saved: null, cheaper_pct: null };
  const vnPriceKrw = row.vn_price * rate;
  if (row.kr_price == null || row.kr_price <= 0) {
    return { ...row, vn_price_krw: vnPriceKrw, krw_saved: null, cheaper_pct: null };
  }
  return {
    ...row,
    vn_price_krw: vnPriceKrw,
    krw_saved: Math.round(row.kr_price - vnPriceKrw),
    cheaper_pct: Math.round(((row.kr_price - vnPriceKrw) / row.kr_price) * 1000) / 10,
  };
}

function priceDifference(percent) {
  if (percent == null) return "";
  if (percent === 0) return "<small>0%</small>";
  const [symbol, label, direction] = percent > 0 ? ["▼", "저렴", "down"] : ["▲", "비쌈", "up"];
  const amount = Math.abs(percent);
  return `<small aria-label="${amount}% ${label}"><span class="price-arrow-${direction}" aria-hidden="true">${symbol}</span> ${amount}%</small>`;
}

function render({ tab, query, page, brand = "", sort = "", brands = [], rows = [], fxCapturedAt, productCapturedAt, failed }) {
  const deals = tab === "deals";
  const hasNext = rows.length > pageSize;
  return `<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>득템 | 데카트론 가격 비교</title>
<link rel="stylesheet" href="/style.css?v=${renderVersion}">
</head>
<body>
<main>
<header class="hero">
  <div><p class="brand">득템</p><h1>데카트론 가격 비교</h1><p class="subtitle">한국과 베트남의 판매가를 한눈에</p></div>
  ${renderTimestamps(productCapturedAt, fxCapturedAt)}
</header>
<section class="catalog" aria-label="상품 목록">
  <div class="toolbar">
    <nav aria-label="상품 분류">${Object.entries(tabs).map(([key, item]) =>
      `<a href="${link({ tab: key, query, brand, sort: key === tab ? sort : "" })}"${key === tab ? ' aria-current="page"' : ""}>${item.label}</a>`).join("")}</nav>
    <form action="/" role="search">
      <input type="hidden" name="tab" value="${tab}">
      <select name="brand" aria-label="브랜드" onchange="this.form.requestSubmit()">${option("", "브랜드 전체", brand)}${brands.map((name) => option(name, name, brand)).join("")}</select>
      <select name="sort" aria-label="정렬" onchange="this.form.requestSubmit()">${Object.entries(sortOptions(tab)).map(([key, item]) => option(key, item.label, sort)).join("")}</select>
      <input type="search" name="q" aria-label="상품명, 브랜드, 모델 ID 검색" placeholder="상품명, 브랜드, 모델 ID" maxlength="100" value="${escape(query)}">
      <button aria-label="검색">🔍</button>
    </form>
  </div>
  ${failed ? '<p class="message" role="alert">상품을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.</p>' :
    rows.length === 0 ? '<p class="message">표시할 상품이 없습니다.</p>' : `
    <table aria-label="${tabs[tab].label}">
      <thead><tr><th scope="col" aria-label="상품">📦</th><th scope="col" aria-label="한국 판매가">🇰🇷</th><th scope="col" aria-label="베트남 판매가">🇻🇳</th>${deals ? '<th scope="col" aria-label="절감액">💵</th>' : ""}</tr></thead>
      <tbody>${rows.slice(0, pageSize).map((row) => `
        <tr>
          <td class="product"><div class="product-details">${thumbnail(row)}<div>${productName(row)}<small>${escape(row.brand ? `${row.brand} · ` : "")}${escape(row.model_id)}</small>${ratings(row, tab)}</div></div></td>
          <td data-label="🇰🇷">${price(row.kr_price, "₩", row.kr_url)}</td>
          <td data-label="🇻🇳">${row.vn_price_krw == null ? price(null, "₩") : `약 ${price(row.vn_price_krw, "₩", row.vn_url)}<small class="local-price">${price(row.vn_price, "₫")}</small>`}</td>
          ${deals ? `<td data-label="💵"><strong class="discount">${price(row.krw_saved, "₩")}</strong>${priceDifference(row.cheaper_pct)}</td>` : ""}
        </tr>`).join("")}</tbody>
    </table>`}
  ${!failed && (page > 1 || hasNext) ? `<nav class="pagination" aria-label="페이지 이동">
    ${page > 1 ? `<a href="${link({ tab, query, brand, sort, page: page - 1 })}">← 이전</a>` : ""}
    <span>${page} 페이지</span>
    ${hasNext ? `<a href="${link({ tab, query, brand, sort, page: page + 1 })}">다음 →</a>` : ""}
  </nav>` : ""}
</section>
<footer class="credit"><a href="https://www.exchangerate-api.com" target="_blank" rel="noopener noreferrer">Rates By Exchange Rate API</a></footer>
</main>
</body>
</html>`;
}

function cacheKey(requestUrl, state, version) {
  const url = new URL("/", requestUrl);
  url.search = catalogParams(state).toString();
  url.searchParams.set("v", `${renderVersion}_${version}`);
  return new Request(url.toString(), { method: "GET" });
}

export async function onRequestGet({ request, env, waitUntil }) {
  const params = new URL(request.url).searchParams;
  const requestedTab = params.get("tab");
  const tab = Object.hasOwn(tabs, requestedTab) ? requestedTab : "deals";
  const query = (params.get("q") ?? "").trim().slice(0, 100);
  const requestedPage = Number(params.get("page"));
  const page = Number.isInteger(requestedPage) && requestedPage > 0 && requestedPage <= 10_000 ? requestedPage : 1;
  const { nameCol, filter, dealsRange, searchCols } = tabs[tab];
  const sorts = sortOptions(tab);
  const requestedSort = params.get("sort") ?? "";
  const sort = Object.hasOwn(sorts, requestedSort) ? requestedSort : "";
  const requestedBrand = (params.get("brand") ?? defaultBrand).trim().slice(0, 100);
  const offset = (page - 1) * pageSize;

  let fx;
  let productCapturedAt;
  let hasImages;
  let hasReviews;
  try {
    const [fxRes, prodRes, tableRes] = await env.DB.batch([
      env.DB.prepare("SELECT captured_at, rates_json FROM fx_rate ORDER BY rate_date DESC LIMIT 1"),
      env.DB.prepare("SELECT captured_at FROM product LIMIT 1"),
      env.DB.prepare("SELECT name FROM sqlite_master WHERE type = 'table' AND name IN ('product_image', 'product_review')"),
    ]);
    fx = fxRes.results[0] ?? null;
    productCapturedAt = prodRes.results[0]?.captured_at ?? null;
    hasImages = tableRes.results.some((row) => row.name === "product_image");
    hasReviews = tableRes.results.some((row) => row.name === "product_review");
  } catch (error) {
    console.error("D1 version query failed", error);
    return new Response(render({ tab, query, page, failed: true }), {
      status: 503,
      headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
    });
  }

  let rates = null;
  try {
    rates = fx?.rates_json ? JSON.parse(fx.rates_json) : null;
  } catch (error) {
    console.error("Invalid fx_rate JSON", error);
  }
  const rate = rates ? Number(rates.KRW) / Number(rates.VND) : NaN;
  if (!fx?.captured_at || !Number.isFinite(rate) || rate <= 0) {
    console.error("Invalid fx_rate row", fx);
    return new Response(render({ tab, query, page, failed: true }), {
      status: 503,
      headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
    });
  }

  const version = productCapturedAt ? `${productCapturedAt}_${fx.captured_at}` : fx.captured_at;
  const cache = typeof caches !== "undefined" ? caches.default : null;
  const state = { tab, query, brand: requestedBrand, sort, page };
  const key = cache ? cacheKey(request.url, state, version) : null;

  if (key) {
    try {
      const cached = await cache.match(key);
      if (cached) return cached;
    } catch (error) {
      console.error("Cache match failed", error);
    }
  }

  const result = { ...state, fxCapturedAt: fx.captured_at, productCapturedAt };
  const conditions = [];
  const bindings = [];
  if (dealsRange) {
    conditions.push(`vn_kr_ratio IS NOT NULL AND vn_kr_ratio >= ?${bindings.length + 1} AND vn_kr_ratio <= ?${bindings.length + 2}`);
    bindings.push(0.1 / rate, 0.9 / rate);
  } else if (filter) {
    conditions.push(filter);
  }
  const brandWhere = conditions.length ? `WHERE ${conditions.join(" AND ")}` : "";
  try {
    const brandsStmt = env.DB.prepare(`SELECT DISTINCT brand FROM catalog ${brandWhere} ORDER BY brand`);
    const brands = await (bindings.length ? brandsStmt.bind(...bindings) : brandsStmt).all();
    const available = brands.results.map((row) => row.brand).filter(Boolean);
    result.brands = [
      ...runningBrands.filter((name) => available.includes(name)),
      ...available.filter((name) => !runningBrands.includes(name)),
    ];
    result.brand = available.includes(requestedBrand) ? requestedBrand : "";
  } catch (error) {
    console.error("D1 brand query failed", error);
    return new Response(render({ ...result, failed: true }), {
      status: 503,
      headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
    });
  }
  if (result.brand) {
    bindings.push(result.brand);
    conditions.push(`brand = ?${bindings.length}`);
  }
  if (query) {
    const pattern = `%${query.replace(/[!%_]/g, "!$&")}%`;
    const pIdx = bindings.length + 1;
    conditions.push(`((${searchCols}) LIKE ?${pIdx} ESCAPE '!' OR brand LIKE ?${pIdx} ESCAPE '!' OR model_id LIKE ?${pIdx} ESCAPE '!')`);
    bindings.push(pattern);
  }
  const where = conditions.length ? `WHERE ${conditions.join(" AND ")}` : "";
  let order = sorts[sort].order;
  if (tab === "deals" && sort === "") {
    bindings.push(rate);
    order = `(kr_price - vn_price * ?${bindings.length}) DESC, model_id`;
  }
  const limitIdx = bindings.length + 1;
  const offsetIdx = bindings.length + 2;
  bindings.push(pageSize + 1, offset);

  const imageColumns = hasImages ? `,
    (SELECT image_url FROM product_image WHERE country = 'KR' AND model_id = catalog.model_id) AS kr_image_url,
    (SELECT image_url FROM product_image WHERE country = 'VN' AND model_id = catalog.model_id) AS vn_image_url` : "";
  const reviewColumns = hasReviews ? ["KR", "VN"].map((country) => `,
    (SELECT rating FROM product_review WHERE country = '${country}' AND model_id = catalog.model_id) AS ${country.toLowerCase()}_rating,
    (SELECT review_count FROM product_review WHERE country = '${country}' AND model_id = catalog.model_id) AS ${country.toLowerCase()}_review_count`
  ).join("") : "";
  const productsStmt = env.DB.prepare(`
    SELECT model_id, brand, ${nameCol} AS name, kr_price, kr_url, vn_price, vn_url${imageColumns}${reviewColumns}
    FROM catalog
    ${where}
    ORDER BY ${order} LIMIT ?${limitIdx} OFFSET ?${offsetIdx}
  `).bind(...bindings);

  try {
    const products = await productsStmt.all();
    result.rows = products.results.map((row) => enrich(row, rate));
  } catch (error) {
    console.error("D1 catalog query failed", error);
    result.failed = true;
  }

  const response = new Response(render(result), {
    status: result.failed ? 503 : 200,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": result.failed ? "no-store" : `public, max-age=60, s-maxage=${cacheTtlSeconds}`,
    },
  });

  if (!result.failed && key) {
    const put = cache.put(key, response.clone()).catch((error) => console.error("Cache put failed", error));
    if (typeof waitUntil === "function") waitUntil(put);
    else await put;
  }

  return response;
}
