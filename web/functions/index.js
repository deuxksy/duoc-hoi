const pageSize = 25;
const cacheTtlSeconds = 604_800;
const tabs = {
  all: {
    label: "전체 비교",
    nameCol: "display_name",
    filter: "",
    searchCols: "COALESCE(kr_name, '') || ' ' || COALESCE(vn_name, '')",
    order: "brand, display_name, model_id",
  },
  deals: {
    label: "구매 추천",
    nameCol: "kr_name",
    filter: "",
    dealsRange: true,
    searchCols: "kr_name",
    order: "vn_kr_ratio ASC, model_id",
  },
  vietnam: {
    label: "한국 미판매",
    nameCol: "vn_name",
    filter: "is_korea_absent = 1",
    searchCols: "vn_name",
    order: "brand, vn_name, model_id",
  },
};

const number = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 0 });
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
  return `<a href="${escape(url)}" target="_blank" rel="noopener noreferrer">${amount}<span aria-hidden="true"> ↗</span></a>`;
}

function thumbnail(row) {
  const url = [row.kr_image_url, row.vn_image_url].find((value) => /^https:\/\//i.test(value ?? ""));
  return url ? `<img class="product-image" src="${escape(url)}" alt="" width="56" height="56" loading="lazy">` : "";
}

function link(tab, query, page = 1) {
  const params = new URLSearchParams({ tab });
  if (query) params.set("q", query);
  if (page > 1) params.set("page", page);
  return `/?${escape(params.toString())}`;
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

function render({ tab, query, page, rows = [], fxCapturedAt, productCapturedAt, failed }) {
  const deals = tab === "deals";
  const hasNext = rows.length > pageSize;
  return `<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>득템 | 데카트론 가격 비교</title>
<link rel="stylesheet" href="/style.css">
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
      `<a href="${link(key, query)}"${key === tab ? ' aria-current="page"' : ""}>${item.label}</a>`).join("")}</nav>
    <form action="/" role="search">
      <input type="hidden" name="tab" value="${tab}">
      <input type="search" name="q" aria-label="상품명, 브랜드, 모델 ID 검색" placeholder="상품명, 브랜드, 모델 ID" maxlength="100" value="${escape(query)}">
      <button>검색</button>
    </form>
  </div>
  ${failed ? '<p class="message" role="alert">상품을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.</p>' :
    rows.length === 0 ? '<p class="message">표시할 상품이 없습니다.</p>' : `
    <table aria-label="${tabs[tab].label}">
      <thead><tr><th scope="col">상품</th><th scope="col">한국 판매가</th><th scope="col">베트남 판매가</th>${deals ? '<th scope="col">절감액</th>' : ""}</tr></thead>
      <tbody>${rows.slice(0, pageSize).map((row) => `
        <tr>
          <td class="product"><div class="product-details">${thumbnail(row)}<div><strong>${escape(row.name || row.model_id)}</strong><small>${escape(row.brand ? `${row.brand} · ` : "")}${escape(row.model_id)}</small></div></div></td>
          <td data-label="한국 판매가">${price(row.kr_price, "원", row.kr_url)}</td>
          <td data-label="베트남 판매가">${price(row.vn_price, "₫", row.vn_url)}${row.vn_price_krw == null ? "" : `<small>약 ${price(row.vn_price_krw, "원")}</small>`}</td>
          ${deals ? `<td data-label="절감액"><strong class="discount">${price(row.krw_saved, "원")}</strong><small>${escape(row.cheaper_pct)}% 저렴</small></td>` : ""}
        </tr>`).join("")}</tbody>
    </table>`}
  ${!failed && (page > 1 || hasNext) ? `<nav class="pagination" aria-label="페이지 이동">
    ${page > 1 ? `<a href="${link(tab, query, page - 1)}">← 이전</a>` : ""}
    <span>${page} 페이지</span>
    ${hasNext ? `<a href="${link(tab, query, page + 1)}">다음 →</a>` : ""}
  </nav>` : ""}
</section>
<footer class="credit"><a href="https://www.exchangerate-api.com" target="_blank" rel="noopener noreferrer">Rates By Exchange Rate API</a></footer>
</main>
</body>
</html>`;
}

function cacheKey(requestUrl, { tab, query, page, version }) {
  const url = new URL("/", requestUrl);
  url.searchParams.set("tab", tab);
  if (query) url.searchParams.set("q", query);
  if (page > 1) url.searchParams.set("page", page);
  url.searchParams.set("v", `2_${version}`);
  return new Request(url.toString(), { method: "GET" });
}

export async function onRequestGet({ request, env, waitUntil }) {
  const params = new URL(request.url).searchParams;
  const requestedTab = params.get("tab");
  const tab = Object.hasOwn(tabs, requestedTab) ? requestedTab : "deals";
  const query = (params.get("q") ?? "").trim().slice(0, 100);
  const requestedPage = Number(params.get("page"));
  const page = Number.isInteger(requestedPage) && requestedPage > 0 && requestedPage <= 10_000 ? requestedPage : 1;
  const { nameCol, filter, dealsRange, searchCols, order } = tabs[tab];
  const offset = (page - 1) * pageSize;

  let fx;
  let productCapturedAt;
  let hasImages;
  try {
    const [fxRes, prodRes, imageRes] = await env.DB.batch([
      env.DB.prepare("SELECT captured_at, rates_json FROM fx_rate ORDER BY rate_date DESC LIMIT 1"),
      env.DB.prepare("SELECT captured_at FROM product LIMIT 1"),
      env.DB.prepare("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'product_image'"),
    ]);
    fx = fxRes.results[0] ?? null;
    productCapturedAt = prodRes.results[0]?.captured_at ?? null;
    hasImages = imageRes.results.length > 0;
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
  const key = cache ? cacheKey(request.url, { tab, query, page, version }) : null;

  if (key) {
    try {
      const cached = await cache.match(key);
      if (cached) return cached;
    } catch (error) {
      console.error("Cache match failed", error);
    }
  }

  const result = { tab, query, page, fxCapturedAt: fx.captured_at, productCapturedAt };
  const conditions = [];
  const bindings = [];
  if (dealsRange) {
    conditions.push(`vn_kr_ratio IS NOT NULL AND vn_kr_ratio >= ?${bindings.length + 1} AND vn_kr_ratio <= ?${bindings.length + 2}`);
    bindings.push(0.1 / rate, 0.9 / rate);
  } else if (filter) {
    conditions.push(filter);
  }
  if (query) {
    const pattern = `%${query.replace(/[!%_]/g, "!$&")}%`;
    const pIdx = bindings.length + 1;
    conditions.push(`((${searchCols}) LIKE ?${pIdx} ESCAPE '!' OR brand LIKE ?${pIdx} ESCAPE '!' OR model_id LIKE ?${pIdx} ESCAPE '!')`);
    bindings.push(pattern);
  }
  const where = conditions.length ? `WHERE ${conditions.join(" AND ")}` : "";
  const limitIdx = bindings.length + 1;
  const offsetIdx = bindings.length + 2;
  bindings.push(pageSize + 1, offset);

  const imageColumns = hasImages ? `,
    (SELECT image_url FROM product_image WHERE country = 'KR' AND model_id = catalog.model_id) AS kr_image_url,
    (SELECT image_url FROM product_image WHERE country = 'VN' AND model_id = catalog.model_id) AS vn_image_url` : "";
  const productsStmt = env.DB.prepare(`
    SELECT model_id, brand, ${nameCol} AS name, kr_price, kr_url, vn_price, vn_url${imageColumns}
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
