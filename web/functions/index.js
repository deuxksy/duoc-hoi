import { languages, locales } from "../i18n.js";

const pageSize = 25;
const cacheTtlSeconds = 604_800;
const renderVersion = 29;
const runningBrands = ["KIPRUN", "KALENJI", "EVADICT"];
const defaultBrand = runningBrands[0];
// 약국 탭은 카테고리(ed·skin)로 거른다. 기본은 피부·상처 — 가격 비교가 실제로 되는 페어가 이쪽에 몰려 있다.
const defaultCategory = "skin";
const vietnamPriceSort = { label: "byPrice", order: "vn_price IS NULL, vn_price, model_id" };
const pharmacyPriceSort = { label: "byPrice", order: "vn_price IS NULL, vn_price, pair_id" };
const tabs = {
  all: {
    label: "all",
    nameCol: "display_name",
    filter: "",
    order: "brand, display_name, model_id",
    sortLabel: "byName",
  },
  deals: {
    label: "deals",
    nameCol: "kr_name",
    filter: "",
    dealsRange: true,
    order: "vn_kr_ratio ASC, model_id",
    sortLabel: "bySavings",
  },
  vietnam: {
    label: "vietnam",
    nameCol: "vn_name",
    filter: "is_korea_absent = 1",
    order: "brand, vn_name, model_id",
    sortLabel: "byName",
  },
  pharmacy: {
    label: "pharmacy",
    nameCol: "kr_name",
    filter: "",
    order: "cheaper_pct DESC NULLS LAST, pair_id",
    sortLabel: "bySavings",
  },
};

const nameSegments = new Intl.Segmenter("ko-KR", { granularity: "grapheme" });
const searchCols = "COALESCE(kr_name, '') || ' ' || COALESCE(vn_name, '')";

