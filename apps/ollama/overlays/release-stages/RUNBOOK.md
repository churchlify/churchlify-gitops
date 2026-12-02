# M1.2-R staged release and acceptance runbook

**Do not execute until separately authorized. Production NO-GO.** Stage A/B/C
are local review candidates, not live changes. Confirm owner/security acceptance
of both scanner discrepancies, registry access, maintenance window, RBAC, and
current application state. Keep containment in place until stage B is qualified.
The old production overlay remains in the repository and points to a standalone
proxy; never switch back to it as rollback. Flannel is retained; no policy
enforcement is assumed. Parent `platform-root` manages the application and
ArgoCD automated sync/prune/self-heal are owner-reported: verify actual state.

**Runtime pinning:** owner reports Ollama 0.40.18 on `k8s-gpu-node`, pod
`ollama-7c88659c95-rvpt8`, image `docker.io/ollama/ollama:latest`, pull policy
Always, config-ID prefix `2150ce8563f98`, and registry index
`sha256:1cabd20e1762a7a8444bf4a7110b346d923cd77ab6c97c984434140638c913ec`.
B/C pin that index with IfNotPresent; A retains the original pod template.
Registry AMD64 manifest `4e0d5daa6c5cd91e27011977031466844c5ea4ba2393b35e78068835edec040b`
reports config `2150ce8563f986d3d4bd9f85c4c1b3e75b19389883863b8f13beb4429b14c28e`,
matching the owner-reported prefix. Pull and live node verification remain
separate gates; the static validator does not prove either. Run
`python3 apps/ollama/overlays/release-stages/validate.py` and require exit 0.
Local AMD64 pull was attempted but did not complete during review; the pull
gate is not passed. Retain evidence of a successful digest pull and inspect the
pulled configuration ID against the owner baseline before declaring it passed.

## Preflight (read-only)

Run from the authorized operator terminal in the repository root. Commands
below that access Kubernetes or the public endpoint are **not run locally**.
Set `TEST_POD` to an existing approved diagnostic pod with `nc`, and `NODE` to
the owner-verified GPU node. Do not use a production consumer as a test pod.

```sh
cd /Volumes/Jasper/WebstormProjects/private/app_ops
kubectl config current-context
kubectl -n argocd get application ollama-infra -o yaml
kubectl -n argocd get application platform-root -o yaml
kubectl -n qe-infra get ingress,service,deploy,pvc,networkpolicy -o wide
kubectl -n qe-infra get service ollama-contained-disabled
kubectl -n qe-infra get certificate ollama-tls -o yaml
kubectl -n qe-infra get secret ollama-tls -o jsonpath='{.metadata.name}{"\n"}'
kubectl -n qe-infra get pods -l app=ollama -o wide
kubectl -n qe-infra get pod -l app=ollama -o jsonpath='{range .items[*].status.containerStatuses[*]}{.name}{" "}{.image}{" "}{.imageID}{"\n"}{end}'
kubectl get ingress,service,endpointslice -A -o wide
kubectl get node k8s-gpu-node -o jsonpath='{.status.allocatable.nvidia\.com/gpu}{"\n"}'
```

The disabled service must be NotFound; stop if it exists, and prevent its
creation throughout containment. Audit every ingress, Service, EndpointSlice and
host/privileged path that could bypass the proxy. Baseline model listing below
is read-only but may contain sensitive model names; store evidence securely.

```sh
POD=$(kubectl -n qe-infra get pod -l app=ollama -o jsonpath='{.items[0].metadata.name}')
kubectl -n qe-infra get pvc ollama-pvc -o yaml
kubectl -n qe-infra get pvc ollama-pvc -o jsonpath='{.metadata.uid}{" "}{.spec.volumeName}{" "}{.status.phase}{"\n"}'
kubectl -n qe-infra exec "$POD" -c ollama -- ollama list
kubectl -n qe-infra logs "$POD" -c ollama --tail=100
```

Check logs for sensitive content before saving. Existing bootstrap can pull a
missing configured model at startup; verify it is already present before the
maintenance restart. Do not manually install/remove models.

Owner-supplied baseline: PVC `ollama-pvc` bound to PV
`pvc-3b0a324b-7285-4fd2-b32f-d8f516b6a9c8`, Longhorn, 50Gi, RWO. Compare live
PVC UID and binding before and after. All six owner-reported model name/ID
pairs must be preserved after Stage B (IDs shown are prefixes):

