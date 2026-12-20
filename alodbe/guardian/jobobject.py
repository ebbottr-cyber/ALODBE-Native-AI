"""Windows Job Object ile süreç ağacı bellek sınırı.

ALODBE ana süreci kendini bir Job Object'e atar. Sonradan başlatılan llama-server alt süreci
de aynı işe girer; işin toplam commit belleği RAM bütçesiyle (en fazla 12 GB) sınırlanır.
Ana süreç kapanınca KILL_ON_JOB_CLOSE alt süreçleri de sonlandırır. Windows dışında bu modül
'desteklenmiyor' durumunu döndürür ve hiçbir şey yapmaz.
"""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

JOB_OBJECT_LIMIT_PRIORITY_CLASS = 0x00000020
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class JobLimit:
    """Ana süreci bir Job Object'e alır. Durum bilgisi `status()` ile okunur."""

    def __init__(self):
        self.handle = None
        self.limit_bytes = 0
        self.error = ""

    @property
    def supported(self) -> bool:
        return os.name == "nt"

    def apply(self, limit_bytes: int, below_normal: bool = True) -> bool:
        if not self.supported:
            self.error = "Job Object yalnızca Windows'ta kullanılabilir"
            return False
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            self.error = f"CreateJobObject hatası {ctypes.get_last_error()}"
            return False
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        flags = JOB_OBJECT_LIMIT_JOB_MEMORY | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if below_normal:
            flags |= JOB_OBJECT_LIMIT_PRIORITY_CLASS
            info.BasicLimitInformation.PriorityClass = BELOW_NORMAL_PRIORITY_CLASS
        info.BasicLimitInformation.LimitFlags = flags
        info.JobMemoryLimit = int(limit_bytes)
        if not kernel32.SetInformationJobObject(handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                                                ctypes.byref(info), ctypes.sizeof(info)):
            self.error = f"SetInformationJobObject hatası {ctypes.get_last_error()}"
            kernel32.CloseHandle(handle)
            return False
        if not kernel32.AssignProcessToJobObject(handle, kernel32.GetCurrentProcess()):
            self.error = f"AssignProcessToJobObject hatası {ctypes.get_last_error()}"
            kernel32.CloseHandle(handle)
            return False
        self.handle = handle  # Kapatılmaz: süreç ömrü boyunca açık kalmalı.
        self.limit_bytes = int(limit_bytes)
        self.error = ""
        return True

    def query(self) -> dict:
        if not self.handle:
            return {}
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                       wintypes.DWORD, ctypes.c_void_p]
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        if not kernel32.QueryInformationJobObject(self.handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                                                  ctypes.byref(info), ctypes.sizeof(info), None):
            return {"error": f"QueryInformationJobObject hatası {ctypes.get_last_error()}"}
        return {"job_memory_limit": info.JobMemoryLimit, "peak_job_memory_used": info.PeakJobMemoryUsed,
                "limit_flags": info.BasicLimitInformation.LimitFlags}

    def status(self) -> dict:
        state = {"supported": self.supported, "active": bool(self.handle), "limit_bytes": self.limit_bytes}
        if self.error:
            state["error"] = self.error
        state.update(self.query())
        return state