function escape(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function price(number, value, unit, url) {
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
  const name = String(row.name ?? row.model_id ?? row.pair_id ?? "");
  const characters = Array.from(nameSegments.segment(name), ({ segment }) => segment);
  if (characters.length <= 15) return `<strong class="product-name">${escape(name)}</strong>`;
  const shortName = characters.slice(0, 15).join("").trimEnd();
  return `<strong class="product-name" title="${escape(name)}"><span class="product-name-full">${escape(name)}</span><span class="product-name-short" aria-hidden="true">${escape(shortName)}...</span></strong>`;
}

function ratings(row, tab, copy) {
  const labels = [
    ["🇰🇷", copy.korea, row.kr_rating, row.kr_review_count, tab !== "vietnam"],
    ["🇻🇳", copy.vietnamCountry, row.vn_rating, row.vn_review_count, tab !== "deals"],
  ].filter(([, , rating, count, visible]) => visible && Number.isFinite(rating) && count > 0);
  if (!labels.length) return "";
  return `<small class="product-ratings">${labels.map(([flag, country, rating, count]) =>
    `<span><span role="img" aria-label="${country}">${flag}</span> ${copy.rating.format(rating)}(${copy.number.format(count)})</span>`
  ).join(" ")}</small>`;
}

function catalogParams({ lang, tab, query, brand, sort, page = 1 }) {
  const params = new URLSearchParams({ tab });
  if (lang !== "ko") params.set("lang", lang);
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
  if (tab === "deals") options.discount = { label: "byDiscount", order: tabs.deals.order };
  options.price = tab === "pharmacy" ? pharmacyPriceSort : vietnamPriceSort;
  return options;
}

function categoryLabel(code, copy) {
  return { ed: copy.categoryEd, skin: copy.categorySkin }[code] ?? code;
}

function option(value, label, selected) {
  return `<option value="${escape(value)}"${value === selected ? " selected" : ""}>${escape(label)}</option>`;
}

function formatTime(date, label, iso) {
  if (!iso) return "";
  const parsed = new Date(iso);
  if (!Number.isFinite(parsed.valueOf())) return "";
  return `<p class="updated">${label} <time datetime="${escape(iso)}">${date.format(parsed)} (KST)</time></p>`;
}

function renderTimestamps(copy, productCapturedAt, fxCapturedAt) {
  const productHtml = formatTime(copy.date, copy.collected, productCapturedAt);
  const fxHtml = formatTime(copy.date, copy.exchangeRate, fxCapturedAt);
  if (productHtml && fxHtml && productCapturedAt !== fxCapturedAt) {
    return `<div>${productHtml}${fxHtml}</div>`;
  }
  return formatTime(copy.date, copy.updated, productHtml ? productCapturedAt : fxCapturedAt);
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

function priceDifference(percent, copy) {
  if (percent == null) return "";
  if (percent === 0) return "<small>0%</small>";
  const [symbol, label, direction] = percent > 0 ? ["▼", copy.cheaper, "down"] : ["▲", copy.moreExpensive, "up"];
  const amount = copy.percent.format(Math.abs(percent) / 100);
  return `<small aria-label="${amount} ${label}"><span class="price-arrow-${direction}" aria-hidden="true">${symbol}</span> ${amount}</small>`;
}

function sourceLink(url, text) {
  if (!/^https?:\/\//i.test(url ?? "")) return text;
  return `<a href="${escape(url)}" target="_blank" rel="noopener noreferrer">${text}<span class="price-link-arrow" aria-hidden="true"> ↗</span></a>`;
}

function unitPrice(copy, value, amount, unit) {
  if (value == null || !amount || !unit) return "";
  return `<small class="unit-price">${copy.unitPrice}: ${price(copy.number, value, "₩")}/${escape(unit)}</small>`;
}

function pharmacyRow(row, copy) {
  // 처방약은 Long Châu가 가격을 공개하지 않아 in_vn인데 vn_price가 비어 있다. 가격이 없어도 출처 링크는 남긴다.
  const vietnam = row.vn_price_krw == null
    ? (row.in_vn ? `<span class="muted">${sourceLink(row.vn_url, copy.priceHidden)}</span>` : price(copy.number, null, "₩"))
    : `${copy.approximate} ${price(copy.number, row.vn_price_krw, "₩", row.vn_url)}<small class="local-price">${price(copy.number, row.vn_price, "₫")}</small>`;
  const badge = row.grade != null
    ? `<span class="grade" aria-label="${copy.grade} ${row.grade}">★${row.grade}</span>`
    : row.in_kr && !row.in_vn ? `<small>${copy.krOnly}</small>` : row.in_vn && !row.in_kr ? `<small>${copy.vnOnly}</small>` : "";
  return `<tr>
          <td class="product"><div class="product-details"><div>${productName(row)}<small>${escape(categoryLabel(row.category, copy))}</small>${row.note ? `<small class="pair-note" title="${escape(row.note)}">${escape(row.note)}</small>` : ""}</div></div></td>
          <td data-label="🇰🇷">${price(copy.number, row.kr_price, "₩", row.kr_url)}${unitPrice(copy, row.kr_unit_price, row.kr_amount, row.kr_amount_unit)}</td>
          <td data-label="🇻🇳">${vietnam}${unitPrice(copy, row.vn_unit_price_krw, row.vn_amount, row.vn_amount_unit)}</td>
          <td data-label="💵"><strong class="discount">${priceDifference(row.cheaper_pct, copy)}</strong>${row.basis === "unit" ? `<small class="basis">${copy.byUnit}</small>` : ""}${badge}</td>
        </tr>`;
}

function render({ lang, tab, query, page, brand = "", sort = "", brands = [], rows = [], fxCapturedAt, productCapturedAt, failed }) {
  const copy = locales[lang];
  const deals = tab === "deals";
  const pharmacy = tab === "pharmacy";
  const fourColumns = deals || pharmacy;
  const title = pharmacy ? copy.pharmacyTitle : copy.title;
  const hasNext = rows.length > pageSize;
  return `<!doctype html>
<html lang="${lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${copy.siteName} | ${title}</title>
<link rel="stylesheet" href="/style.css?v=${renderVersion}">
</head>
<body>
<main>
<header class="hero">
  <div><p class="brand">${copy.siteName}</p><h1>${title}</h1><p class="subtitle">${copy.subtitle}</p></div>
  <div>
    <nav class="languages" aria-label="${copy.language}">${Object.entries(languages).map(([code, { label, flag }]) =>
      `<a href="${link({ lang: code, tab, query, brand, sort, page })}" lang="${code}" hreflang="${code}" aria-label="${label}"${code === lang ? ' aria-current="page"' : ""}><span aria-hidden="true">${flag}</span></a>`).join("")}</nav>
    ${renderTimestamps(copy, productCapturedAt, fxCapturedAt)}
  </div>
</header>
<section class="catalog" aria-label="${copy.catalog}">
  <div class="toolbar">
    <nav aria-label="${copy.categories}">${Object.entries(tabs).map(([key, item]) =>
      `<a href="${link({ lang, tab: key, query, brand, sort: key === tab ? sort : "" })}"${key === tab ? ' aria-current="page"' : ""}>${copy[item.label]}</a>`).join("")}</nav>
    <form action="/" role="search">
      <input type="hidden" name="tab" value="${tab}">
      ${lang === "ko" ? "" : `<input type="hidden" name="lang" value="${lang}">`}
      <select name="brand" aria-label="${copy.brand}" onchange="this.form.requestSubmit()">${option("", copy.allBrands, brand)}${brands.map((name) => option(name, pharmacy ? categoryLabel(name, copy) : name, brand)).join("")}</select>
      <select name="sort" aria-label="${copy.sort}" onchange="this.form.requestSubmit()">${Object.entries(sortOptions(tab)).map(([key, item]) => option(key, copy[item.label], sort)).join("")}</select>
      <input type="search" name="q" aria-label="${copy.searchHint}" placeholder="${copy.searchHint}" maxlength="100" value="${escape(query)}">
      <button aria-label="${copy.search}">🔍</button>
    </form>
  </div>
  ${failed ? `<p class="message" role="alert">${copy.failure}</p>` :
    rows.length === 0 ? `<p class="message">${copy.empty}</p>` : `
    <table aria-label="${copy[tabs[tab].label]}">
      <thead><tr><th scope="col" aria-label="${copy.product}">📦</th><th scope="col" aria-label="${copy.koreaPrice}">🇰🇷</th><th scope="col" aria-label="${copy.vietnamPrice}">🇻🇳</th>${fourColumns ? `<th scope="col" aria-label="${copy.savings}">💵</th>` : ""}</tr></thead>
      <tbody>${rows.slice(0, pageSize).map((row) => pharmacy ? pharmacyRow(row, copy) : `
        <tr>
          <td class="product"><div class="product-details">${thumbnail(row)}<div>${productName(row)}<small>${escape(row.brand ? `${row.brand} · ` : "")}${escape(row.model_id)}</small>${ratings(row, tab, copy)}</div></div></td>
          <td data-label="🇰🇷">${price(copy.number, row.kr_price, "₩", row.kr_url)}</td>
          <td data-label="🇻🇳">${row.vn_price_krw == null ? price(copy.number, null, "₩") : `${copy.approximate} ${price(copy.number, row.vn_price_krw, "₩", row.vn_url)}<small class="local-price">${price(copy.number, row.vn_price, "₫")}</small>`}</td>
          ${deals ? `<td data-label="💵"><strong class="discount">${price(copy.number, row.krw_saved, "₩")}</strong>${priceDifference(row.cheaper_pct, copy)}</td>` : ""}
        </tr>`).join("")}</tbody>
    </table>`}
  ${!failed && (page > 1 || hasNext) ? `<nav class="pagination" aria-label="${copy.pagination}">
    ${page > 1 ? `<a href="${link({ lang, tab, query, brand, sort, page: page - 1 })}">← ${copy.previous}</a>` : ""}
    <span>${copy.page(copy.number.format(page))}</span>
    ${hasNext ? `<a href="${link({ lang, tab, query, brand, sort, page: page + 1 })}">${copy.next} →</a>` : ""}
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
  const requestedLang = params.get("lang");
  const lang = Object.hasOwn(locales, requestedLang) ? requestedLang : "ko";
  const requestedTab = params.get("tab");
  const tab = Object.hasOwn(tabs, requestedTab) ? requestedTab : "deals";
  const query = (params.get("q") ?? "").trim().slice(0, 100);
  const requestedPage = Number(params.get("page"));
  const page = Number.isInteger(requestedPage) && requestedPage > 0 && requestedPage <= 10_000 ? requestedPage : 1;
  const { nameCol, filter, dealsRange } = tabs[tab];
  const pharmacy = tab === "pharmacy";
  const displayName = pharmacy
    ? (lang === "ko" ? "COALESCE(kr_name, vn_name, pair_id)" : "COALESCE(NULLIF(vn_name, ''), NULLIF(kr_name, ''), pair_id)")
    : lang === "ko"
      ? nameCol
      : "COALESCE(NULLIF(vn_name, ''), NULLIF(kr_name, ''))";
  const sorts = sortOptions(tab);
  const requestedSort = params.get("sort") ?? "";
  const sort = Object.hasOwn(sorts, requestedSort) ? requestedSort : "";
  const requestedBrand = (params.get("brand") ?? (pharmacy ? defaultCategory : defaultBrand)).trim().slice(0, 100);
  const offset = (page - 1) * pageSize;

  const state = { lang, tab, query, brand: requestedBrand, sort, page };
  let fx;
  let productCapturedAt;
  let hasImages;
  let hasReviews;
  try {
    const [fxRes, prodRes, tableRes] = await env.DB.batch([
      env.DB.prepare("SELECT captured_at, rates_json FROM fx_rate ORDER BY rate_date DESC LIMIT 1"),
      env.DB.prepare(pharmacy ? "SELECT MAX(scraped_at) AS captured_at FROM pharmacy_product" : "SELECT captured_at FROM product LIMIT 1"),
      env.DB.prepare("SELECT name FROM sqlite_master WHERE type = 'table' AND name IN ('product_image', 'product_review')"),
    ]);
    fx = fxRes.results[0] ?? null;
    productCapturedAt = prodRes.results[0]?.captured_at ?? null;
    hasImages = tableRes.results.some((row) => row.name === "product_image");
    hasReviews = tableRes.results.some((row) => row.name === "product_review");
  } catch (error) {
    console.error("D1 version query failed", error);
    return new Response(render({ ...state, failed: true }), {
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
    return new Response(render({ ...state, failed: true }), {
      status: 503,
      headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
    });
  }

  const version = productCapturedAt ? `${productCapturedAt}_${fx.captured_at}` : fx.captured_at;
  const cache = typeof caches !== "undefined" ? caches.default : null;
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
  // 약국 탭은 두 소스 어디에도 없는 페어는 보이지 않는다(수집 리포트에만 남는다).
  const conditions = pharmacy ? ["(in_kr OR in_vn)"] : [];
  const bindings = [];
  if (dealsRange) {
    conditions.push(`vn_kr_ratio IS NOT NULL AND vn_kr_ratio >= ?${bindings.length + 1} AND vn_kr_ratio <= ?${bindings.length + 2}`);
    bindings.push(0.1 / rate, 0.9 / rate);
  } else if (filter) {
    conditions.push(filter);
  }
  const brandWhere = conditions.length ? `WHERE ${conditions.join(" AND ")}` : "";
  try {
    if (pharmacy) {
      // 약국 탭은 브랜드 대신 페어 카테고리(ed·skin)로 거른다.
      const categories = await env.DB.prepare("SELECT DISTINCT category FROM pharmacy_compare ORDER BY category").all();
      result.brands = categories.results.map((row) => row.category).filter(Boolean);
      result.brand = result.brands.includes(requestedBrand) ? requestedBrand : "";
    } else {
      const brandsStmt = env.DB.prepare(`SELECT DISTINCT brand FROM catalog ${brandWhere} ORDER BY brand`);
      const brands = await (bindings.length ? brandsStmt.bind(...bindings) : brandsStmt).all();
      const available = brands.results.map((row) => row.brand).filter(Boolean);
      result.brands = [
        ...runningBrands.filter((name) => available.includes(name)),
        ...available.filter((name) => !runningBrands.includes(name)),
      ];
      result.brand = available.includes(requestedBrand) ? requestedBrand : "";
    }
  } catch (error) {
    console.error("D1 brand query failed", error);
    return new Response(render({ ...result, failed: true }), {
      status: 503,
      headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
    });
  }
  if (result.brand) {
    bindings.push(result.brand);
    conditions.push(`${pharmacy ? "category" : "brand"} = ?${bindings.length}`);
  }
  if (query) {
    const pattern = `%${query.replace(/[!%_]/g, "!$&")}%`;
    const pIdx = bindings.length + 1;
    conditions.push(pharmacy
      ? `(${searchCols}) LIKE ?${pIdx} ESCAPE '!'`
      : `((${searchCols}) LIKE ?${pIdx} ESCAPE '!' OR brand LIKE ?${pIdx} ESCAPE '!' OR model_id LIKE ?${pIdx} ESCAPE '!')`);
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
  // 약국 view는 환산·등급을 이미 계산해 오므로 enrich를 타지 않는다.
  const productsStmt = pharmacy
    ? env.DB.prepare(`
    SELECT pair_id, category, note, in_kr, in_vn, ${displayName} AS name, kr_name, kr_price, kr_url, kr_amount, kr_amount_unit,
           vn_name, vn_price, vn_url, vn_amount, vn_amount_unit, vn_price_krw, cheaper_pct, grade, kr_unit_price, vn_unit_price_krw, basis
    FROM pharmacy_compare
    ${where}
    ORDER BY ${order} LIMIT ?${limitIdx} OFFSET ?${offsetIdx}
  `).bind(...bindings)
    : env.DB.prepare(`
    SELECT model_id, brand, ${displayName} AS name, kr_price, kr_url, vn_price, vn_url${imageColumns}${reviewColumns}
    FROM catalog
    ${where}
    ORDER BY ${order} LIMIT ?${limitIdx} OFFSET ?${offsetIdx}
  `).bind(...bindings);

  try {
    const products = await productsStmt.all();
    result.rows = pharmacy ? products.results : products.results.map((row) => enrich(row, rate));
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
