# M1.2-R Infrastructure Remediation — owner review

> Historical checkpoint: local implementation has since resumed. See
> `../M1.2-R.md` for the current status, revised gates and rollout procedure.
> The deletion patch below is historical only. The preferred unactivated patch
> is `preserve-certificate.patch.yaml`; use it on a containment-only baseline,
> not alongside the final proxy ingress patch. The owner reports the Certificate
> is owned by this Ingress, so deleting it risks certificate garbage collection.
> Before any approved sync, verify `ollama-contained-disabled` does not exist,
> and confirm public denial and certificate continuity afterwards. The Secret
> reportedly lacks owner references; this does not guarantee renewal continuity.

## Status: BLOCKED / production remains NO-GO

This directory is deliberately **not** referenced by the production kustomization.
It does not change the deployed ingress. The proxy, credential provisioning,
authorization tests, and final ingress and NetworkPolicy changes have not been
implemented or qualified. Do not treat this directory as a complete remediation.

Baseline: `d2afc6aa9780770d76f59355a8175f5942960bdd`; working tree clean at
inspection. The remote `refs/heads/main` resolved to the same revision at
inspection; this establishes repository equality, not equality to live cluster
state or to separately uploaded manifests. No separately uploaded manifests
were available. `ollama-infra` targets `HEAD` and the production overlay with
automated sync, pruning and self-healing enabled.

## Containment candidate — owner authorization required

After reviewing all live ingress resources and the impact on existing clients,
an authorized operator can add the following to the production kustomization,
commit and push through the normal reviewed GitOps process:

```yaml
patches:
  - path: containment/disable-ingress.patch.yaml
```

Render and review before approval. ArgoCD pruning must be enabled and actually
functioning for the formerly managed ingress to be removed. Verify its deletion
and public inaccessibility, and inspect for other ingresses or routes to the
service. Until verified, exposure persists. A manual ingress deletion alone is
not durable: self-healing can recreate it. This candidate leaves the service,
deployment, PVC, bootstrap script, and NetworkPolicy unchanged; it is not a
substitute for CNI enforcement or a review of alternate public routes.

## Findings and qualification gates

* VERIFIED: checked-in ingress routes the hostname directly to Ollama; its
  manifest has no `spec.tls`, despite the stated live TLS certificate. The
  issuer annotation is `letsencrypt-prod`. Live TLS and certificate ownership
  must be checked before designing the final ingress.
* VERIFIED: the checked-in policy permits same-namespace `role: qe-runner` and
  all pods in the `ingress-nginx` namespace to reach port 11434. Kubernetes
  NetworkPolicies are additive; repository search found no other checked-in
  policy explicitly in `qe-infra`, but live policies and other enforcement
  mechanisms remain unknown. CNI enforcement is BLOCKED pending operator proof.
* VERIFIED: other applications use External Secrets and `platform-secrets`;
  availability, backend and access controls for this namespace are unverified.
  Do not assume it can provision Ollama credentials without owner review.
* BLOCKED: actual Codex and Mantu request paths, methods, query strings,
  response streaming and compatibility; no consumer implementation was found
  in this repository. Do not enable `/api/chat` without evidence.
* BLOCKED: ingress-controller pod labels and whether traffic preserves pod
  identity for policy enforcement. Verify before selecting proxy ingress peers.
* NOT TESTED: live infrastructure, production credentials, and all proxy
  authentication, authorization, streaming and failure behavior.

## Required staged implementation and rollback

1. Obtain authorization and contain ingress via the reviewed GitOps change;
   confirm pruning and public denial, including alternate routes.
2. Confirm TLS, CNI, controller selectors, additive policies, actual client
   requirements, and secret-store support. Design independent, high-entropy
   credentials and secure provisioning/rotation without command-line secrets.
3. Implement and locally qualify a pinned official unprivileged NGINX proxy,
   strict raw-path/method/query allowlist, secret validation, sanitized logging,
   non-root security controls, streaming and bounded bodies. Test using only
   synthetic credentials and a disposable fake upstream.
4. After a separate approved GitOps revision deploy the proxy internally;
   qualify privately before switching ingress. Keep containment active until
   readiness, failure behavior, route and credential tests pass.
5. In separately reviewed stages switch ingress to the proxy, remove direct
   ingress-controller access to Ollama, then verify public denial and approved
   Codex/Mantu requests and trusted QE runners. Verify live policy enforcement.
   Account for automated sync, self-healing, pruning and ordering in each revision.

For rollback, restore the contained GitOps state with the ingress absent; do
not revert to the original public ingress. Confirm ArgoCD reconciliation and
public denial. A direct emergency action may be undone by self-healing unless
the desired Git state is also changed. Private QE runners retain direct Ollama
access and are trusted to use all Ollama APIs; this remains a privileged
boundary, not an authenticated proxy boundary.

## Deliverable status

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Repository baseline and production branch | VERIFIED | Local HEAD and remote main match; live and uploaded manifests unavailable |
| Containment preparation | VERIFIED | Unreferenced ingress deletion patch; local render test required |
| Authentication proxy, authorization, credential provisioning | BLOCKED | Not implemented or tested; consumer and production prerequisites unknown |
| Kubernetes security and NetworkPolicy changes | BLOCKED | No proxy resources; CNI and controller identity unknown |
| Final ingress and complete overlay | BLOCKED | Live TLS identity and staged cutover need qualification |
| Deterministic proxy and schema tests | NOT TESTED | No proxy implementation |
| Staged deployment and fail-closed rollback | VERIFIED | High-level procedure above; execution requires detailed operational review |
| Post-deployment validation | BLOCKED | Commands must be designed against approved implementation and access controls |
| Live qualification | NOT TESTED | No deployment or cluster access performed |