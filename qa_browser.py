"""Browser QA: drive the real UI with Chrome, capture screenshots and console errors.
Usage: python qa_browser.py <project_id> <outdir> [steps...]"""
import sys, json, time
from playwright.sync_api import sync_playwright

pid, out = sys.argv[1], sys.argv[2]
steps = sys.argv[3:] or ['dashboard', 'system', 'documents', 'template', 'syllabus', 'outcomes', 'pattern', 'editor']
errors = []
with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome', headless=True)
    pg = b.new_page(viewport={'width': 1600, 'height': 940})
    pg.on('console', lambda m: errors.append(f'{m.type}: {m.text}') if m.type in ('error', 'warning') else None)
    pg.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
    pg.goto('http://127.0.0.1:8765/', wait_until='networkidle')
    pg.wait_for_timeout(1500)
    for st in steps:
        if st == 'dashboard':
            pg.evaluate("go('dashboard')")
        elif st == 'system':
            pg.evaluate("go('system')")
        elif st.startswith('editor-view'):
            v = int(st.split(':')[1])
            pg.evaluate(f"openProject('{pid}','editor')"); pg.wait_for_timeout(1500)
            pg.evaluate(f"view={v};document.querySelector('#prevpane select').selectedIndex={v};drawPreview()")
        elif st.startswith('editor-tab'):
            t = int(st.split(':')[1])
            pg.evaluate(f"openProject('{pid}','editor')"); pg.wait_for_timeout(1500)
            pg.evaluate(f"tab={t};renderLeft()")
        else:
            pg.evaluate(f"openProject('{pid}','{st}')")
        pg.wait_for_timeout(2500)
        pg.screenshot(path=f'{out}/{st.replace(":", "_")}.png')
    b.close()
print(json.dumps(errors, indent=1))
