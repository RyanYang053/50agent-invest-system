# Atlas 0.11.0 — Developer acceptance and evidence integrity

Base: merged 0.10 PR #9, commit `aebd059ed41fb182105bb46eaad6794796bb9c7f`.

This release is developer QA and additional controls, not independent L6 certification. All research outputs remain non-executable. No model API or external paper/live order was submitted. No private account data or credentials are committed.

## Actual executed acceptance

- 0.10 local regression: 503 passed, 3 skipped, 3 subtests passed. PR #9 remote CI: all six jobs succeeded (Python 3.11/3.12/3.13, optional warehouse and risk integrations, isolated Docker quant smoke).
- 0.11 local regression: 578 passed, 3 skipped, 3 subtests passed, including 75 new tests. Coverage run with branch measurement: 3,756 statements, 537 missed, 2,114 branch opportunities, 497 partially covered; combined coverage 79% at the measured checkpoint. Test count and coverage are not financial quality scores. Local missing libraries: DuckDB, Qdrant client, skfolio, Docling, Qlib, RD-Agent, Inspect AI, sentence-transformers. Docker and new network namespace not available in this local runtime. Remote CI for 0.11 required before merge.
- Explicit engineering route checks for all 50 roles: 29 public roles run through a spy/mocked model transport, fixed role-specific instructions and no private input; 21 local roles execute meaningful input fixtures, including intentional refusal for tax/authorization and insufficient forecast evidence. No genuine role competency certification.
- Nine developer-visible historical cutoff cases on six manually normalized reported revenue facts from three issuers (Apple, Microsoft, NVIDIA, FY2025 and FY2026). They were checked against SEC original 10-Ks and filing detail pages. Availability is conservatively approximated by 05:00 UTC on the day following the SEC filing date. Actual reported revenue and growth passed parser/snapshot and retrieval smoke checks. These are not full downloaded SEC JSONs, historical feed capture, raw filing table parsing, independent questions or a gold holdout. Source links and numbers are in `src/atlas_pro/public_filing_smoke.json`.
- 500 generated retrieval boundary cases across 100 fictional entities and 300 documents. Public/private/future documents intentionally share the same lexical content. Recall@10, MRR and nDCG = 1.0, 0 boundary violations on this deliberately simple synthetic set. No semantic entailment score, no independent RAG certification.
- New trial registry: eight regression tests exercise completed and failed attempts, overlap/reordering refusal, process restart, invalid result, tampering and approval. Uses `review_experiment` to recompute result statistics. The registry is available as an operator-side Python API; external engines must be integrated with it, not bypass it. No autonomous external RD-Agent execution performed.
- Actual scikit-learn Ridge and histogram gradient boosting synthetic panel training: five time-separated folds and 400 predictions per model. No real-market strategy performance measured. The normal evidence/router demo and offline synthetic limit-order replay ran successfully (two simulated fills, $9,500.10 fixture cash and $9,999.10 fixture equity). No actual broker orders.
- Real IBKR read-only connector inspection performed in the development conversation: summary, balance, positions and working-order endpoints responded. The returned schemas did not expose explicit account identities or a unified as-of time. This is not an authenticated local Atlas/TWS integration, all-account reconciliation, actual margin what-if or broker order acceptance. No private fields included in this repository.
- Credential readiness check: no configured SEC contact identity, FRED, Alpaca research/paper, Tiingo, OpenAI, DeepSeek, Anthropic or Google credentials in the local environment. No secrets requested or emitted.

## Controls added

