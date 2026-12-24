"""Record docs/demo.webm and docs/demo.gif while the scraper runs for real."""
import html
import shutil
from io import BytesIO
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

from scraper import read_page, save, START_URL

DOCS = Path(__file__).parent / "docs"
SIZE = {"width": 1280, "height": 720}


def result_table(books) -> str:
    rows = "".join(
        f"<tr><td>{html.escape(b.title[:60])}</td><td>{b.price_gbp:.2f}</td><td>{b.rating}</td></tr>"
        for b in books[:14])
    return (
        "<body style='margin:0;background:#0d1421;color:#dce4f0;font:20px Segoe UI;padding:36px 60px'>"
        f"<h1 style='color:#34d399;margin:0 0 16px'>{len(books)} rows saved to books.csv and books.xlsx</h1>"
        "<table style='width:100%;border-collapse:collapse;text-align:left'>"
        "<tr style='color:#8291aa'><th>title</th><th>price (GBP)</th><th>rating</th></tr>"
        f"{rows}</table></body>")


def main() -> None:
    frames, books = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport=SIZE, record_video_dir=str(DOCS / "raw"), record_video_size=SIZE)
        page = context.new_page()

        def snap(ms: int) -> None:
            page.wait_for_timeout(ms)
            frames.append((Image.open(BytesIO(page.screenshot())).convert("RGB").resize((800, 450)), ms))

        url = START_URL
        for number in range(1, 4):
            page.goto(url)
            books.extend(read_page(page))
            page.evaluate(
                """([n, total]) => {
                  const b = document.createElement('div');
                  b.textContent = `Scraping page ${n} - ${total} rows collected`;
                  b.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:9;padding:16px;'
                    + 'background:#0d1421;color:#34d399;font:26px Segoe UI;text-align:center';
                  document.body.appendChild(b);
                  document.querySelectorAll('article.product_pod')
                    .forEach(e => e.style.outline = '3px solid #34d399');
                }""", [number, len(books)])
            snap(1300)
            page.mouse.wheel(0, 600)
            snap(900)
            url = page.locator("li.next a").evaluate("a => a.href")
        page.set_content(result_table(books))
        snap(3000)
        video = page.video
        context.close()
        shutil.move(video.path(), DOCS / "demo.webm")
        browser.close()
    shutil.rmtree(DOCS / "raw", ignore_errors=True)
    save(books, Path(__file__).parent / "sample_output")
    images = [f for f, _ in frames]
    images[0].save(DOCS / "demo.gif", save_all=True, append_images=images[1:],
                   duration=[ms for _, ms in frames], loop=0, optimize=True)
    print(f"recorded {len(frames)} frames, {len(books)} rows")


if __name__ == "__main__":
    main()
