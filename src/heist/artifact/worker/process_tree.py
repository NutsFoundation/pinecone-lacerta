import os
import signal
import sys


class ProcessTree:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self._job = None
        if sys.platform == "win32":
            import win32api
            import win32job
            import win32con
            job = win32job.CreateJobObject(None, "")
            try:
                info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
                info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
                process = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, pid)
                try:
                    win32job.AssignProcessToJobObject(job, process)
                finally:
                    process.Close()
            except BaseException:
                job.Close()
                raise
            self._job = job

    def kill(self) -> None:
        if self._job is not None:
            import win32job
            win32job.TerminateJobObject(self._job, 137)
        elif sys.platform != "win32":
            try:
                os.killpg(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def close(self) -> None:
        if self._job is not None:
            self._job.Close()
            self._job = None
        elif sys.platform != "win32":
            self.kill()
