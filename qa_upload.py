"""Exercise the upload form against a disposable local database without running OCR or AI."""
import gc
import os
import tempfile
import threading
import socket
from playwright.sync_api import sync_playwright
import uvicorn


def check_upload():
    with tempfile.TemporaryDirectory(dir=os.path.abspath('temp')) as folder, socket.socket() as sock:
        os.environ['QH_DATA_DIR'] = folder
        import app
        app.c.close()  # Release the module-level SQLite setup connection on Windows.
        app.process_project = lambda pid: None
        sock.bind(('127.0.0.1', 0))
        host = '127.0.0.1:%s' % sock.getsockname()[1]
        app.ALLOWED.add(host)
        server = uvicorn.Server(uvicorn.Config(app.app, log_level='error'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=app.browser(), headless=True)
                page = browser.new_page()
                page.set_default_timeout(8000)
                page.route('**/api/health', lambda route: route.fulfill(json={'gpu': {}}))
                page.goto('http://' + host, wait_until='networkidle')
                page.evaluate("go('create')")
                submit = page.get_by_role('button', name='Upload and analyse')
                for full in (True, False):
                    page.fill('#ptitle', 'Cloud Computing Fundamentals')
                    submit.click()
                    assert page.inner_text('#toast') == 'Choose the syllabus file.'
                    fields = {'syllabus':['course.pdf'], 'sources':['book.pdf']}
                    if full:
                        fields['sources'].append('notes.txt')
                        fields.update(template=['[2111000306020081].pdf'], outcomes=['course.pdf'],
                                      history=['[2111000306020081].pdf','past.pdf'])
                    for key, names in fields.items():
                        page.set_input_files(f'input[name={key}]', [
                            dict(name=n, mimeType='application/pdf', buffer=n.encode()) for n in names])
                        if key == 'syllabus':
                            submit.click()
                            assert 'textbook' in page.inner_text('#toast')
                    with page.expect_response(lambda r: r.url.endswith('/api/projects') and r.request.method == 'POST') as response:
                        submit.click()
                    result = response.value.json()
                    assert response.value.ok, result
                    assert [f['original'] for f in result['files']] == sum(fields.values(), [])
                    assert [f['role'] for f in result['files']] == (['syllabus','source','source','template','outcomes','past','past'] if full else ['syllabus','source'])
                    page.wait_for_function("step === 'documents' && route === 'project'")
                    print('Upload verified:', len(result['files']), 'files')
                    page.evaluate("go('create')")
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            gc.collect()


if __name__ == '__main__':
    check_upload()
