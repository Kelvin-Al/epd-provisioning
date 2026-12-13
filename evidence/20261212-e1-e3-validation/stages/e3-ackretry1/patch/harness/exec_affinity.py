"""Set explicit logical CPU affinity, then exec without a threaded preexec_fn."""
import argparse
import os

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpus", required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    cpus = {int(item) for item in args.cpus.split(",")}
    if not command or not cpus or any(cpu < 0 for cpu in cpus):
        raise ValueError("Explicit nonempty CPU set and command required")
    os.sched_setaffinity(0, cpus)
    if set(os.sched_getaffinity(0)) != cpus:
        raise RuntimeError("Effective affinity differs from requested logical set")
    os.execvpe(command[0], command, os.environ)
