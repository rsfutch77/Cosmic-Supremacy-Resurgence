"""
Process pools that share the machine (docs/RL_Training_Plan.md, section 6).

Every worker and the process that starts them run at below-normal priority, so
Robert's own programs come first, and numpy's OpenBLAS runs one thread a
process instead of one per logical core in each. A run's workers leave a
logical core free, and runs side by side split the cores between them.

Import this module before numpy: the thread limit is read when numpy loads,
and spawned workers inherit it from the environment.
"""
import os
from concurrent.futures import ProcessPoolExecutor

BLAS_THREADS = 1
BELOW_NORMAL = 0x4000                   # Windows' BELOW_NORMAL_PRIORITY_CLASS
NICENESS = 10                           # elsewhere

for _name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_name, str(BLAS_THREADS))


def background():
    """Lower this process's priority. Pools run it in each worker."""
    try:
        if os.name == 'nt':
            import ctypes
            k = ctypes.windll.kernel32
            k.SetPriorityClass(k.GetCurrentProcess(), BELOW_NORMAL)
        else:
            os.nice(NICENESS)
    except (OSError, AttributeError):
        pass


def spare_workers(runs=1):
    """Workers for each of `runs` runs at once: the runs' workers plus their own
    processes come to the logical cores less one."""
    return max(1, ((os.cpu_count() or 2) - 1) // runs - 1)


def pool(workers=None, runs=1):
    """A background process pool of `workers`, or spare_workers(runs)."""
    background()
    return ProcessPoolExecutor(workers or spare_workers(runs), initializer=background)
