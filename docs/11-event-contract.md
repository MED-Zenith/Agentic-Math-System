# 11 — Olay Sözleşmesi (Event Contract)

Makine-okunur karşılığı: `spec/event_contract.json` (olay kataloğu ve zarf şeması).

## 1. Neden ayrı bir sözleşme

Ajanlar doğrudan konuşmaz. Her şey olaydır. Bu üç sorunu tek hamlede çözer:

* **Ajan başarısızlığı** → görev yeniden kuyruğa döner, durum bozulmaz.
* **Mesaj kaybı** → teslim en-az-bir kez; dedup ile tam olarak bir kez uygulanır.
* **Denetlenebilirlik** → kim, ne zaman, hangi modelle, ne dedi? Olay log'da.

## 2. Zarf

```json
{
  "event_id": "3f2a…",
  "event_type": "E:ProofStepPublished",
  "event_version": 1,
  "aggregate_id": "N:PROOF_STEP:8ac1",
  "aggregate_version": 7,
  "causation_id": "9b1c…",
  "correlation_id": "LANE:RIEMANN-ANALYTIC",
  "actor": {
    "role": "R:MATHEMATICIAN",
    "agent_id": "A-1842",
    "model": { "family": "formal-math", "name": "…", "params_hint": "…" },
    "sampling": { "temperature": 0.2, "top_p": 1.0, "seed": 41 },
    "prompt_hash": "sha256:…",
    "toolchain": "v1.3.0"
  },
  "occurred_at": "2026-09-29T10:11:12Z",
  "recorded_at": "2026-09-29T10:11:12.480Z",
  "payload": { "…": "…" },
  "provenance": { "…": "…" }
}
```

`occurred_at` ajanın bildirdiği zaman, `recorded_at` event bus'ın damgaladığı zaman.
Aradaki fark gecikme ölçümü için `K:event_lag_p99`'a gider.

## 3. Sıralama, tekrarlama, çelişki

| Garanti | Kural |
| --- | --- |
| Sıralama | **Yalnızca aggregate içinde** sıra garanti edilir. Aggregate'lar arasında yoktur. |
| Tekrarlama | Aynı `event_id` iki kez uygulanmaz. Katlama idempotenttir (`INV-09`). |
| Çelişki | Aynı `aggregate_version` + farklı payload → `E:EventConflictDetected` + dead-letter. **Sessizce son olma (last-write-wins) yasaktır.** |
| Atomiklik | Bir olay ya tamamen uygulanır ya hiç. Çok düğüm yazan olaylar tek transaction'dır. |

Neden bu kadar katı? Bir kez sessizce çözülmüş bir çelişki, sistemin tüm denetim
değerini eritir: "kim neyi neye dayandırdı" sorusu cevaplanamaz hale gelir.

## 4. Aggregate = serileştirme sınırı

Aggregate kimlikleri: `N:*` düğümleri, görevler, worker'lar, model adayları, deneyler.
Aggregate'ın kendi sürüm sayacı vardır ve **yalnızca kendi içinde** artar.

Bu, ölçeklenebilirliğin sırrıdır: iki farklı lemma üzerinde çalışan iki worker birbirini
beklemez; kilit yalnızca aynı düğüm üzerinde oluşur.

## 5. Olay kataloğu (özet)

Tam liste: `spec/event_contract.json → catalog` (83 olay).

* **Keşif:** `E:ResearchReportPublished`, `E:SourceAccessed`, `E:FailurePatternDerived`,
  `E:LeadDiscovered`, `E:FailurePatternRecorded`
* **Hipotez:** `E:HypothesisProposed`, `E:HypothesisRevised`, `E:HypothesisWithdrawn`,
  `E:SkepticVerdictIssued`, `E:SkepticAppealFiled`, `E:LaneAssigned`
* **İspat:** `E:ProofAttemptOpened`, `E:ProofStepPublished`, `E:ProofStepRevised`,
  `E:ProofClosed`, `E:ProofSuperseded`, `E:AssumptionDeclared`, `E:TheoremUseDeclared`,
  `E:SubproofsMerged`
* **Saldırı:** `E:AttackPlanned`, `E:AttackExecuted`, `E:AttackCoverageRecorded`,
  `E:DefectReported`, `E:CounterexampleProduced`, `E:CounterexampleCertified`
* **Biçimsel / Katalog:** `E:FormalizationRequested`, `E:FormalizationFailed`,
  `E:KernelCheckRequested`, `E:KernelCheckPassed`, `E:KernelCheckFailed`,
  `E:LibraryEntryCreated`, `E:LemmaIndexed`, `E:TechniqueExtracted`
