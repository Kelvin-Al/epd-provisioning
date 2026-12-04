# Explicit wire-contract correction

The immutable v0.1.0 checker SHA10cff6ad... reconstructs image_url with URL plus
min_pixels/max_pixels. The actual premeasurement frozen client SHA2ab947ae...
serializes URL only; image processing geometry is supplied through the separately
frozen server configuration and independently checked actual visual-token events.
The checker was therefore wrong to reject those literal executed payload hashes.

This supplement is separate, versioned source. The base checker, every raw record,
all base FAIL reports, frozen inputs, work counts, cases and scientific thresholds
remain unchanged. The correction is made using native N1 only before P/X profiles
or validation. It does not learn from or refit scientific outcomes.

The supplement pins the literal frozen client source, independently hashes JPEG
bytes and manifest, reconstructs canonical URL-only bodies and verifies every
admission/dispatch/terminal image/payload hash and contiguous identity. Composition
requires the exact complete21-check base structure, only its known wire FAIL, all
other checks PASS, and identical run/events source hashes. Thus actual-V, output8,
physical work, cache, lifecycle and every other failure cannot be overridden.
Unsupported warm phases remain unsupported; no source/phase/prefix remapping occurs.
The original base report SHA and original failed check are retained in the composed
report. A composed consistency PASS is not a scientific campaign PASS.

CLI: python -B validator_supplement/wire_contract.py --run-dir <RUN> --input-manifest
<INPUTS/manifest.json> --client-source <EXACT_FROZEN_CLIENT.py> --base-report <RAW_BASE_AUDIT.json>
--output <NEW_SUPPLEMENT_REPORT.json>