| Model | ID |
|---|---|
| qwen3:14b | bdbd181c33f2 |
| qwen3:8b | 500a1f067a9f |
| qwen2.5-coder:14b | 9ec8897f747e |
| codellama:latest | 8fdf8f752f6e |
| llama3.2:latest | a80c4f17acd5 |
| llama3:latest | 365c0bd3c000 |

Stop if any pair or PVC binding differs. These baseline facts were not observed
independently during local preparation.

## Registry access

An operator with approved local registry access can verify the published digest:

```sh
docker buildx imagetools inspect ghcr.io/agogos-llc/ollama-auth-proxy@sha256:ccc75f132aa2ae63ad35ef019336067a6bdc8137e087f9ee84e576bcd605d1ae
docker pull --platform linux/amd64 ghcr.io/agogos-llc/ollama-auth-proxy@sha256:ccc75f132aa2ae63ad35ef019336067a6bdc8137e087f9ee84e576bcd605d1ae
```

Operator Docker access does not prove kubelet pull access. Verify the registry's
visibility and node-side pull credential policy with the cluster owner. If
private, pre-provision an approved `kubernetes.io/dockerconfigjson` Secret
outside Git, attach its **name** to the intended workload service account or
the sidecar pod spec in a separately reviewed revision, and test node access.
Do not print or embed registry credentials. The candidate has no imagePullSecret.

## Stage A — contain

Each stage is a distinct Git revision; source changes must be reviewed and
authorized. The following edits the checked-in parent-managed Application file;
it does not synchronize anything by itself. Do not manually patch the live
Application, which parent self-heal may revert. The exact file is
`/Volumes/Jasper/WebstormProjects/private/app_ops/platform/argocd/ollama-infra/ollama.yaml`.

```sh
kubectl kustomize apps/ollama/overlays/release-stages/stage-a > /tmp/ollama-stage-a.yaml
kubectl diff -f /tmp/ollama-stage-a.yaml  # read-only; exit 1 means differences
python3 -c "from pathlib import Path; p=Path('platform/argocd/ollama-infra/ollama.yaml'); s=p.read_text(); old='path: apps/ollama/overlays/production'; new='path: apps/ollama/overlays/release-stages/stage-a'; assert old in s; p.write_text(s.replace(old,new,1))"
git diff -- platform/argocd/ollama-infra/ollama.yaml
```

After owner review, separately approved commit/push allows automated sync. Do
not proceed until parent and child report the expected revision and both are
Synced/Healthy. Stage A changes only ingress containment and scales the
standalone proxy Deployment to zero; Ollama's pod template and PVC are unchanged.
Verify parent and child `.status.sync.revision`, `.spec.source.path`, automated
sync/prune/selfHeal and parent reconciliation behavior against the approved Git
revisions; a parent and child may track different commits. Verify zero desired
and zero running/terminating standalone pods before the Secret can be created:

```sh
kubectl -n argocd get application platform-root ollama-infra
kubectl -n argocd get application platform-root ollama-infra -o jsonpath='{range .items[*]}{.metadata.name}{" revision="}{.status.sync.revision}{" sync="}{.status.sync.status}{" health="}{.status.health.status}{" path="}{.spec.source.path}{"\n"}{end}'
kubectl -n qe-infra get deployment ollama-auth-proxy -o jsonpath='desired={.spec.replicas} current={.status.replicas} ready={.status.readyReplicas}{"\n"}'
kubectl -n qe-infra get pods -l app=ollama-auth-proxy -o wide
kubectl -n qe-infra get ingress ollama-ingress -o yaml
kubectl -n qe-infra get service ollama-contained-disabled
curl --silent --show-error --output /dev/null --write-out '%{http_code}\n' https://ollama.biblora.cc/v1/models
```

Expect Service NotFound and non-2xx public response; confirm TLS hostname and
issuer, and test alternate paths without real inference. Deployment desired must
be 0 and the pod list empty, including terminating pods. Stop if an HPA, other
controller or ArgoCD can scale it up. Recheck immediately before provisioning;
only then can the Secret not reactivate this zero-replica Deployment.

