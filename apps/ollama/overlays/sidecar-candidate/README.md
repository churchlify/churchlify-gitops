# M1.2-R sidecar candidate and image qualification

**PRODUCTION NO-GO pending authorization and live qualification.**
Stage B/C pin the owner-supplied current Ollama registry digest. Pull and live
node identity must be verified separately; see the staged runbook.
This overlay uses the published immutable image index and IfNotPresent. It does
not change the ArgoCD source. Do not deploy it directly: its ingress cuts over
public traffic. Use the reviewed three-stage procedure in `../release-stages/`.

## Image evidence and remaining qualification

Exact local image IDs both before and after regression tests:

* linux/amd64 `sha256:f8ae8c64f62e379adf78eedb05f0cd665be56e5340aebe726c612f2f5d42dee3`
* linux/arm64 `sha256:1f5c3ed8164933dc597000420c3cd9611064d2617739de61315d66a7afeb7b98`

These local Docker image IDs are not registry manifest digests. Both passed the full existing
production proxy integration suite; amd64 ran under emulation on arm64 Docker.
`evidence/` contains package inventories and Docker Scout reports. Both scans
reported zero critical and two high. No images were rebuilt. The original
original Dockerfile was recovered at `evidence/Dockerfile.original` and SHA-256
verified as `e133f544c016923cc845a92fcebe522b770dae67ed5460366e6aa1caa610402e`.
`evidence/Dockerfile.reconstructed` is historical. No byte-for-byte
reproducibility is claimed: `apk upgrade` uses mutable package repositories.
The published index and both platform descriptors/attestation descriptors were
independently inspected. Published platform images passed tests and both report
UID/GID 101, nginx 1.31.10 and Scout 0 critical, 2 high. Full release scans and
inventories are in `evidence/`. No owner security approval is implied.

### Residual findings

* **CVE-2026-140044 — FIXED per Alpine 3.24 tracker** at busybox `1.37.0-r32`;
  Scout reports `1.38.0-r9`, which is the Alpine edge branch fix. Alpine lists
  `1.37.0-r32` for 3.24. Owner reported and local inventory corroborates no
  OpenRC package and no BusyBox `httpd` applet, so the affected OpenRC httpd
  service path is absent. Confirm package provenance and seek scanner correction.
  https://security.alpinelinux.org/vuln/CVE-2026-140044
* **CVE-2026-107891 — FIXED per Alpine 3.24 tracker** at musl `1.2.6-r3`;
  Scout reports `1.2.6-r6`, Alpine's edge fix. The issue concerns untrusted regex
  *patterns* passed to musl POSIX `regcomp`, not merely untrusted text. Reviewed
  startup uses a constant grep expression and validated lowercase hex secrets;
  NGINX maps contain fixed patterns with only validated hex interpolated.
  Request headers and paths are regex subjects, not regex patterns. Thus this
  reviewed path does not intentionally compile an externally supplied regex;
  NGINX uses PCRE2 for its configured regexes. This is not a proof of complete
  non-exploitability or a review of every transitive library path.
  https://security.alpinelinux.org/vuln/CVE-2026-107891

Both Scout findings remain visible and **require owner/security review and risk
acceptance** of the tracker discrepancy and provenance. Never mix Alpine edge
repositories with 3.24 merely to match scanner version numbers. Re-scan at
release time; evaluate all new findings. Local pass is not live qualification.

## Isolation and compatibility

Ollama binds `127.0.0.1:11434`; the sidecar alone listens on pod port 8080.
`ollama-service` port 80 targets 8080, and the public ingress uses that service.
Existing standalone proxy resources are absent from this overlay; ArgoCD prune
must remove previously managed standalone proxy resources at the approved
The sidecar NetworkPolicy allows port 8080 from same-namespace QE runner pods
and the selected ingress controller pods; it is not a security control in
the owner-reported unenforced Flannel setup and must be requalified if policy
enforcement is later enabled. Loopback isolation does
not restrict containers in the same pod, host-network/privileged node actors,
or node administrators. Audit other Services, EndpointSlices, ingresses and
host/privileged paths in the live cluster. The rendered manifest does not set
hostNetwork, hostPort or NodePort. QE runners must use the authenticated
service and a separately managed authorized credential and allowed route; there
is no unauthenticated compatibility endpoint. Confirm any future QE use cases
and credential assignment with the owner before granting access.

