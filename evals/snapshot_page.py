"""Save a webpage's text to evals/pages/<name>.txt so benchmarks run on FIXED input.

  python evals/snapshot_page.py https://example.com/article my_article

This approximates the extension's extractor (BeautifulSoup, not a real browser). For the exact text
Helium sends in production, open the page, open the popup, right-click it -> Inspect, and in the
console run:   extractPageContent().then(copy)    then paste the clipboard into evals/pages/<name>.txt
"""
import sys
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup

#Webpage content ka snapshot lena, taaki tests repeatable hon
url, name = sys.argv[1], sys.argv[2]
html = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Helium-eval/1.0"}), timeout=30).read()
soup = BeautifulSoup(html, "html.parser")
for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "aside"]):
    tag.decompose()
title = soup.title.get_text(strip=True) if soup.title else ""
text = f"Page Title: {title}\n\nPage Content:\n" + soup.get_text("\n", strip=True)
out = Path(__file__).parent / "pages" / f"{name}.txt"
out.parent.mkdir(exist_ok=True)
out.write_text(text[:60000], encoding="utf-8")
print(f"saved {out} ({min(len(text), 60000)} chars)")