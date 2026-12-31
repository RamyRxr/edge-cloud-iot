"""Measures how much memory a program needs.

The usual value, the resident memory, only counts what is in the memory chips right now. macOS compresses memory when
the computer runs short of it. The resident memory of a program can then drop to one half from one second to the next,
although the program still needs all of it. The memory footprint also counts the compressed part. It is the value that
the Activity Monitor shows. psutil cannot read it, so we ask macOS directly.
"""
import ctypes
import sys

import psutil

# proc_pid_rusage() answers with 12 numbers of 64 bits, described in <sys/resource.h> as "rusage_info_v0".
RUSAGE_INFO_V0 = 0
NUMBERS_IN_ANSWER = 12
FOOTPRINT = 9  # position of the memory footprint in bytes


def memory_mb(process: psutil.Process) -> float:
    """The memory footprint on macOS, the resident memory on other systems."""
    if sys.platform != "darwin":
        return process.memory_info().rss / 1e6
    answer = (ctypes.c_uint64 * NUMBERS_IN_ANSWER)()
    if ctypes.CDLL(None).proc_pid_rusage(process.pid, RUSAGE_INFO_V0, answer) != 0:
        raise psutil.NoSuchProcess(process.pid)
    return answer[FOOTPRINT] / 1e6
