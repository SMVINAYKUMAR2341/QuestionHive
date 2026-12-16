"""Drive one UI action then screenshot. Usage: qa_flow.py <pid> <out.png> <js-to-run> [wait_ms]"""
import sys, json
from playwright.sync_api import sync_playwright
pid, out, js = sys.argv[1], sys.argv[2], sys.argv[3]
wait = int(sys.argv[4]) if len(sys.argv) > 4 else 2500
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome', headless=True)
    pg = b.new_page(viewport={'width': 1600, 'height': 940}, accept_downloads=True)
    pg.on('dialog', lambda d: (errs.append('dialog: ' + d.message[:300]), d.accept()))
    pg.on('console', lambda m: errs.append(f'{m.type}: {m.text}') if m.type == 'error' and 'favicon' not in m.text else None)
    pg.on('pageerror', lambda e: errs.append('pageerror: ' + str(e)))
    pg.goto('http://127.0.0.1:8765/', wait_until='networkidle'); pg.wait_for_timeout(800)
    pg.evaluate(f"openProject('{pid}')"); pg.wait_for_timeout(1500)
    pg.evaluate(f"(async()=>{{{js}}})()"); pg.wait_for_timeout(wait)
    pg.screenshot(path=out)
    print(pg.evaluate("document.getElementById('toast').hidden?'':document.getElementById('toast').textContent"))
    b.close()
print(json.dumps([e for e in errs if 'Failed to load resource' not in e or '404' not in e], indent=1))
