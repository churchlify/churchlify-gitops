#!/usr/bin/env python3
"""Disposable Docker integration test; no Kubernetes or real credentials."""
import http.client
import http.server
import argparse
import os
import pathlib
import subprocess
import tempfile
import threading
import time
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]
CODEX, MANTU = 'a1' * 32, 'b2' * 32
calls = []

class Backend(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def handle_request(self):
        calls.append((self.path, self.headers.get('Authorization'), self.headers.get('Proxy-Authorization')))
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{"part":1}\n'); self.wfile.flush()
        time.sleep(2)
        self.wfile.write(b'{"part":2}\n'); self.wfile.flush()
    do_GET = handle_request
    do_POST = handle_request

def docker(*args, **kw):
    return subprocess.run(['docker', *args], check=True, capture_output=True, text=True, **kw).stdout.strip()

def request(port, method, path, token=None, body=None, headers=None):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
    headers = dict(headers or {})
    if token: headers['Authorization'] = 'Bearer ' + token
    conn.request(method, path, body=body, headers=headers)
    r = conn.getresponse(); data = r.read(); conn.close()
    return r.status, data

def main(image, platform, config_dir):
    backend = http.server.ThreadingHTTPServer(('0.0.0.0', 0), Backend)
    threading.Thread(target=backend.serve_forever, daemon=True).start()
    name = 'ollama-auth-test-' + uuid.uuid4().hex[:12]
    helper = name + '-backend'
    with tempfile.TemporaryDirectory() as tmp:
        p = pathlib.Path(tmp); os.chmod(p, 0o755)
        for d in ('config', 'credentials', 'runtime'): (p / d).mkdir(mode=0o777)
        os.chmod(p / 'runtime', 0o777)
        (p / 'config/start.sh').write_text((config_dir / 'start.sh').read_text())
        conf = (config_dir / 'nginx.conf').read_text()
        assert 'proxy_pass http://127.0.0.1:11434;' in conf, 'expected actual sidecar configuration'
        (p / 'config/nginx.conf').write_text(conf)
        for n, v in [('codex', CODEX), ('mantu', MANTU)]: (p / 'credentials' / n).write_text(v)
        volumes = []
        for d in ('config', 'credentials', 'runtime'): volumes += ['-v', str(p / d) + ':/' + d + (':ro' if d != 'runtime' else '')]
        try:
            docker('run', '-d', '--platform', platform, '--name', name, '--read-only', '--user', '101:101', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '-p', '127.0.0.1::8080', *volumes, image, '/bin/sh', '/config/start.sh')
            forward = "const n=require('net');n.createServer(s=>{let u=n.connect(+process.argv[1],'host.docker.internal');s.pipe(u).pipe(s);u.on('error',()=>s.destroy());s.on('error',()=>u.destroy())}).listen(11434,'127.0.0.1')"
            docker('run', '-d', '--name', helper, '--network', 'container:' + name, 'node:22-bookworm-slim', 'node', '-e', forward, str(backend.server_port))
            for _ in range(50):
                probe = subprocess.run(['docker','exec',helper,'node','-e',"require('net').connect(11434,'127.0.0.1').on('connect',()=>process.exit(0)).on('error',()=>process.exit(1))"], capture_output=True)
                if probe.returncode == 0: break
                time.sleep(.1)
            else: raise AssertionError('loopback fixture unavailable')
            port = int(docker('port', name, '8080/tcp').rsplit(':', 1)[1])
            for _ in range(50):
                try:
                    if request(port, 'GET', '/healthz')[0] == 204: break
                except OSError: time.sleep(.1)
            else:
                logs = subprocess.run(['docker', 'logs', name], capture_output=True, text=True)
                diag = subprocess.run(['docker','run','--rm','--platform',platform,'--read-only','--user','101:101',*volumes,image,'/bin/sh','-c','nginx -t -c /config/nginx.conf >/dev/null'], capture_output=True, text=True)
                print(diag.stderr)
                raise AssertionError('proxy did not start: ' + logs.stdout + logs.stderr)
            docker('exec', name, 'nginx', '-t', '-c', '/config/nginx.conf')
            before = len(calls); assert request(port, 'GET', '/healthz')[0] == 204 and len(calls) == before
            for method, path, token in [('GET','/v1/models',None), ('GET','/v1/models','bad'), ('GET','/v1/models',CODEX.upper()), ('POST','/api/generate',CODEX), ('GET','/v1/models',MANTU), ('POST','/api/pull',MANTU), ('GET','/unknown',CODEX), ('POST','/v1/models',CODEX), ('GET','/v1/%6dodels',CODEX), ('GET','/v1%2fmodels',CODEX), ('GET','/v1/./models',CODEX), ('GET','/v1/foo/../models',CODEX), ('GET','/v1/models/',CODEX), ('GET','//v1/models',CODEX), ('GET','/v1/models?',CODEX), ('GET','/v1/models?x=1',CODEX)]:
                before = len(calls); status, _ = request(port, method, path, token)
                assert status == 403 and len(calls) == before, (method, path, status)
            for auth in ['Basic ' + CODEX, 'bearer ' + CODEX, 'Bearer', 'Bearer ' + CODEX + 'x', 'Bearer ' + CODEX + ', Bearer ' + MANTU]:
                before = len(calls); status, data = request(port, 'GET', '/v1/models', headers={'Authorization': auth})
                assert status == 403 and len(calls) == before and CODEX.encode() not in data and MANTU.encode() not in data
            c = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
            c.putrequest('GET', '/v1/models'); c.putheader('Authorization', 'Bearer ' + CODEX); c.putheader('Authorization', 'Bearer ' + CODEX); c.endheaders()
            before = len(calls); r = c.getresponse(); data = r.read(); assert r.status in (400, 403) and len(calls) == before and CODEX.encode() not in data; c.close()
            for method, path, token in [('GET','/v1/models',CODEX), ('POST','/v1/responses',CODEX), ('POST','/v1/chat/completions',CODEX), ('POST','/api/generate',MANTU)]:
                status, data = request(port, method, path, token, body='synthetic prompt', headers={'Proxy-Authorization': 'synthetic-proxy-secret'})
                assert status == 200 and b'part' in data and calls[-1][1:] == (None, None)
            c = http.client.HTTPConnection('127.0.0.1', port, timeout=5); c.request('POST','/api/generate',headers={'Authorization':'Bearer '+MANTU}); r = c.getresponse(); start = time.monotonic(); assert r.read(11) == b'{"part":1}\n'; assert time.monotonic()-start < 1; assert b'part' in r.read(); assert time.monotonic()-start >= 1.5; c.close()
            before = len(calls); status, _ = request(port, 'POST', '/api/generate', MANTU, body=b'x' * (4*1024*1024+1)); assert status == 413 and len(calls) == before
            backend.shutdown(); backend.server_close(); status, data = request(port, 'GET', '/v1/models', CODEX); assert status == 502 and CODEX.encode() not in data and b'synthetic prompt' not in data
            log_result = subprocess.run(['docker', 'logs', name], capture_output=True, text=True, check=True)
            logs = log_result.stdout + log_result.stderr
            assert CODEX not in logs and MANTU not in logs and 'synthetic prompt' not in logs and 'synthetic-proxy-secret' not in logs
            print('PASS: auth, routes, no backend leakage, stripped credentials, streaming, body limit, backend failure, logs, nginx -t')
        finally:
            subprocess.run(['docker','rm','-f',helper,name], capture_output=True)
            backend.shutdown(); backend.server_close()
        for bad in ('missing', 'malformed', 'duplicate'):
            for n, v in [('codex', CODEX), ('mantu', MANTU)]: (p / 'credentials' / n).write_text(v)
            if bad == 'missing': (p / 'credentials/mantu').unlink()
            elif bad == 'malformed': (p / 'credentials/mantu').write_text('bad')
            else: (p / 'credentials/mantu').write_text(CODEX)
            r = subprocess.run(['docker','run','--rm','--platform',platform,'--read-only','--user','101:101',*volumes,image,'/bin/sh','/config/start.sh'], capture_output=True, timeout=15)
            assert r.returncode != 0 and CODEX.encode() not in r.stderr
        print('PASS: missing, malformed and duplicate secret fail closed')

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', required=True, help='exact image reference or digest')
    parser.add_argument('--platform', required=True, choices=['linux/amd64', 'linux/arm64'])
    parser.add_argument('--config-dir', type=pathlib.Path, required=True, help='actual sidecar configuration directory')
    args = parser.parse_args()
    main(args.image, args.platform, args.config_dir.resolve())