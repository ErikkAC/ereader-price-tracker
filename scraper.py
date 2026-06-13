import re

from playwright.sync_api import sync_playwright

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

PRICE_RE = re.compile(r"([0-9]{1,4}(?:[.,][0-9]{3})*(?:[.,][0-9]{2}))")


def _parse_price(text):
    if not text:
        return None
    match = PRICE_RE.search(text.replace("\xa0", " "))
    if not match:
        return None
    raw = match.group(1)
    # Normalize "1.234,56" or "1234,56" -> 1234.56
    raw = raw.replace(".", "").replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return None


def fetch_price(url):
    """Fetch the current price for a product page.

    Returns {"price": float, "store": str} or None if the price
    couldn't be found (e.g. product out of stock).
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(
                user_agent=USER_AGENT,
                locale="es-ES",
                viewport={"width": 1280, "height": 800},
            )
            page = context.new_page()
            page.goto(url, timeout=30000, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)

            element = page.query_selector('[data-e2e="price-card"][class*="sale"]')
            if element is None:
                element = page.query_selector('[data-e2e="price-card"]')

            price = _parse_price(element.inner_text()) if element else None
            if price is None:
                return None

            return {"price": price, "store": "PcComponentes"}
        finally:
            browser.close()