## Production credential provisioning (only after A verified)

On a trusted host with terminal recording and shell tracing disabled, approved
encrypted or memory-backed private storage, RBAC and Kubernetes audit rules:

```sh
umask 077
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
openssl rand -hex 32 | tr -d '\n' > "$work/codex"
openssl rand -hex 32 | tr -d '\n' > "$work/mantu"
kubectl -n qe-infra create secret generic ollama-auth-credentials --from-file=codex="$work/codex" --from-file=mantu="$work/mantu"
```

Copy each file to the approved secret manager and authorized consumer using its
secure channel, then remove the workspace. The file paths, not contents, occur
in arguments. `rm` is not guaranteed secure erasure. Never print or retrieve
Secret values into logs or evidence. For tests below, `CODEX_FILE` and
`MANTU_FILE` are protected local files provisioned through that secure channel.
Never use `kubectl get secret -o yaml` for credentials. Updating a Secret does
not update loaded credentials until the entire pod is replaced, restarting
Ollama; contain first and schedule a maintenance window for rotation.

## Stage B — sidecar, public ingress still contained

Do not start this stage until digest pull and configuration identity have been
verified for the actual GPU-node platform and owner approval is recorded.

```sh
kubectl kustomize apps/ollama/overlays/release-stages/stage-b > /tmp/ollama-stage-b.yaml
kubectl diff -f /tmp/ollama-stage-b.yaml
python3 -c "from pathlib import Path; p=Path('platform/argocd/ollama-infra/ollama.yaml'); s=p.read_text(); old='path: apps/ollama/overlays/release-stages/stage-a'; new='path: apps/ollama/overlays/release-stages/stage-b'; assert old in s; p.write_text(s.replace(old,new,1))"
git diff -- platform/argocd/ollama-infra/ollama.yaml
```

Owner review must explicitly approve pruning the standalone proxy Deployment,
Service, ConfigMap and policy, preserve PVC and model data, and verify no other
managed resources would be pruned. The stage-B Deployment template change
**automatically replaces the Ollama pod** under `Recreate`, causing inference
outage. The approved GitOps sync is the controlled restart: do **not** also run
`kubectl rollout restart` or manually delete the pod. If model bootstrap pulls
unexpectedly, stop and investigate; do not remove or install models.

```sh
kubectl -n argocd get application platform-root ollama-infra
kubectl -n qe-infra rollout status deployment/ollama --timeout=10m
kubectl -n qe-infra get pods -l app=ollama -o wide
POD=$(kubectl -n qe-infra get pod -l app=ollama -o jsonpath='{.items[0].metadata.name}')
kubectl -n qe-infra get pvc ollama-pvc -o yaml
kubectl -n qe-infra exec "$POD" -c ollama -- ollama list
kubectl -n qe-infra logs "$POD" -c ollama --tail=100
kubectl -n qe-infra get pod "$POD" -o jsonpath='{.spec.nodeName}{"\n"}{.spec.containers[?(@.name=="ollama")].resources.limits.nvidia\.com/gpu}{"\n"}'
kubectl -n qe-infra get ingress ollama-ingress -o yaml
kubectl -n qe-infra exec "$POD" -c ollama-auth-proxy -- sh -c 'id; test "$(id -u)" = 101 && test -w /runtime && touch /runtime/write-test && rm /runtime/write-test && echo runtime-writable'
```

Confirm bootstrap completion, expected model and PVC, GPU resource allocation,
node GPU health using the operator's approved node monitoring, and containment.
On the GPU node itself, an authorized operator should run `nvidia-smi -L` and
`nvidia-smi` to check actual device health/utilization; allocatable count alone
does not prove the device is usable. Compare PVC UID, volumeName, Bound status
and model inventory with preflight. Inspect all ingress/services/endpoints in
all namespaces, node listeners and port mappings and privileged workloads for
alternate exposure; stop on any unknown path. The port-8080 NetworkPolicy is
intent only without enforcement. Loopback binding is the actual backend barrier.
Pod Ready checks only proxy health, not model readiness. Avoid logging prompts.

## Private isolation and authorization (before C)

Use an approved diagnostic pod in `qe-infra` with `nc` and a trusted operator
terminal. These tests do not issue administrative API requests to Ollama.

