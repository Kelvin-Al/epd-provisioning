# Frozen final-arrival boundary diagnosis

The decoder block-1 high schedule is legal: all 9,213 offsets are inside [0,300s). Its last arrival is 299,999,772,977 ns, leaving only **227,023 ns (0.227023 ms)** before cutoff. The schedule/source hashes match both downloaded filtered audits.

The frozen scheduler waits until each planned time, then checks whether current time has reached cutoff **before** recording offered. If the final wait resumes at least 227,023 ns late, it breaks and leaves that legal slot unoffered. The exact frozen scheduler AST, executed only against a synthetic clock with no HTTP calls or real sleep, reproduces this transition: zero/headroom-minus-one-ns overshoot offers the slot; headroom/headroom-plus-one-ns/one-ms overshoot leaves one not_dispatched_deadline. Six CPU cases passed. No frozen code or input was edited.

The tail nondispatch terminal is emitted after draining active tasks. The observed roughly 0.964-second post-cutoff terminal delay cannot establish the actual scheduler wake delay. Timer rounding, event-loop scheduling and client work are possible contributors; their individual actual costs were not captured and are not claimed here.

Both observed high reports retain **INCONCLUSIVE**, false capture_complete and the unoffered-arrival unknown reason. Individual check PASS and empty failures do not override this separate unknown condition in the frozen auditor. The primary offered cohort being complete does not waive full-capture qualification, create a qualified score, or justify deleting the final arrival. The low control report and other schedules are independently checked by the other reviewers.

This is a read-only diagnosis, not a gate/benefit adapter or an outcome-selected retry. Scientific conclusions remain INCONCLUSIVE.
