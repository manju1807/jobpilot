# Backend interview bank and rubric

Generalised question bank for backend, API and platform engineering roles. Choose the
language and stack the JD names. Levels: J = junior (0–2 years), M = mid (2–5),
S = senior (5+). Behavioural questions are in `behavioral.md`.

## Contents

1. Typical loop
2. Question bank by topic
3. Coding round patterns
4. Scoring rubric

## 1. Typical loop

Recruiter screen → online coding test or live coding (data structures and algorithms) →
language and backend fundamentals → system design (M/S) → behavioural or hiring manager
round. Indian product companies and MNCs often run 2 coding rounds before design.

## 2. Question bank by topic

**Language fundamentals (match the JD: Java, Python, Go, Node.js, C#, ...)**
- (J) Value vs reference semantics; mutability; how the language manages memory.
- (M) Concurrency model: threads, async/await, goroutines, the event loop; race conditions and how to prevent them.
- (M) Exceptions vs error values; designing error handling for an API.
- (S) Profiling CPU and memory; garbage-collection pauses; connection-pool tuning.

**APIs and web**
- (J) HTTP methods, status codes, idempotency; REST resource design.
- (M) Pagination (offset vs cursor), filtering, versioning, rate limiting.
- (M) Authentication vs authorisation; sessions vs JWT; OAuth 2.0 flows at a high level.
- (M/S) REST vs gRPC vs GraphQL: when to use which.

**Databases**
- (J) SQL joins, GROUP BY, indexes; write a query for "top N per group".
- (M) How a B-tree index works; composite index column order; reading an EXPLAIN plan.
- (M) Transactions, isolation levels, and anomalies (dirty read, lost update, phantom).
- (M) N+1 queries and how to fix them in an ORM.
- (S) SQL vs NoSQL trade-offs; sharding, replication, read replicas, consistency.
- (S) Zero-downtime schema migrations.

**Caching and messaging**
- (M) Cache-aside vs write-through; TTLs; cache invalidation and stampedes.
- (M) Message queues and streams (RabbitMQ, Kafka, SQS): at-least-once delivery, idempotent consumers, ordering, dead-letter queues.

**Reliability and operations**
- (M) Logging, metrics and tracing; what to alert on.
- (M) Timeouts, retries with backoff and jitter, circuit breakers.
- (S) Designing for failure: graceful degradation, bulkheads, SLOs and error budgets.

**Security**
- (M) SQL injection, SSRF, insecure deserialisation; input validation at boundaries.
- (M) Storing passwords (hashing with a slow algorithm, salts); secrets management.

**System design (M/S)**
- Design a URL shortener (IDs, storage, caching, analytics).
- Design a rate limiter (token bucket vs sliding window; distributed counters).
- Design a notification service (fan-out, retries, user preferences).
- Design a job queue or scheduler (at-least-once, visibility timeouts, priorities).
- Design a payment or order service (idempotency keys, sagas, consistency).

Expected design structure: clarify requirements and scale → API → data model → high-level
components → deep dive on the hardest part → bottlenecks, failure modes and trade-offs.

## 3. Coding round patterns

Arrays and hashing, two pointers, sliding window, stacks and queues, binary search,
trees and graphs (BFS, DFS), heaps, intervals, and simple dynamic programming. Practise
stating complexity, testing edge cases (empty, one item, duplicates, large input) and
writing clean code under time pressure.

## 4. Scoring rubric

Score 1–4 per dimension (1 weak, 2 developing, 3 solid, 4 strong).

| Dimension | What "3 – solid" looks like |
|---|---|
| Problem solving | Clarifies, proposes a working approach, improves it, states complexity |
| Code correctness | Runs on normal and edge cases; tests are walked through |
| Code quality | Clear names, small functions, explicit error handling |
| Backend fundamentals | Correct on HTTP, databases, concurrency and caching, with examples |
| System design (M/S) | Covers requirements, data model, scaling, consistency and failure modes; justifies trade-offs |
| Operational maturity | Mentions observability, timeouts, retries, security and migrations unprompted |
| Communication | Thinks aloud, takes hints, explains trade-offs |

Interview-ready: average 3.0 or more, with no dimension below 2.
