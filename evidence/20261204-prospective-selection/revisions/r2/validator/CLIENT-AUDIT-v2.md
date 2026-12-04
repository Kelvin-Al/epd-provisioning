# Selection client/audit v2 amendment

This amendment was implemented before new performance observations or scientific freeze. The v1 wire, client, auditor, tests, documentation and author report remain unchanged and available at their original paths. Executable v2 entries are `harness/client_v2.py` and `validator/selection_audit_v2.py`; the literal recipe is `harness/wire_v2.py`. CLI arguments and report structures remain as documented in CLIENT-AUDIT.md, with these explicit changes.

Entities now declare `image_mime_type` as `image/png` or `image/jpeg` and `image_sha256` for the exact image bytes. The wire builder verifies the declared signature and SHA, then uses that MIME in the data URL. No decode, spatial resize or re-encode happens in the wire/client layer. The offline auditor reconstructs the declared-MIME body independently and checks image SHA/MIME on offered, dispatched and terminal records. It never labels PNG bytes JPEG. The image preparation policy is separately frozen: source-sized original PNG frontend inputs and only-downsampled decoder JPEG inputs. Requested caps and geometry do not substitute for actual runtime visual-token observations.

Absolute open-arrival phase contracts are distinct:

| Phase | Duration | Primary interval | Block | ID namespace |
|---|---:|---|---|---|
| calibration_open | 30 s | [0,30) | 0 | sel4-calibration_open-WORKLOAD-b0-LOAD-INDEX |
| service | 300 s | [60,240) | 1,2,3 | sel4-service-WORKLOAD-bBLOCK-LOAD-INDEX |

LOAD is low/high and INDEX is the frozen six-digit schedule index. A 30-second service or 300-second calibration cannot qualify by relabelling its reported window. The existing serial and closed-loop diagnostic profiles remain explicitly separate from open-arrival validation.

All previous observation/goodput rules remain: compact independent milestone replay, sealed last-content sequence/SHA, DONE completion clock, offer-to-first-content TTFT, reported-token TPOT, strict output 8/64 and unknown/nonconforming-generation ranking INCONCLUSIVE, explicit inflight overflow, all planned terminal accounting, two assigned logical client CPUs and minimal runtime token/forward/cold-cache/source/role checks. Detailed-hook-off runs do not acquire fabricated encoder-ready spans.

Tests: `python -B validator/test_selection_v2.py`. The 27 tests retain the v1 functional/mutation coverage and add declared PNG bytes, MIME mismatch, supported calibration30, and both invalid cross-phase duration mutations. Actual prepared-v2 profile manifests were independently read through the v2 client: two workloads × warm8/serial24/backlog8192 reserved rows; all image and payload SHA checks passed. This is a CPU input/interface qualification, not a GPU capability or scientific performance result.