* **Deney:** `E:ExperimentRequested`, `E:ExperimentCompleted`, `E:CounterexampleCandidateFound`
* **Denetim/yükseltme:** `E:Tier0AuditCompleted`, `E:EscalationTriggered`,
  `E:VerifierPhaseOpened`, `E:VerifierPhaseClosed`, `E:VerdictIssued`,
  `E:PartialResultPublished`, `E:PartialResultPackaged`, `E:VerifierTriggered`
* **Graph durumu:** `E:NodeStatusChanged`, `E:InvalidationPropagated`, `E:ContextCreated`
* **Politika/altyapı:** `E:PolicyDecisionRecorded`, `E:TaskCreated`, `E:TaskAllocated`,
  `E:TaskClaimed`, `E:TaskCompleted`, `E:TaskFailed`, `E:TaskCancelled`,
  `E:PriorityChanged`, `E:BranchThrottled`, `E:BranchResumed`, `E:ProgressSummarized`,
  `E:WorkerRegistered`, `E:WorkerLost`, `E:TaskRequeued`, `E:MergePackageCreated`,
  `E:MergePackageAcknowledged`
* **Kapı:** `E:SourceAccessRequested`, `E:SourceAccessDecided`
* **Denetleyici:** `E:DeadlockDetected`, `E:CircuitBreakerOpened`,
  `E:DuplicateLaneDetected`, `E:CircularReasoningDetected`, `E:PolicyViolationDetected`,
  `E:EventConflictDetected`, `E:EventDeadLettered`
* **Flywheel:** `E:TrainingExamplePromoted`, `E:TrainingPairQueued`,
  `E:TrainingPairRejected`, `E:ModelCandidateRegistered`, `E:PromotionGateEvaluated`,
  `E:ModelPromoted`, `E:ModelRejected`
* **Ölçüm:** `E:MetricSampleRecorded`, `E:HealthIncidentRaised`,
  `E:CanaryClaimInjected`, `E:CanaryVerdictRecorded`

## 6. Rol → olay sınırı

Katalogdaki her olayın `emits` ve `handles` alanı vardır. Kritik sınır:

* `E:KernelCheckPassed` **yalnızca** `PROOF_CHECKER` tarafından üretilir.
* `E:CounterexampleCertified` **yalnızca** `PROOF_CHECKER` tarafından üretilir.
* `E:NodeStatusChanged`, `E:InvalidationPropagated` **yalnızca** `GRAPH_WRITER` üretir.
* `R:REPORTER` hiçbir `N:*` yazma olayı üretemez; yalnızca `E:TaskCreated` üretir.

Bu kısıt `tools/fold_check.py` tarafından test edilir: yetkisiz kaynaklı kernel olayı
kabul edilmez.

## 7. Görev şeması (genişletilmiş)

Orchestrator'ın 6. maddesindeki şema yetersizdi (`CTR-07`). Eksik alanlar eklendi:

```json
{
  "task_id": "T-8172",
  "task_type": "PROOF_STEP",
  "problem_id": "N:PROBLEM:RH",
  "target_node": "N:CLAIM:9f2a",
  "context_ref": "N:CONTEXT:77bd",
  "lane": "PROOF",
  "source_agent": "R:REPORTER",
  "target_agent": "R:MATHEMATICIAN",
  "priority": 0.71,
  "priority_inputs_digest": "sha256:…",
  "dependencies": ["N:CLAIM:8ac1"],
  "status": "QUEUED",
  "resource_requirement": { "gpu_hours": 2.0, "vram_gb": 16, "context_tokens": 120000 },
  "budget": { "max_attempts": 2, "wall_clock_hours": 12, "cost_cap": 1.0 },
  "lease": { "owner": null, "expires_at": null, "heartbeat_at": null },
  "idempotency_key": "…",
  "attempt": 0,
  "created_at": "…", "updated_at": "…"
}
```

Görev durum makinesi:

```
CREATED → QUEUED → ASSIGNED → LEASED → RUNNING → COMPLETED
   ↑                          │           │
   │                          ↓           ↓
   └──── RETRY ──────── EXPIRED     FAILED
   │                          │           │
   └──────────────────────────┴───────────┘
  CANCELLED / MERGED (her aşamada)
```

`LEASE` olmadan bir görev iki worker'a verilemez; `EXPIRED` görevler otomatik
`RETRY`'e düşer. Bu, kurguda eksik olan "aynı iş iki kez yapılır" riskini kapatır.