Health endpoints only test NGINX, not Ollama readiness. NGINX can be Ready
while the backend is unavailable; authorized traffic then fails with 502.
Ollama bootstrap uses local `ollama list` and `ollama serve`; confirm its CLI
honors the loopback `OLLAMA_HOST` in a representative environment. No real
Ollama or GPU test was performed. Secret is mode 0444 within its mounted volume
to allow UID 101 to read it without changing Ollama pod-wide fsGroup; it is
mounted only into the proxy. Kubernetes/host administrators, pod exec access,
and privileged workloads remain trusted. Credential updates require replacing
the pod and therefore interrupt inference: contain public access first.

## Local validation

`python3 test_sidecar.py` ran a disposable Node mock in the proxy network
namespace on loopback, checked access via 8080 and denial of network-peer access
to 11434, route denial, incremental streaming and 502 when backend stopped.
This simulates namespaces; it is not a Kubernetes, GPU, or live CNI test.
Missing/malformed secrets and all other route tests passed against both local
image IDs using the existing standalone test suite and same startup script.
`kubectl kustomize` rendered seven objects; strict kubeconform passed 7/7.
`rendered.diff` compares this candidate with base, not production live state.
The reproducible full regression suite accepts explicit image, platform and
actual sidecar config inputs; for each architecture run:

```sh
python3 apps/ollama/overlays/production/tests/test_proxy.py \
  --image ghcr.io/agogos-llc/ollama-auth-proxy@sha256:ccc75f132aa2ae63ad35ef019336067a6bdc8137e087f9ee84e576bcd605d1ae \
  --platform linux/amd64 --config-dir apps/ollama/overlays/sidecar-candidate
```

Repeat with `linux/arm64`. Both passed against unmodified sidecar NGINX config;
the mock backend is reached using a disposable loopback network helper. Published
manifest identities: amd64 `d28a7d4932afd638b4865b3b1aa2c944cb440c90512153210aa2c4f300ad22d7`,
arm64 `df6b21bf392506e45830672fa2053e4671bcf63a6becb1f7d90c381a34b80ba3`.

## Owner-approved staged procedure — do not execute during preparation

1. Activate durable certificate-preserving containment via a dedicated reviewed
   GitOps revision; verify the disabled service does not exist, public denial,
   TLS certificate ownership and absence of alternate routes. Keep it active.
2. Review and approve residual CVE dispositions and complete build provenance.
3. The owner has published the immutable index; confirm image pull access and
   approved security disposition. This execution did not publish or rebuild it.
4. Provision the existing `ollama-auth-credentials` Secret securely using the
   procedure in production/M1.2-R.md. Do not log or place values in arguments.
5. In a separately approved maintenance window, render a revision based on this
   candidate but keep the containment patch in place and confirm prune of old
   standalone resources. Registry credentials, if required, must be pre-provisioned
   outside Git and supplied as imagePullSecrets by an approved namespace policy.
   ArgoCD auto-sync/self-heal/prune require explicit staged revisions. The
   Deployment uses Recreate: changing its pod template **restarts Ollama and
   causes a temporary inference outage**. Do not delete or recreate the PVC.
6. Verify PVC binding and existing model files and startup without model pulls
   or changes; check GPU scheduling and bootstrap. Stop if unexpected behavior.
7. From an approved different pod, verify connection to pod IP port 11434 fails;
   check all live Services, endpoints, host paths and listeners. Do not use a
   real administrative API. Confirm access to authenticated port 8080.
8. Privately verify synthetic/safe auth and route denial, stream handling and
   backend health; avoid sensitive data in logs or command arguments.
9. Only after isolation and credentials pass, switch ingress from containment to
   `ollama-service:80` in a separate reviewed GitOps revision. Verify TLS and
   unauthenticated rejection; check no alternate ingress bypass.
10. With owner authorization validate Codex, Mantu and future QE consumer
    compatibility. Public access remains NO-GO until all acceptance checks pass.

Rollback to the previously secured **contained** revision. Never restore a
public direct Ollama ingress. Restoring the baseline Deployment or standalone
design may restart Ollama and re-expose its pod IP internally; keep ingress
contained and evaluate internal exposure before doing so. Manual emergency
changes can be reversed by ArgoCD self-heal. No actions in this plan have been
executed against the cluster.