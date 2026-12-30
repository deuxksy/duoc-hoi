"""실제 Chrome을 Playwright으로 1회 실행한 뒤 page를 재사용하는 fetcher (Vesper-X의 BrowserFetcher 방식)."""

import collections
import urllib.parse

from playwright.sync_api import sync_playwright

FETCH_JSON = """
async ([url, headers, body, timeoutMs]) => {
  try {
    const response = await fetch(url, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(timeoutMs),
    });
    const text = await response.text();
    try {
      return { status: response.status, data: JSON.parse(text) };
    } catch {
      return { status: response.status, data: null };
    }
  } catch (error) {
    return { status: 0, data: { message: String(error) } };
  }
}
"""


def is_allowed(request) -> bool:
    return request.resource_type == "document" or urllib.parse.urlsplit(request.url).hostname.endswith(".algolia.net")


class PageError(RuntimeError):
    """페이지를 열지 못했다. status는 HTTP 상태코드(알 수 없으면 None)라서 호출자가 재시도 여부를 정할 수 있다."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class BrowserFetcher:
    """with BrowserFetcher() as fetcher: html = fetcher.html(url); status, data = fetcher.post_json(url, headers, body)

    status 0 은 브라우저 안에서 fetch 자체가 실패한 것이다.
    """

    def __init__(self, headless: bool = True):
        self.headless = headless
        self._playwright = None
        self._browser = None
        self._page = None
        self._events = collections.deque(maxlen=12)

    def __enter__(self) -> "BrowserFetcher":
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(channel="chrome", headless=self.headless)
        # headless 는 UA 에 HeadlessChrome 이 찍히므로 일반 Chrome 표기로 바꾼다. 버전과 플랫폼은 실제 값 그대로 쓴다.
        probe = self._browser.new_context().new_page()
        user_agent = probe.evaluate("navigator.userAgent").replace("HeadlessChrome", "Chrome")
        probe.context.close()
        self._page = self._browser.new_context(user_agent=user_agent).new_page()
        # HTML 문서와 Algolia 호출만 받는다. 스크립트·이미지·분석 beacon 까지 받으면 사이트 쪽 요청이 수십 배로 늘어난다.
        self._page.route("**/*", lambda route: route.continue_() if is_allowed(route.request) else route.abort())
        self._page.on("request", self._on_request)
        self._page.on("response", self._on_response)
        self._page.on("requestfailed", self._on_request_failed)
        self._page.on("console", self._on_console)
        return self

    def html(self, url: str) -> str:
        response = self._page.goto(url, wait_until="domcontentloaded", timeout=30000)
        status = response.status if response else None
        if status != 200 or response.headers.get("cf-mitigated") == "challenge":
            raise PageError(f"페이지를 열 수 없음 (차단 가능성): {url} HTTP {status}", status=status)
        return self._page.content()

    def post_json(self, url: str, headers: dict, body: dict, timeout_ms: int = 60000) -> tuple[int, dict | None]:
        # 베트남 쪽 큰 응답이 멈춘 채 끝나지 않는 일이 있어 한도를 둔다. 한도를 넘기면 status 0 으로 돌아와 재시도된다.
        result = self._page.evaluate(FETCH_JSON, [url, headers, body, timeout_ms])
        return result["status"], result["data"]

    def diagnostics(self) -> str:
        """실패 원인 추적용으로 남긴 브라우저 이벤트 중 최근 것을 돌려준다."""
        return "\n".join(self._events)

    def _on_request(self, request) -> None:
        if "algolia" in request.url:
            self._events.append(f"요청 {request.method} 본문 {len(request.post_data or '')}자 {request.url[-60:]}")

    def _on_response(self, response) -> None:
        if "algolia" in response.url:
            self._events.append(f"응답 {response.status} {response.url[-60:]}")

    def _on_request_failed(self, request) -> None:
        if "algolia" in request.url:
            self._events.append(f"실패 {request.failure} {request.url[-60:]}")

    def _on_console(self, message) -> None:
        # CORS 거부 등 fetch 실패 사유는 콘솔에만 찍힌다.
        if message.type == "error" and "algolia" in message.text:
            self._events.append(f"콘솔 {message.text[:300]}")

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()
