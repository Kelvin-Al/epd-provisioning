# Revision-scoped independent static review

Scope: `harness/prepare.py` and `harness/pool.py`, at the exact byte identities in
`root-runtime-static-review.json`. No runtime, remote command or GPU action was
performed by this reviewer. Runtime qualification remains **INCONCLUSIVE** from
this local review alone.

The two initial blocking implementation concerns were addressed in the reviewed
revisions. Preparation now compares the complete copied package leaf map with the
frozen actual-runtime manifest, including the exact path set, regular bytes/hashes
and container-symlink target hashes. It then separately checks captured override
source bytes before installing the isolated mechanism overlay. Loading an expected
manifest without comparing it was insufficient; the current comparison closes
that static gap.

Servers and proxy now share one startup deadline instead of independent 180-second
allowances. The controller must still enforce its aggregate setup/isolated deadline
and global reservation/calendar budget; individual health calls can finish slightly
after the pool's nominal deadline. This note does not verify that separate driver.

The declared resource split is one encoder and three PD workers on four assigned
logical GPU IDs. Encoder pool count alone changes across media-pool conditions;
PD media loading is explicitly fixed to one. E max sequences is one; PD KV/chunk
and eager/cache settings are fixed in command construction. Native E profiling and
mechanism observers are absent from PD subprocess environments. Fresh task-owned
cache roots and request-dependent media UUIDs prevent deliberate entity reuse from
serving as a cache-hit assumption; actual misses/forwards still require audit.

All four roles expose periodic metric captures, including queue/success/cache
counters; network failures are retained with timestamps. These samples do not by
themselves prove sustained E backlog or PD headroom. In a frontend-bound P case, E
queue waiting need not be positive, so qualification must concern the predicted
binding resource rather than reuse an X-only backlog requirement.

Cleanup addresses only process groups created with new sessions by this pool,
reaps its children, checks assigned-GPU idleness and records the result. A false or
unavailable idle check must stop later phases at the controller level. Runtime
source/import correctness, proxy identity propagation, physical forwards, effective
pool concurrency, timing overhead and deadline behavior require the independent
actual-runtime qualification. The local static review does not turn those gaps into
a campaign verdict.

## Incremental ownership and import checks

The later revision identities are also recorded in the JSON manifest. Pool process
groups are now collected from known PID/start-tick identities; signals are limited
to groups containing a currently verified task process. The driver polls child
health and updates ownership while a client runs, stopping the phase on a child
exit. These checks address PID reuse and silent continuation after a server exits;
the assigned-GPU idle check still must gate subsequent phases.

`run_inside.sh` explicitly selects the isolated mechanism package through
`PYTHONPATH`. `qualify_modules.py` resolves each patched module and checks both its
actual origin and source hash against the generated patch manifest before inference.
The current on-disk client uses a `warm3-` prefix for warm requests, so those requests
do not receive scientific auxiliary work. A prior read raced with the author's
update; the earlier warning about unconditional `mech3-` warm IDs does not apply to
the current hashed client revision. No private generator was executed or used as
the reviewed source.
