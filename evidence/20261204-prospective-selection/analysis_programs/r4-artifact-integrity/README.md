# R4 closed byte capture, exact reconstruction and original-auditor replay

These are private operator/reviewer tools. They do not submit jobs, authenticate, query remote services, use a GPU, change a scientific source/gate, fit a prediction or read an active campaign. Authoring and CPU tests used synthetic fixtures only. Root remains the sole remote operator. Run capture only after the separate R4 host and container have both written closure records.

```sh
# POSIX only: root operator may execute this standalone source in the R4 environment.
python3 -B capture_r4.py --root CLOSED_R4_ROOT \
  --aux-manifest-sha256 PUBLISHED_AUX_SHA --control-sha256 PUBLISHED_CONTROL_SHA \
  --approval-sha256 PUBLISHED_APPROVAL_SHA
# Creates only owned O_EXCL checkpoints/closed-r4.tar.gz and closed-r4.json.

# Local only, using a fresh output and externally verified receipt SHA:
python -B reconstruct_r4.py --archive LOCAL_ARCHIVE --receipt LOCAL_RECEIPT \
  --receipt-sha256 EXPECTED_RECEIPT_SHA --frozen-code FROZEN_CODE_R4 \
  --image-source ORIGINAL_PREPARED_V2 --output NEW_RECONSTRUCTION_ROOT \
  --aux-manifest-sha256 PUBLISHED_AUX_SHA --control-sha256 PUBLISHED_CONTROL_SHA \
  --approval-sha256 PUBLISHED_APPROVAL_SHA

python -B replay_r4.py --root NEW_RECONSTRUCTION_ROOT --output NEW_REPLAY_OUTSIDE_CAPTURE \
  --aux-manifest-sha256 PUBLISHED_AUX_SHA --control-sha256 PUBLISHED_CONTROL_SHA \
  --approval-sha256 PUBLISHED_APPROVAL_SHA
python -B -X utf8 test_tools.py
```

`complete:true` in the capture receipt means byte capture completed. It does not mean all planned windows ran, data qualified, cleanup passed, GPU release occurred, or any scientific gain passed. Original failed/INCONCLUSIVE statuses remain byte-identical. A closed failed Controller with a finish timestamp can have a transport stage label `stopped` while retaining its actual original failure phase. Running stages, missing host/container closure, unknown/noninteger host exit status or wrong source controls are rejected.

Capture uses POSIX directory descriptors, per-component no-follow opens, nonblocking regular-file opens, stable before/after file and directory identity, O_EXCL output, fsync and complete/incomplete receipts. It captures only `prepared-decoder-r4` without images, `results-decoder-r4`, `forecasts`, `qualification`, `execution`, the R4 approval and four code controls/manifests. Full source comes from the separate immutable frozen-code-r4 bundle. No source/data tree is modified. Partial archives/receipts are retained and never overwritten. Raw private logs are not automatically safe for publication.

Reconstruction externally pins the receipt and archive bytes, auxiliary manifest/control/approval, original core0eaaa/control1a, plan e7b, prepared8e46 and original7f/b414 forecasts. Tar extraction accepts unique regular members only, rejects links/unsafe paths/other campaign namespaces, streams bytes instead of loading a large archive into RAM, and refuses archived images. Full frozen source is verified before copying. Exactly96 original image leaves are copied from the original prepared-v2 manifest0ecad by their own path/byte/SHA identity; reconstructed prepared metadata and every leaf must match8e46. It never regenerates, resizes or re-encodes an image. Fresh outputs must be disjoint from both frozen-code and original-image input trees; neither nesting direction is allowed. Partial reconstruction cannot be silently reused.

Replay explicitly enumerates four timing-off configurations plus e2m1 all-on, each low/high, under the isolated `results-decoder-r4/{off,on}/b1/decoder_jpeg_o64` namespace. Native b1 remains logical replicate4; original C1 b1 is never globbed or pooled. It rehashes all source and prepared bytes, executes only the original cc8 auditor with its original CLI, retains every captured verdict, compares exact JSON, binds every present raw deployment leaf SHA and rejects changes during replay. A missing captured report stays missing even if raw bytes permit a newly generated report. Malformed report JSON types retain an INCONCLUSIVE slot and raw hashes instead of aborting all slot accounting. Missing raw windows, auditor failures/timeouts or extra namespaces remain explicit. The eight off windows and two diagnostic windows have separate completeness fields; overall audit PASS requires all10 exact and qualified, and scientific verdict is always INCONCLUSIVE.

The existing03eaca evaluator remains responsible for the already reviewed full source/approval chronology, actual role/mode/drain/deployment qualification and unchanged supplemental utility/oracle definitions. This tool does not replace that evaluator or the final four-job Slurm ledger/resource review, which root supplies separately. Exact JSON replay of the same client observation stream is not a second network observer.

The synthetic suite has27 declared tests:25 portable checks and2 POSIX syscall integration checks. Windows skips the latter explicitly; it does not certify Linux syscall behavior. Fixtures substitute tiny inert source/image data and patched expected hashes; auditor subprocess tests use a mock process, not actual cc8 execution or campaign outcomes. Root/peer review and real closed-byte replay are still required. The author also authored upstream client/auditor/support code; this author validation is not independent scientific certification.
