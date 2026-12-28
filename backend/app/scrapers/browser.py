from app.scrapers.types import ScraperError


class PlaywrightRenderer:
    """Lazy wrapper around Playwright for JS-rendered fallback pages."""

    def __init__(self, timeout_ms: int = 20_000) -> None:
        self._timeout_ms = timeout_ms

    async def fetch_html(self, url: str, wait_selector: str | None = None) -> str:
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise ScraperError(
                "Playwright não está instalado. Instale o extra opcional com "
                "`uv sync --extra browser` e execute `playwright install chromium`."
            ) from exc

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                page = await browser.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=self._timeout_ms)
                if wait_selector:
                    await page.wait_for_selector(wait_selector, timeout=self._timeout_ms)
                return await page.content()
            finally:
                await browser.close()
