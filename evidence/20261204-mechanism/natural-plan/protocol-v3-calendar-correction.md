# Conservative entry-time correction

`protocol-v3.json` changes only the final calendar admission rule and its proof.
The latest actual allocation start is **09:05UTC**, replacing09:10UTC. The inherited
**09:45UTC last-dispatch guard remains mandatory**; no source/client guard is relaxed.

Worst-case time through the last service arm's admission cutoff is:

```text
5min preflight +5min calibration +5min freeze/review
+3*6min completed arms +2min final-arm setup +3min service =38min.
09:05 +38min =09:43UTC, leaving2min before09:45UTC.
09:10 +38min =09:48UTC, which would violate that guard.
```

The42-minute fixed ledger plus3-minute margin remains within45 minutes. Cleanup,
source/input/validator freeze, terminal-status semantics,8 fixed solid images,
V2304,4×180-second matrix, main12 completion/source-health and final3GPUh remaining
requirements are unchanged. A queued allocation that starts after09:05UTC is not
admitted. This is a time/budget correction, with no main validation values involved.

Earlier v2 and original design artifacts are preserved byte-for-byte. Where entry
times conflict, v3 governs the new independent implementation review.
