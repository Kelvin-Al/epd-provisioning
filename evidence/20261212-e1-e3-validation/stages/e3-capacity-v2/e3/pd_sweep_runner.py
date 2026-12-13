"""Stage runner integration for prospective PD sweeps; import has no effects."""

from datetime import datetime, timezone
from pathlib import Path
import sys
import time


LEVELS = (32, 64, 96, 128, 192, 256)
MEASUREMENT_SECONDS = 120
DRAIN_SECONDS = 90
INVOKE_SECONDS = 215
CLEANUP_RESERVE_SECONDS = 45


def pd_measurements(
    common, root, code, inputs, pool, cpus, specs, stop, arm_end, *, profile_fn
):
    """Same return records as stage_runner.pd_measurements; no partial rescue.

    Caller passes its existing source-bound profile function as profile_fn.
    run_calibration must import single_pd_profile_v2 as pd for post-close summary.
    """
    sys.path.insert(0, str(Path(code) / "e3"))
    import single_pd_profile_v2 as pd
    from pool import affinity_command

    common.require(
        len(specs) == 2 and {row["output_tokens"] for row in specs} == {64, 192},
        "Exact output64 and192 single-PD sweep specifications required",
    )
    records = []
    for spec in specs:
        mf = Path(inputs) / spec["manifest"]
        out = (
            pool.root
            / "PD-seeds"
            / spec["workload_id"]
            / ("o" + str(spec["output_tokens"]))
        )
        profile_fn(common, root, code, inputs, pool, cpus, mf, out, stop, arm_end)
        seed = pd.export_seeds(pool, inputs, mf, out, spec["output_tokens"])
        # Export failures remain explicit exceptions: no later seed occurrence,
        # smaller C, shorter clock or incomplete output bank substitutes.
        for level in LEVELS:
            current_wall, current_mono = time.time(), time.monotonic()
            deadline = min(
                stop, current_wall + arm_end - current_mono - CLEANUP_RESERVE_SECONDS
            )
            common.require(
                deadline - current_wall > INVOKE_SECONDS,
                "Complete120s observation plus90s shared drain and invocation slack do not fit",
            )
            directory = pd.prepare_level(pool, seed, level, pd_instance=1)
            command = [
                sys.executable,
                "-B",
                str(Path(code) / "e3/single_pd_profile_v2.py"),
                "measure",
                "--deployment",
                str(pool.root),
                "--level-dir",
                str(directory),
                "--cpu-affinity",
                ",".join(map(str, cpus["client_logical_ids"])),
                "--deadline-utc",
                datetime.fromtimestamp(deadline, timezone.utc).isoformat(),
            ]
            common.invoke(
                affinity_command(
                    Path(code) / "patch", command, cpus["client_logical_ids"]
                ),
                directory / "client.log",
                INVOKE_SECONDS,
            )
            run = pd.read(directory / "run.json")
            gate = pd.read(directory / "gate.json")
            common.require(
                pd.validate_run_clock(run, gate, level, spec["output_tokens"]),
                "PD level full clock/status or fixed policy invalid",
            )
            common.require(
                run["drain_deadline_mono_ns"] / 1e9
                <= arm_end - CLEANUP_RESERVE_SECONDS,
                "PD combined drain exceeds deployment reserve",
            )
            label = (
                "PD-"
                + spec["workload_id"]
                + "-o"
                + str(spec["output_tokens"])
                + "-C"
                + str(level)
            )
            pool.drain(run["drain_deadline_mono_ns"] / 1e9, label)
            pd.deactivate(pool, directory, pool.root / "drains" / (label + ".json"))
            pool.healthy()
        records.append({"spec": spec, "seed": seed.relative_to(root).as_posix()})
    return records
