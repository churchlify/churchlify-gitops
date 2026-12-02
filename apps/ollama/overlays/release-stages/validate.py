#!/usr/bin/env python3
"""Verify static stage invariants; registry and live identity require separate checks."""
import copy
import pathlib
import subprocess
import yaml

root = pathlib.Path(__file__).resolve().parent
def render(path):
    out = subprocess.check_output(['kubectl', 'kustomize', str(path)], text=True)
    return {(d['kind'], d['metadata']['name']): d for d in yaml.safe_load_all(out) if d}

prod = render(root.parent / 'production')
a, b, c = (render(root / ('stage-' + stage)) for stage in 'abc')
ing, deploy, pvc, oldproxy = ('Ingress','ollama-ingress'), ('Deployment','ollama'), ('PersistentVolumeClaim','ollama-pvc'), ('Deployment','ollama-auth-proxy')
assert set(prod) == set(a)
assert {k for k in prod if prod[k] != a[k]} == {ing, oldproxy}
zero = copy.deepcopy(prod[oldproxy]); zero['spec']['replicas'] = 0
assert a[oldproxy] == zero and a[deploy] == prod[deploy] and a[pvc] == prod[pvc]
route = lambda d: d[ing]['spec']['rules'][0]['http']['paths'][0]['backend']['service']['name']
assert route(a) == route(b) == 'ollama-contained-disabled' and route(c) == 'ollama-service'
assert set(b) == set(c) and {k for k in b if b[k] != c[k]} == {ing}
assert a[pvc] == b[pvc] == c[pvc]
containers = lambda d: {v['name']:v for v in d[deploy]['spec']['template']['spec']['containers']}
assert containers(b)['ollama-auth-proxy']['image'] == 'ghcr.io/agogos-llc/ollama-auth-proxy@sha256:ccc75f132aa2ae63ad35ef019336067a6bdc8137e087f9ee84e576bcd605d1ae'
image = containers(b)['ollama']['image']
assert image == containers(c)['ollama']['image']
assert image == 'docker.io/ollama/ollama@sha256:1cabd20e1762a7a8444bf4a7110b346d923cd77ab6c97c984434140638c913ec'
assert containers(b)['ollama']['imagePullPolicy'] == containers(c)['ollama']['imagePullPolicy'] == 'IfNotPresent'
old = copy.deepcopy(containers(prod)['ollama']); new = copy.deepcopy(containers(b)['ollama'])
new['image'] = old['image']; new.pop('imagePullPolicy', None)
next(e for e in new['env'] if e['name'] == 'OLLAMA_HOST')['value'] = '0.0.0.0'
assert new == old
assert prod['ConfigMap','ollama-bootstrap'] == b['ConfigMap','ollama-bootstrap'] == c['ConfigMap','ollama-bootstrap']
for field in ('nodeSelector', 'tolerations'):
    assert prod[deploy]['spec']['template']['spec'][field] == b[deploy]['spec']['template']['spec'][field]
policy = b['NetworkPolicy','ollama-allow-qe-only']['spec']['ingress']
assert len(policy) == 1 and policy[0]['ports'] == [{'protocol':'TCP','port':8080}]
assert not any(k[0] == 'Secret' for d in (a,b,c) for k in d)
print('PASS static stage invariants; B/C Ollama image:', image)
print('NOTE: pull, configuration identity and live node access require separate evidence')