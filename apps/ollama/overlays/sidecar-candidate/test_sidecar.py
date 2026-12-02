#!/usr/bin/env python3
"""Simulate pod network namespace with a loopback-only disposable mock."""
import http.client
import os
import pathlib
import subprocess
import tempfile
import time
import uuid

ROOT = pathlib.Path(__file__).resolve().parent
IMAGE = 'ghcr.io/agogos-llc/ollama-auth-proxy@sha256:ccc75f132aa2ae63ad35ef019336067a6bdc8137e087f9ee84e576bcd605d1ae'
TOKEN = 'a1' * 32

def run(*args):
    return subprocess.run(['docker', *args], check=True, capture_output=True, text=True).stdout.strip()

def request(port, path, token=None):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
    c.request('GET', path, headers={'Authorization': 'Bearer ' + token} if token else {})
    r = c.getresponse(); data = r.read(); c.close(); return r.status, data

def main():
    suffix = uuid.uuid4().hex[:10]; net = 'sidecar-test-' + suffix
    proxy, mock = net + '-proxy', net + '-mock'
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp); os.chmod(root, 0o755)
        for d in ('config', 'credentials', 'runtime'): (root / d).mkdir(mode=0o755)
        os.chmod(root / 'runtime', 0o777)
        for f in ('nginx.conf', 'start.sh'): (root / 'config' / f).write_text((ROOT / f).read_text())
        (root / 'credentials/codex').write_text(TOKEN)
        (root / 'credentials/mantu').write_text('b2' * 32)
        mounts = []
        for d in ('config', 'credentials', 'runtime'): mounts += ['-v', str(root / d) + ':/' + d + (':ro' if d != 'runtime' else '')]
        try:
            run('network', 'create', net)
            run('run', '-d', '--name', proxy, '--network', net, '--read-only', '--user', '101:101', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '-p', '127.0.0.1::8080', *mounts, IMAGE, '/bin/sh', '/config/start.sh')
            port = int(run('port', proxy, '8080/tcp').rsplit(':', 1)[1])
            js = "require('http').createServer((q,r)=>{r.write('first');setTimeout(()=>r.end('second'),1500)}).listen(11434,'127.0.0.1')"
            run('run', '-d', '--name', mock, '--network', 'container:' + proxy, 'node:22-bookworm-slim', 'node', '-e', js)
            for _ in range(40):
                try:
                    if request(port, '/v1/models', TOKEN)[0] == 200: break
                except OSError: pass
                time.sleep(.2)
            else: raise AssertionError('mock or proxy unavailable')
            assert request(port, '/v1/models')[0] == 403
            assert request(port, '/api/pull', TOKEN)[0] == 403
            assert request(port, '/unknown', TOKEN)[0] == 403
            assert request(port, '/v1/models', 'b2' * 32)[0] == 403
            c = http.client.HTTPConnection('127.0.0.1', port, timeout=5); c.request('GET','/v1/models',headers={'Authorization':'Bearer '+TOKEN}); r=c.getresponse(); start=time.monotonic(); assert r.read(5)==b'first'; assert time.monotonic()-start < 1; assert r.read()==b'second'; assert time.monotonic()-start > 1; c.close()
            run('exec', mock, 'node', '-e', "require('http').get('http://127.0.0.1:11434',r=>{if(r.statusCode!==200)process.exit(1)}).on('error',()=>process.exit(2))")
            ip = run('inspect', '-f', '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}', proxy)
            check = "require('net').connect(11434,process.argv[1]).on('connect',()=>process.exit(1)).on('error',()=>process.exit(0));setTimeout(()=>process.exit(2),3000)"
            run('run','--rm','--network',net,'node:22-bookworm-slim','node','-e',check,ip)
            run('rm','-f',mock); assert request(port, '/v1/models', TOKEN)[0] == 502
            print('PASS: shared loopback backend, external network isolation, auth, route denial, streaming and upstream failure')
        finally:
            subprocess.run(['docker','rm','-f',mock,proxy], capture_output=True)
            subprocess.run(['docker','network','rm',net], capture_output=True)

if __name__ == '__main__': main()