# DevOps, SRE and cloud interview bank and rubric

Generalised question bank for DevOps, site reliability, platform and cloud engineering
roles. Match the cloud and tools named in the JD. Levels: J = junior (0–2 years),
M = mid (2–5), S = senior (5+). Behavioural questions are in `behavioral.md`.

## Contents

1. Typical loop
2. Question bank by topic
3. Practical tasks
4. Scoring rubric

## 1. Typical loop

Recruiter screen → Linux and networking fundamentals → scripting or coding round →
hands-on troubleshooting or infrastructure task → system design or incident scenario
(M/S) → behavioural, often with an on-call and incident focus.

## 2. Question bank by topic

**Linux and operating systems**
- (J) Processes vs threads; signals; `top`, `ps`, `df`, `du`, `lsof`, `ss`.
- (M) A server is slow: walk through CPU, memory, disk I/O and network checks.
- (M) File permissions, systemd units, log locations, `journalctl`.

**Networking**
- (J) TCP vs UDP; the three-way handshake; common ports.
- (J/M) DNS resolution end to end; TTLs; debugging with `dig`.
- (M) Load balancers (L4 vs L7), TLS termination, reverse proxies.
- (M) Subnets, CIDR, routing tables, NAT, security groups vs network ACLs.

**Containers and orchestration**
- (J) Images vs containers; Dockerfile best practices (small base images, layer caching, non-root user).
- (M) Kubernetes objects: Pod, Deployment, Service, Ingress, ConfigMap, Secret.
- (M) Liveness vs readiness probes; resource requests and limits; why a pod is in CrashLoopBackOff.
- (S) Autoscaling (HPA, cluster autoscaler); rollout strategies (rolling, blue-green, canary).

**Infrastructure as code and configuration**
- (M) Terraform: state, locking, modules, plan vs apply, drift.
- (M) Managing secrets (vaults, cloud secret managers); never in git.
- (S) Structuring IaC for many environments and teams.

**CI/CD**
- (J/M) Design a pipeline: build, test, scan, deploy; artefact versioning.
- (M) Rollbacks and feature flags; deployment safety checks.
- (S) Supply-chain security: dependency pinning, image signing, least-privilege CI tokens.

**Cloud (AWS, Azure or GCP: match the JD)**
- (J/M) Compute, storage and database services; IAM roles and least privilege.
- (M) High availability across zones; backups and disaster recovery (RPO, RTO).
- (S) Cost optimisation: right-sizing, reserved or spot capacity, storage tiers.

**Observability and reliability**
- (M) Metrics, logs and traces; RED and USE methods.
- (M) SLIs, SLOs and error budgets; alerting on symptoms, not causes.
- (S) Running an incident: roles, communication, mitigation first, blameless postmortem.

**Scripting**
- (J/M) Bash or Python: parse a log file and report the top 10 error sources.
- (M) Write an idempotent script with error handling and retries.

**System design and scenarios (M/S)**
- Design a CI/CD platform for 50 microservices.
- Design logging and monitoring for a Kubernetes platform.
- Migrate a monolith on VMs to containers with zero downtime.
- Scenario: production latency doubled after a deploy. Walk through the response.

## 3. Practical tasks

- Containerise a small app and write a Kubernetes manifest with probes and limits.
- Write Terraform for a network and a service, with remote state.
- Debug a broken pipeline or a failing deployment from its logs.

## 4. Scoring rubric

Score 1–4 per dimension (1 weak, 2 developing, 3 solid, 4 strong).

| Dimension | What "3 – solid" looks like |
|---|---|
| Fundamentals | Correct on Linux, networking and containers, with real commands |
| Troubleshooting | Systematic: forms hypotheses, checks the cheapest signal first, confirms the fix |
| Automation | Idempotent, versioned, reviewable infrastructure and scripts |
| Reliability thinking | Talks about SLOs, rollbacks, blast radius and failure modes |
| Security | Least privilege, secrets handling, patching and supply chain |
| Communication | Clear during incidents; explains trade-offs |

Interview-ready: average 3.0 or more, with no dimension below 2.