1. Benchmark artifact joins: the four role artifacts must be distinct and independently hash-verified. JSON testset `{"cases":[{"id":...,"input":...,"evidence_hash":...,"negative":...}]}` has exactly the signed case IDs and distinct exact inputs. Answer artifact `{"answers":[{"id":...,"output":...}]}` covers each case once. Rubric has a version and five named dimensions. Raw review must contain exactly the signed case rows. Evidence files may be reused if cases genuinely share a primary source; that is not permission to reuse the same question. Import rejects incompatible older reports. The runtime hash change invalidates earlier role certifications. These checks detect exact duplicates and structural mismatches, not paraphrased duplicates, reviewer collusion or factual correctness. Independently adjudicate quality and holdout construction.
2. L6 gates: require integer counts, check claimed evidence years and elapsed full XNYS sessions against the reviewed interval, require actual referenced benchmark/cost/trial/return artifacts, compare role case counts and evaluation period. This is an upper-bound chronology check; an interval with enough sessions is not proof that trading actually took place.
3. RAG: verify returned security identifier, scope and PIT boundary. Recompute document content hashes before returning text. An administrator with full local DB access can still modify both content and stored hash; independent backups/attestation remain needed. Benchmark checks do not demonstrate semantic entailment.
4. A075: require actual label availability <= evaluation cutoff, purge using that time, reject missing evidence time and future signal dates; return insufficient data if no valid fold. Actual provenance still requires qualified sources.
5. Trial registry: bind planned requests, exact split, dataset, policy, attempt/result hashes and timestamps. Reject overlapping stable holdout sample IDs across campaigns and repeated attempts. Keep interrupted trials visible, record failures, do not delete or promote. Use consistent observation IDs (aliases and alternative databases can evade this local check). A local privileged operator can rewrite SQLite; external timestamping and independent trial-completeness audit are still required.

## Reproduction

```bash
python -m pip install -e '.[market_calendar,test,quant,ml]'
python -m pytest -q
python -m atlas_pro.public_acceptance
python -m atlas_pro.quant_train --demo
python -m atlas_pro.paper_replay
python -m atlas_pro.core_service readiness
python -m atlas_pro.core_service catalog --roles 'src/atlas_pro/config/agents.json'
```

`atlas lab public-audit --output /private/new-report.json` writes a new developer-only report; existing files are never overwritten. The CI executes the public and synthetic smoke on all three Python test jobs. For independent validation use `atlas lab l6` with a private trust store, actual signed review artifacts, release/mandate hashes and per-role records. No real reviewer keys are shipped.

## L6 gate evidence status

| Gate | Developer checks completed | Required independent evidence still missing |
|---|---|---|
| G1 data | Six SEC fact samples and cutoff checks | >=10-year authorized PIT universe, delistings, actions, revisions and audited coverage |
| G2 role competence | 50 distinct routes and meaningful fixture inputs, signature/artifact/negative tests | 50 genuinely independent role-specific assessments, >=100 distinct real holdouts per role, actual provider results |
| G3 RAG | 500 generated boundary cases and nine public-fact cases | >=500 independently adjudicated real queries, material claim entailment, representative full filing corpus |
| G4 research | Two synthetic rolling ML learners, DSR/PBO tests, trial ledger and leakage guards | Complete registered trials, licensed PIT data, realistic costs, independent reproducibility and untouched chronological market results |
| G5 risk | Synthetic cross-currency/account risk cases; real connector schema inspected | All-account identity/time and holdings reconciliation, authenticated broker margin what-if, verified exposures |
| G6 operations | Offline fill, deduplication, crash/recovery and kill-switch tests; remote OCI smoke of 0.10 | Dedicated broker paper account, >=60 prospective sessions and independent operating evidence |
| G7 security | Scope, signature, tampering, no-live-trade and sandbox checks | Independent red-team reviews and deployment assurance |
| G8 evolution | Preregistration, failed attempts, overlap and recovery checks | >=3 independently reproduced real challenger trials, actual rollback drills and external trial audit |
| G9 forward | Synthetic prospective shadow accounting tests and calendar validation | >=252 real prospective sessions, risk-matched after-cost confidence bounds across regimes |
| G10 live evidence | Evidence/period validation only; execution remains disabled | >=756 verified live sessions and independent peer comparison, not a requirement to build research software |

Result without independently qualified evidence: `L6_NOT_VERIFIED`, 0/10 reviewed thresholds met, 0/50 professional role certifications. L6 is a project-defined rubric, not a regulated industry designation. No part of this release authorizes real trading or proves alpha. Do not alter the risk mandate or relax the rubric to obtain a pass.
