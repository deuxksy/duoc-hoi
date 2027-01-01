// 웹 약국 탭 스모크: env.DB를 스텁으로 갈아끼워 onRequestGet을 부른다 (네트워크·D1 없음).
import { onRequestGet } from "../web/functions/index.js";

const FX = { captured_at: "2026-12-30T06:00:00Z", rates_json: JSON.stringify({ KRW: 1331.3417, VND: 25954.1544 }) };
const CAPTURED = "2026-12-31T12:00:00+09:00";
const both = { in_kr: 1, in_vn: 1 };
const pharmacyRows = [
  { ...both, pair_id: "bepanthen-cream", category: "skin", note: "한국은 약국 최저가", name: "비판텐 연고 30g", kr_name: "비판텐 연고 30g", kr_price: 9500, kr_url: "https://barkiri.com/products/p97", kr_amount: 30, kr_amount_unit: "g", vn_name: "Kem bôi Bepanthen Balm", vn_price: 67450, vn_url: "https://nhathuoclongchau.com.vn/x", vn_amount: 30, vn_amount_unit: "g", vn_price_krw: 3460, cheaper_pct: 63.6, grade: 5, kr_unit_price: 316.7, vn_unit_price_krw: 115.3, basis: "unit" },
  { ...both, pair_id: "viagra", category: "ed", note: "Long Châu는 처방약 가격 미공개", name: "비아그라 30정+비아그라 30정", kr_name: "비아그라 30정+비아그라 30정", kr_price: 160000, kr_url: "https://hanamedi.com/#product-2", kr_amount: 60, kr_amount_unit: "정", vn_name: "Thuốc Sildenafil 50 DHG", vn_price: null, vn_url: "https://nhathuoclongchau.com.vn/y", vn_amount: 1, vn_amount_unit: "정", vn_price_krw: null, cheaper_pct: null, grade: null, kr_unit_price: 2666.7, vn_unit_price_krw: null, basis: "total" },
  { in_kr: 1, in_vn: 0, pair_id: "viapin", category: "skin", note: null, name: "비아핀 에멀젼 46.5g", kr_name: "비아핀 에멀젼 46.5g", kr_price: 6000, kr_url: "https://barkiri.com/products/p816", kr_amount: 46.5, kr_amount_unit: "g", vn_name: null, vn_price: null, vn_url: null, vn_amount: null, vn_amount_unit: null, vn_price_krw: null, cheaper_pct: null, grade: null, kr_unit_price: null, vn_unit_price_krw: null },
  { in_kr: 0, in_vn: 1, pair_id: "tigerbalm-white", category: "skin", note: null, name: "Cao xoa Tiger Balm White", kr_name: null, kr_price: null, kr_url: null, kr_amount: null, kr_amount_unit: null, vn_name: "Cao xoa Tiger Balm White", vn_price: 65000, vn_url: "https://nhathuoclongchau.com.vn/z", vn_amount: 30, vn_amount_unit: "g", vn_price_krw: 3334, cheaper_pct: null, grade: null, kr_unit_price: null, vn_unit_price_krw: null },
  { in_kr: 0, in_vn: 0, pair_id: "hushicot", category: "skin", note: "두 소스 모두 미판매", name: null, kr_name: null, kr_price: null, kr_url: null, kr_amount: null, kr_amount_unit: null, vn_name: null, vn_price: null, vn_url: null, vn_amount: null, vn_amount_unit: null, vn_price_krw: null, cheaper_pct: null, grade: null, kr_unit_price: null, vn_unit_price_krw: null },
];
const catalogRows = [{ model_id: "m1", brand: "KIPRUN", name: "Running shoe", kr_price: 100000, kr_url: "https://www.decathlon.co.kr/p1", vn_price: 1000000, vn_url: "https://www.decathlon.vn/p1" }];

