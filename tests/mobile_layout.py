"""Verificação independente do CSS em Chromium offline com controles sintéticos."""
import ast
from pathlib import Path
import shutil
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
source = ast.parse((ROOT / "app.py").read_text())
styles = "".join(node.value for node in ast.walk(source)
                 if isinstance(node, ast.Constant) and isinstance(node.value, str)
                 and node.value.strip().startswith("<style>") and "</style>" in node.value)
css = (ROOT / "mobile.css").read_text()
nav = "".join(f'<div data-testid="stColumn"><div data-testid="stButton"><button><p>{s}</p></button></div></div>'
              for s in ["Início", "Cotar", "Entregas", "Histórico"])
product = """<div data-testid="stColumn"><div data-testid="stNumberInput">
<input value="123"><button>−</button><button>+</button></div></div>"""
html = f"""<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">
<style>*{{box-sizing:border-box}} [data-testid=stHorizontalBlock],[data-testid=stNumberInput]{{display:flex}}
input{{min-width:0;width:100%}} [data-testid=stButton] button{{width:100%;padding:0}}p{{margin:0}}</style>
{styles}<style>{css}</style><main data-testid="stApp">
<div class="block-container"><div class="st-key-product_grid">
<div data-testid="stHorizontalBlock">{product*2}</div></div></div>
<div class="st-key-bottom_nav"><div data-testid="stHorizontalBlock">{nav}</div></div></main>"""

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=shutil.which("chromium"), headless=True,
                                 args=["--disable-background-networking"])
    for w, h in [(320,568),(360,800),(375,667),(390,844),(412,915),(768,1024),(1024,768)]:
        page = browser.new_page(viewport=dict(width=w, height=h), offline=True, has_touch=True,
                                is_mobile=True)
        page.route("**/*", lambda route: route.abort())
        page.set_content(html)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), w
        for field in page.locator("input").all():
            assert field.evaluate("el => parseFloat(getComputedStyle(el).fontSize)") >= 16
        for element in page.locator("button:visible, input:visible").all():
            box = element.bounding_box()
            assert box["height"] >= 44 and box["width"] >= 44, (w, box)
            assert box["x"] >= 0 and box["x"] + box["width"] <= w, (w, box)
        if w <= 768:
            assert page.locator(".st-key-bottom_nav button:visible").count() == 4
        print(f"{w}x{h} OK")
        page.close()
    browser.close()
