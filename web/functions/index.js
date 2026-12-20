const pageSize = 25;
const tabs = {
  all: { label: "전체 비교", view: "price_comparison", name: "COALESCE(kr_name, vn_name)", order: "brand, name, model_id" },
  deals: { label: "구매 추천", view: "worth_buying", name: "kr_name", order: "cheaper_pct DESC, krw_saved DESC, model_id" },
  vietnam: { label: "한국 미판매", view: "korea_absent", name: "vn_name", order: "brand, name, model_id" },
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

function link(tab, query, page = 1) {
  const params = new URLSearchParams({ tab });
  if (query) params.set("q", query);
  if (page > 1) params.set("page", page);
  return `/?${escape(params.toString())}`;
}

function render({ tab, query, page, rows = [], capturedAt, failed }) {
  const deals = tab === "deals";
  const hasNext = rows.length > pageSize;
  const captured = capturedAt ? new Date(capturedAt) : null;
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
  ${captured && Number.isFinite(captured.valueOf()) ? `<p class="updated">수집 기준 <time datetime="${escape(capturedAt)}">${date.format(captured)} (KST)</time></p>` : ""}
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
          <td class="product"><strong>${escape(row.name || row.model_id)}</strong><small>${escape(row.brand ? `${row.brand} · ` : "")}${escape(row.model_id)}</small></td>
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
</main>
</body>
</html>`;
}

export async function onRequestGet({ request, env }) {
  const params = new URL(request.url).searchParams;
  const requestedTab = params.get("tab");
  const tab = Object.hasOwn(tabs, requestedTab) ? requestedTab : "deals";
  const query = (params.get("q") ?? "").trim().slice(0, 100);
  const requestedPage = Number(params.get("page"));
  const page = Number.isInteger(requestedPage) && requestedPage > 0 && requestedPage <= 10_000 ? requestedPage : 1;
  const { view, name, order } = tabs[tab];
  const searchNames = tab === "all" ? "COALESCE(kr_name, '') || ' ' || COALESCE(vn_name, '')" : name;
  const pattern = query ? `%${query.replace(/[!%_]/g, "!$&")}%` : "%";
  const result = { tab, query, page };

  try {
    const [products, capture] = await env.DB.batch([
      env.DB.prepare(`
        SELECT *, ${name} AS name FROM ${view}
        WHERE ?1 = '%' OR (${searchNames}) LIKE ?1 ESCAPE '!' OR brand LIKE ?1 ESCAPE '!' OR model_id LIKE ?1 ESCAPE '!'
        ORDER BY ${order} LIMIT ?2 OFFSET ?3
      `).bind(pattern, pageSize + 1, (page - 1) * pageSize),
      env.DB.prepare("SELECT captured_at FROM fx_rate LIMIT 1"),
    ]);
    result.rows = products.results;
    result.capturedAt = capture.results[0]?.captured_at;
  } catch (error) {
    console.error("D1 catalog query failed", error);
    result.failed = true;
  }

  return new Response(render(result), {
    status: result.failed ? 503 : 200,
    headers: { "Content-Type": "text/html; charset=utf-8" },
  });
}
