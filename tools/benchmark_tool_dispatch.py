"""Loopback HTTP dispatcher benchmark; never calls external providers."""
from __future__ import annotations
import argparse
import ast
import collections
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextvars import copy_context
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import statistics
import subprocess
import threading
import time
from typing import Any, Callable
from urllib.request import ProxyHandler, build_opener

BASE = 'a2b6cc8173c911835fdd383792b66c951714743c'  # pragma: allowlist secret
CANDIDATE = '73a078c80920b6b64f27adf8fa509dabd99fe87f'  # pragma: allowlist secret
ARMS = [('A', 2, 0, False), ('A2', 2, 2, False), ('B', 4, 2, False), ('C', 8, 2, False), ('D', 8, 2, True), ('E', 16, 4, True)]
WORKLOADS = {
    'distributed': [('web_read', str(i), 20) for i in range(16)],
    'host_skew': [('web_read', 'a', 80 if i == 0 else 20) for i in range(8)] + [('web_read', str(i), 20) for i in range(8)],
    'mixed': [('web_search', 'search', 30)] * 4 + [('web_read', str(i % 4), 20) for i in range(12)],
}
Counter = collections.Counter


def load_dispatch(source):
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == '_dispatch_prepared_tools')
    # The extracted production function has these external dependencies.
    # Make them explicit so lint can see the imports and missing dependencies
    # cannot accidentally be satisfied by unrelated benchmark globals.
    scope = {
        "Any": Any,
        "Callable": Callable,
        "Counter": Counter,
        "FIRST_COMPLETED": FIRST_COMPLETED,
        "Future": Future,
        "ThreadPoolExecutor": ThreadPoolExecutor,
        "copy_context": copy_context,
        "wait": wait,
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<dispatcher>', 'exec'), scope)
    return scope[node.name]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(int(self.path.rsplit('/', 1)[-1]) / 1000)
        self.send_response(200)
        self.send_header('Content-Length', '2')
        self.end_headers()
        self.wfile.write(b'ok')

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True


def trial(dispatch, arm, workload, port):
    label, workers, host_cap, search_parallel = arm
    prepared = [dict(name=name, arguments={'id': i, 'key': key, 'delay': delay}, result=None) for i, (name, key, delay) in enumerate(workload)]
    lock = threading.Lock()
    active = peak = peak_host = 0
    hosts = Counter()

    def execute(name, args):
        nonlocal active, peak, peak_host
        key = args['key']
        with lock:
            active += 1
            hosts[key] += 1
            peak = max(peak, active)
            peak_host = max(peak_host, hosts[key])
        try:
            with build_opener(ProxyHandler({})).open(f'http://127.0.0.1:{port}/{args["delay"]}', timeout=3) as response:
                return {'ok': response.read() == b'ok', 'id': args['id']}
        finally:
            with lock:
                active -= 1
                hosts[key] -= 1

    opts = dict(execute_tool=execute, max_parallel=workers, parallel_safe=lambda name, args: name == 'web_read' or search_parallel, should_cancel=None, mark_stop=lambda _: None)
    if host_cap:
        opts.update(parallel_key=lambda name, args: args['key'], max_parallel_per_key=host_cap)
    start = time.monotonic()
    cancelled = dispatch(prepared, **opts)
    elapsed = (time.monotonic() - start) * 1000
    valid = sum(item['result'] == {'ok': True, 'id': i} for i, item in enumerate(prepared))
    if cancelled or valid != len(prepared):
        raise RuntimeError(f'{label} invalid results: {valid}/{len(prepared)}')
    return {'ms': round(elapsed, 3), 'peak': peak, 'peak_host': peak_host, 'valid': valid}


def run(base_source, candidate_source, repeats):
    dispatchers = [load_dispatch(base_source), load_dispatch(candidate_source)]
    rows = []
    with Server(('127.0.0.1', 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for name, workload in WORKLOADS.items():
                for repeat in range(repeats):
                    for offset in range(len(ARMS)):
                        arm = ARMS[(repeat + offset) % len(ARMS)]
                        rows.append({'workload': name, 'arm': arm[0], 'repeat': repeat, **trial(dispatchers[arm[0] != 'A'], arm, workload, server.server_port)})
        finally:
            server.shutdown()
            thread.join()
    summary = []
    for name in WORKLOADS:
        for arm, *_ in ARMS:
            group = [r for r in rows if r['workload'] == name and r['arm'] == arm]
            times = sorted(r['ms'] for r in group)
            summary.append({'workload': name, 'arm': arm, 'n': len(group), 'p50_ms': round(statistics.median(times), 2), 'p95_ms': times[math.ceil(.95 * len(times))-1], 'peak': max(r['peak'] for r in group), 'peak_host': max(r['peak_host'] for r in group), 'valid': sum(r['valid'] for r in group)})
    return {'kind': 'controlled_loopback_dispatch_only', 'base': BASE, 'candidate': CANDIDATE, 'repeats': repeats, 'summary': summary, 'trials': rows}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repeats', type=int, default=5)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--base-source', type=Path)
    p.add_argument('--candidate-source', type=Path)
    a = p.parse_args()
    if not 1 <= a.repeats <= 50:
        p.error('repeats must be 1..50')
    if bool(a.base_source) != bool(a.candidate_source):
        p.error('provide both source paths or neither')

    def source(ref, path):
        return path.read_text(encoding='utf-8') if path else subprocess.check_output(['git', 'show', f'{ref}:src/llm_client.py'], text=True, encoding='utf-8')

    result = run(source(BASE, a.base_source), source(CANDIDATE, a.candidate_source), a.repeats)
    result['source_mode'] = 'provided source files' if a.base_source else 'git show pinned revisions'
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result['summary'], indent=2))


if __name__ == '__main__':
    main()
