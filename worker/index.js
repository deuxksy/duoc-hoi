export const FX_URL = "https://open.er-api.com/v6/latest/USD";

export function fxUrl(apiKey) {
  const key = String(apiKey ?? "").trim();
  if (key) {
    return `https://v6.exchangerate-api.com/v6/${encodeURIComponent(key)}/latest/USD`;
  }
  return FX_URL;
}

const kstDateFormatter = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul" });

export function kstDate(date) {
  return kstDateFormatter.format(date);
}

export function parseRates(payload) {
  if (payload?.result != null && payload.result !== "success") {
    throw new Error(`환율 API 오류: ${payload["error-type"] || payload.result}`);
  }
  const raw = payload?.conversion_rates ?? payload?.rates ?? {};
  const parsed = {};
  for (const [code, value] of Object.entries(raw)) {
    if (typeof value === "number" && Number.isFinite(value) && value > 0) {
      parsed[code] = value;
    }
  }
  if (!parsed.KRW || !parsed.VND) {
    throw new Error("환율 응답에 유효한 KRW 또는 VND가 없음");
  }
  return parsed;
}

export async function updateFxRate(env, { fetchImpl = fetch, now = () => new Date() } = {}) {
  const response = await fetchImpl(fxUrl(env?.EXCHANGERATE_API_KEY), { headers: { "User-Agent": "shopping/0.1" } });
  if (!response.ok) {
    throw new Error(`환율 API HTTP ${response.status}`);
  }
  const rates = parseRates(await response.json());
  const current = now();
  const capturedAt = current.toISOString().replace(/\.\d{3}Z$/, "Z");
  const rateDate = kstDate(current);
  await env.DB.prepare(`
    INSERT INTO fx_rate (rate_date, captured_at, rates_json)
    VALUES (?, ?, ?)
    ON CONFLICT(rate_date) DO UPDATE SET
      captured_at = excluded.captured_at,
      rates_json = excluded.rates_json
  `).bind(rateDate, capturedAt, JSON.stringify(rates)).run();
  return { rate_date: rateDate, captured_at: capturedAt, count: Object.keys(rates).length, rates };
}

export default {
  async scheduled(_controller, env) {
    await updateFxRate(env);
  },
};
