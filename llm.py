"""Local Ollama client, model discovery, GPU status and a real readiness test."""
import json, os, re, subprocess, threading, time, urllib.request, urllib.error
from contextvars import ContextVar

job_model = ContextVar('job_model', default=None)

HOST = 'http://' + os.environ.get('OLLAMA_HOST', '127.0.0.1:11434').replace('http://', '').rstrip('/')
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_lock = threading.Lock()          # one generation at a time: 6 GB VRAM
STATE = dict(selected=os.environ.get('QH_MODEL', ''), test=None, testing=False)


class OllamaError(RuntimeError):
    pass


def call(path, payload=None, timeout=None):
    req = urllib.request.Request(HOST + '/api/' + path, data=None if payload is None else json.dumps(payload).encode(),
                                 headers={'Content-Type': 'application/json'})
    try:
        with _opener.open(req, timeout=timeout or (300 if payload else 4)) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf8', 'replace')[:300]
        raise OllamaError(f'Ollama HTTP {e.code} on /api/{path}: {body}')
    except urllib.error.URLError as e:
        raise OllamaError(f'Cannot reach Ollama at {HOST}: {e.reason}. Start Ollama (RUN.bat starts D:\\AI\\Ollama\\App\\ollama.exe).')
    except TimeoutError:
        raise OllamaError(f'Ollama at {HOST} did not answer /api/{path} in time.')


def models():
    return [m['name'] for m in call('tags').get('models', [])]


def pick_model(names):
    """Prefer an explicitly selected installed model, then Qwen chat models, then any non-embedding model."""
    sel = STATE.get('selected')
    if sel and sel in names:
        return sel
    chat = [n for n in names if 'embed' not in n.lower()]
    qwen = [n for n in chat if 'qwen' in n.lower()]
    return (qwen or chat or [''])[0]


def gpu():
    try:
        out = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.used,memory.total,utilization.gpu,driver_version',
                              '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=6)
        if out.returncode == 0 and out.stdout.strip():
            name, used, total, util, drv = [x.strip() for x in out.stdout.strip().splitlines()[0].split(',')]
            return dict(available=True, name=name, used_mib=int(float(used)), total_mib=int(float(total)), util=int(float(util)), driver=drv)
        return dict(available=False, error=(out.stderr or 'nvidia-smi returned no data').strip()[:200])
    except FileNotFoundError:
        return dict(available=False, error='nvidia-smi not found')
    except Exception as e:
        return dict(available=False, error=str(e)[:200])


def loaded():
    out = []
    for m in call('ps').get('models', []):
        size, vram = m.get('size', 0) or 0, m.get('size_vram', 0) or 0
        out.append(dict(name=m['name'], size_mib=round(size / 1048576), vram_mib=round(vram / 1048576),
                        gpu_percent=round(100 * vram / size) if size else 0, context=m.get('context_length'), expires=m.get('expires_at')))
    return out


def status():
    res = dict(host=HOST, connected=False, version='', models=[], model='', loaded=[], error='', test=STATE['test'], testing=STATE['testing'])
    try:
        res['version'] = call('version').get('version', '')
        res['models'] = models()
        res['connected'] = True
        res['model'] = pick_model(res['models'])
        res['loaded'] = loaded()
        if not res['model']:
            res['error'] = 'Ollama is running but no chat model is installed under OLLAMA_MODELS.'
    except OllamaError as e:
        res['error'] = str(e)
    t = STATE['test']
    res['ready'] = bool(res['connected'] and t and t.get('ok') and t.get('model') == res['model'])
    res['gpu'] = gpu()
    return res


def test_inference(model=None):
    """Run a real generation and record latency, throughput and GPU placement."""
    STATE['testing'] = True
    try:
        model = model or pick_model(models())
        if not model:
            raise OllamaError('No installed chat model found.')
        t0 = time.time()
        with _lock:
            r = call('generate', dict(model=model, prompt='Answer with one word: what is the capital of France?', stream=False,
                                      options=dict(num_predict=12, temperature=0, num_ctx=4096)), timeout=240)
        ms = round((time.time() - t0) * 1000)
        ps = [m for m in loaded() if m['name'] == model]
        ev, ed = r.get('eval_count', 0), r.get('eval_duration', 0) or 1
        STATE['test'] = dict(ok=bool(r.get('response', '').strip()), model=model, response=r.get('response', '').strip()[:80], ms=ms,
                             load_ms=round(r.get('load_duration', 0) / 1e6), tokens=ev, tps=round(ev / (ed / 1e9), 1),
                             gpu_percent=ps[0]['gpu_percent'] if ps else None, vram_mib=ps[0]['vram_mib'] if ps else None,
                             at=time.strftime('%Y-%m-%d %H:%M:%S'), error='')
    except Exception as e:
        STATE['test'] = dict(ok=False, model=model or '', error=str(e)[:300], at=time.strftime('%Y-%m-%d %H:%M:%S'))
    finally:
        STATE['testing'] = False
    return STATE['test']


def generate_json(prompt, model=None, num_predict=1100, temperature=0.3, timeout=300, schema=None):
    model = job_model.get() or model or pick_model(models())
    if not model:
        raise OllamaError('No installed chat model found.')
    with _lock:
        r = call('generate', dict(model=model, prompt=prompt, format=schema or 'json', stream=False,
                                  options=dict(num_ctx=4096, temperature=temperature, num_predict=num_predict, repeat_penalty=1.12)), timeout=timeout)
    txt = r.get('response', '')
    try:
        data = json.loads(txt)
    except json.JSONDecodeError:
        m = re.search(r'\{.*\}', txt, re.S)
        if not m:
            raise OllamaError('Model returned non-JSON output.')
        data = json.loads(m[0])
    return data, dict(model=model, eval_count=r.get('eval_count', 0), ms=round(r.get('total_duration', 0) / 1e6))