```sh
TEST_POD=REPLACE_WITH_APPROVED_EXISTING_DIAGNOSTIC_POD
POD_IP=$(kubectl -n qe-infra get pod "$POD" -o jsonpath='{.status.podIP}')
kubectl -n qe-infra exec "$TEST_POD" -- nc -z -w 3 "$POD_IP" 11434 && echo 'FAIL backend reachable' || echo 'CHECK: connection failed; confirm diagnostic network connectivity separately'
kubectl -n qe-infra exec "$TEST_POD" -- nc -z -w 3 "$POD_IP" 8080
kubectl -n qe-infra exec "$POD" -c ollama -- ollama list
kubectl -n qe-infra port-forward service/ollama-service 18080:80 >/tmp/ollama-port-forward.log 2>&1 &
PF=$!
```

Port-forward is an operator tunnel, not proof of ordinary pod-network access.
The separate `nc` success to 8080 confirms diagnostic network connectivity;
11434 must fail. Independently inspect the node/pod network namespace listener
using approved node tooling: it must be bound only to 127.0.0.1:11434, not `::`
or pod IP. `ollama list` confirms loopback CLI connectivity but not the binding.
Do not rely on NetworkPolicy to establish this boundary.

Set `CODEX_FILE` and `MANTU_FILE` to secure credential files, then run this
Python client: no credential or prompt is placed in an argument or printed.
The denied paths below are unknown routes, not real Ollama admin endpoints.

```sh
export CODEX_FILE MANTU_FILE
python3 - <<'PY'
import http.client, os, pathlib
def call(path, key=None, method='GET'):
    c = http.client.HTTPConnection('127.0.0.1', 18080, timeout=10)
    headers = {} if key is None else {'Authorization': 'Bearer ' + pathlib.Path(os.environ[key]).read_text()}
    c.request(method, path, headers=headers)
    r = c.getresponse(); r.read(); status = r.status; c.close(); return status
assert call('/v1/models') == 403
assert call('/v1/models', 'CODEX_FILE') == 200
assert call('/v1/models', 'MANTU_FILE') == 403
assert call('/not-an-api', 'CODEX_FILE') == 403
assert call('/v1/models?unexpected=1', 'CODEX_FILE') == 403
print('PASS private discovery authentication and route denial')
PY
```

Before Stage C, execute the owner-authorized synthetic inference fixture below.
It sends short fixed synthetic prompts, checks status and actual streaming bytes,
and never prints prompts, responses, credentials or error bodies. Set `MODEL` to
the already-installed owner-approved model name, not a secret; ensure recording
and tracing are disabled. Keep the port-forward alive. It does not invoke any
administrative Ollama endpoint.

```sh
export CODEX_FILE MANTU_FILE MODEL
python3 - <<'PY'
import http.client, json, os, pathlib
codex = pathlib.Path(os.environ['CODEX_FILE']).read_text()
mantu = pathlib.Path(os.environ['MANTU_FILE']).read_text()
model = os.environ['MODEL']
def call(path, token, payload, stream=False):
    c = http.client.HTTPConnection('127.0.0.1', 18080, timeout=300)
    h = {'Content-Type': 'application/json'}
    if token is not None: h['Authorization'] = 'Bearer ' + token
    c.request('POST', path, body=json.dumps(payload), headers=h)
    r = c.getresponse(); status = r.status
    if stream and status == 200:
        chunks = 0
        while r.read(1): chunks += 1
        assert chunks > 0, 'empty streaming response'
    else: r.read()
    c.close(); return status
responses = {'model': model, 'input': 'Reply OK.', 'stream': False}
chat = {'model': model, 'messages': [{'role': 'user', 'content': 'Reply OK.'}], 'stream': False}
generate = {'model': model, 'prompt': 'Reply OK.', 'stream': False}
assert call('/v1/responses', codex, responses) == 200
assert call('/v1/chat/completions', codex, chat) == 200
assert call('/api/generate', mantu, generate) == 200
assert call('/api/generate', mantu, dict(generate, stream=True), stream=True) == 200
assert call('/api/generate', None, generate) == 403
assert call('/api/generate', 'invalid-synthetic-token', generate) == 403
assert call('/api/generate', codex, generate) == 403
assert call('/v1/chat/completions', mantu, chat) == 403
print('PASS private inference, streaming bytes, missing/invalid and cross-consumer denial')
PY
kill "$PF"
```