function makeDB() {
  const log = [];
  const prepare = (sql) => {
    const stmt = {
      sql,
      args: [],
      bind(...args) { stmt.args = args; return stmt; },
      async all() {
        log.push([sql, stmt.args]);
        if (sql.includes("DISTINCT category")) return { results: [{ category: "ed" }, { category: "skin" }] };
        if (sql.includes("DISTINCT brand")) return { results: [{ brand: "KIPRUN" }] };
        if (sql.includes("FROM pharmacy_compare")) return { results: pharmacyRows };
        if (sql.includes("FROM catalog")) return { results: catalogRows };
        throw new Error("unexpected: " + sql);
      },
    };
    return stmt;
  };
  const batch = async (stmts) => stmts.map((stmt) => ({ results: stmt.sql.includes("fx_rate") ? [FX] : stmt.sql.includes("captured_at") ? [{ captured_at: CAPTURED }] : [] }));
  return { prepare, batch, log };
}

async function get(url) {
  const env = { DB: makeDB() };
  const res = await onRequestGet({ request: new Request("https://example.test" + url), env, waitUntil: () => {} });
  return { status: res.status, html: await res.text(), log: env.DB.log };
}

let failed = 0;
const check = (ok, message) => { console.log((ok ? "ok:   " : "FAIL: ") + message); if (!ok) failed++; };

const p = await get("/?tab=pharmacy");
check(p.status === 200, `pharmacy status 200 (${p.status})`);
check(p.html.includes("약국"), "pharmacy tab label (ko)");
check(p.html.includes("비판텐 연고 30g"), "pair name");
check(p.html.includes('class="grade"') && p.html.includes("★5"), "grade badge");
check(p.html.includes("한국에만") && p.html.includes("베트남에만"), "one-side labels");
check(p.html.includes("단량 가격"), "unit price label");
check(p.html.includes("단량 기준"), "basis label shown for unit-priced pairs");
check(p.log.some(([sql]) => sql.includes("basis")), "basis column selected");
check(p.html.includes("가격 미공개"), "hidden price label (prescription)");
check(p.html.includes("피부") && p.html.includes("ED약"), "category labels");
check(p.html.includes('href="https://barkiri.com/products/p97"') && p.html.includes('href="https://nhathuoclongchau.com.vn/x"'), "source links");
check(p.html.includes("한국은 약국 최저가"), "note shown");
check(p.html.includes('class="pair-note" title="한국은 약국 최저가"'), "full note kept in title for the truncated line");
check(/<td class="product"><div class="product-details"><div><strong class="product-name">[^<]+<\/strong><small>[^<]+<\/small><small class="pair-note"/.test(p.html), "name, category and note stacked inside one wrapper (not flex items side by side)");
check(!p.html.includes("undefined"), "no 'undefined' product name for a neither-side pair");
check(p.log.some(([sql]) => sql.includes("in_kr OR in_vn")), "web hides pairs missing on both sides");
check(p.html.includes('href="https://nhathuoclongchau.com.vn/y"'), "VN source link even when price is hidden");
check(!p.html.includes("model_id"), "no model_id leak");
check(p.log.some(([sql, args]) => sql.includes("category = ?") && args.includes("skin")), "pharmacy tab defaults to the skin category");
check(p.html.includes('<option value="skin" selected>'), "skin option is selected by default");

const e = await get("/?tab=pharmacy&brand=ed");
check(e.status === 200 && e.log.some(([sql, args]) => sql.includes("category = ?") && args.includes("ed")), "category filter bound");

const s = await get("/?tab=pharmacy&q=bepanthen");
check(s.status === 200 && s.log.some(([sql]) => sql.includes("LIKE")), "search uses LIKE");

const vi = await get("/?tab=pharmacy&lang=vi");
check(vi.status === 200 && vi.html.includes("Nhà thuốc"), "vi tab label");

const d = await get("/?tab=deals");
check(d.status === 200 && d.html.includes("Running shoe") && d.html.includes("KIPRUN"), "deals regression");

const a = await get("/?tab=all");
check(a.status === 200 && a.html.includes("Running shoe"), "all-tab regression");

process.exit(failed ? 1 : 0);
