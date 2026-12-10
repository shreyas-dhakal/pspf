"""Set resource limits in the freshly exec'd child, before running its tool."""
import os
import resource
import sys


if __name__ == "__main__":
    timeout, executable, *args = sys.argv[1:]
    resource.setrlimit(resource.RLIMIT_CPU, (int(timeout), int(timeout)))
    # Grype schema v6 databases can exceed 3 GiB before indexing completes.
    resource.setrlimit(resource.RLIMIT_FSIZE, (8 * 1024**3, 8 * 1024**3))
    resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (4 * 1024**3, 4 * 1024**3))
    os.execv(executable, [executable, *args])