Streaming check demonstrates streamed bytes, not a latency bound. A failure
blocks Stage C; do not weaken the allowlist to force compatibility. Validate
administrative denial only against the disposable mock, not real Ollama.

## Stage C — public cutover

Only after A/B checks and private isolation succeed, authorize another revision:

```sh
kubectl kustomize apps/ollama/overlays/release-stages/stage-c > /tmp/ollama-stage-c.yaml
kubectl diff -f /tmp/ollama-stage-c.yaml
python3 -c "from pathlib import Path; p=Path('platform/argocd/ollama-infra/ollama.yaml'); s=p.read_text(); old='path: apps/ollama/overlays/release-stages/stage-b'; new='path: apps/ollama/overlays/release-stages/stage-c'; assert old in s; p.write_text(s.replace(old,new,1))"
git diff -- platform/argocd/ollama-infra/ollama.yaml
```

Review that B→C changes **only** the ingress backend. After approved GitOps
reconciliation, verify the live Ingress, controller configuration, TLS chain,
hostname and an unauthenticated request:

```sh
kubectl -n argocd get application platform-root ollama-infra
kubectl -n qe-infra get ingress ollama-ingress -o yaml
openssl s_client -connect ollama.biblora.cc:443 -servername ollama.biblora.cc -verify_hostname ollama.biblora.cc -verify_return_error </dev/null 2>/dev/null | openssl x509 -noout -subject -issuer -dates
curl --silent --show-error --output /dev/null --write-out '%{http_code}\n' https://ollama.biblora.cc/v1/models
```

Expect 403 for unauthenticated discovery. Run owner-approved Codex and Mantu
client compatibility tests with credentials delivered through their secure
configuration mechanisms, not arguments; the exact commands depend on the
actual installed clients and are **not specified or qualified in this repo**.
Record only pass/fail, latency and sanitized error codes; do not capture token,
prompts, model output, or request bodies. Verify approved streaming and QE runner
compatibility. No commercial primary-agent acceptance test without authorization.

## Fail-closed rollback

Preferred rollback is a new reviewed GitOps revision switching the Application
path from stage C back to stage B, retaining the sidecar and routing public
traffic to the nonexistent Service:

```sh
python3 -c "from pathlib import Path; p=Path('platform/argocd/ollama-infra/ollama.yaml'); s=p.read_text(); old='path: apps/ollama/overlays/release-stages/stage-c'; new='path: apps/ollama/overlays/release-stages/stage-b'; assert old in s; p.write_text(s.replace(old,new,1))"
git diff -- platform/argocd/ollama-infra/ollama.yaml
```

After approved reconciliation verify Ingress backend and public denial. If
rolling back the sidecar itself, **retain a contained ingress** in the target
revision and assess restored internal exposure: stage A restores the old
Ollama configuration and may restart it, while its public ingress is contained.
Stage A also keeps the rejected standalone proxy desired replicas at zero; verify
zero desired, zero running/terminating pods after reconciliation before any Secret
is present. Stage A returns Ollama to its old `latest` image reference, so an
owner must assess the unpinned rollback and internal exposure in advance.
Never restore the old unauthenticated public route, delete the PVC, or assume a
manual hotfix survives self-heal. If emergency containment is needed, coordinate
with the GitOps owner immediately and verify effective state throughout.

## Acceptance checklist

- [ ] Owner/security disposition and registry access verified.
- [ ] Stage A public denial and TLS continuity verified; no alternate route.
- [ ] Stage A standalone desired replicas zero and no running/terminating pods.
- [ ] Exact running Ollama digest independently verified, pinned in B/C, pulled
      successfully on the GPU node and confirmed not to be an upgrade.
- [ ] Stage B reconciled, standalone resources pruned, PVC/model/GPU preserved.
- [ ] Cross-pod 11434 denied, same-pod loopback works, proxy 8080 reachable.
- [ ] Private missing/invalid/cross-consumer authentication denied; approved
      routes and streaming qualified without sensitive evidence.
- [ ] Stage C TLS and public denial validated; Codex and Mantu compatible.
- [ ] Parent/child ArgoCD revision, sync and health verified; owner declares GO.