# Authorized task launcher

`campaign.sbatch` launches one allocation-local host controller. Submission uses four GPUs,32 logical CPUs,96GiB host memory, and an upper bound of ten hours. Scheduler data are read with UTC time interpretation. The host preserves only nonidentifying allocation fields; actual H800 model and effective affinity are freshly qualified inside the SIF.

`allocation.py` admits only the exact running task job and computes the minimum of scheduler end, remaining charged resource grant, ten-hour cap and calendar hard stop. One-second scheduler rounding reduces reserve rather than requiring an impossible exact ten-hour interval. The full frozen scientific plan plus qualification and postflight must fit. A previous failed allocation is charged before any replacement admission.

`host.py` freshly hashes the whole SIF, sharing a600-second preflight budget with `qualification.py`. It starts only its own container and tracks process identity with Linux birth ticks. The host stops descendants at the resource/calendar boundary even if SSH is lost, and releases a container that lingers after a finished record. Slurm cgroup termination supplies an additional scheduler boundary. No global process or user-wide kill is used.

`run_container.py` invokes the frozen runtime qualification and controller. Its explicit scientific execution deadline is actual allocation end minus600seconds, matching the outer timeout and preserving postflight time. A complete window is never shortened to recover time. Final checks compare model/source/package manifests with preflight and retain failures. Diagnostic consistency PASS is not scientific PASS.

`resource_guard.py` accounts only explicitly recorded top-level jobs. GPU costs include failed, idle, warmup, drain, review and cleanup intervals, using the larger of Slurm elapsed time and UTC allocation interval, with a one-second allocated-failure minimum. `prior-ledger.json` is a mechanically translated snapshot of this grant's terminal prior jobs; earlier grants are separate.

The externally recorded `execution/frozen-identities.json` binds the source inventory, policy and input-manifest hashes. That small binding record is excluded from its own source inventory to avoid self-reference; its own SHA and the final bundle SHA are recorded in publication and verified before submission. Runtime and input files remain hash-checked before dependent phases. Credentials, local profile and private image binaries are excluded from publication.
