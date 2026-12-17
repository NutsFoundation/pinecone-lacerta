"""Small durable execution identities and terminal receipts; no polling of history."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import shutil

from .contracts import ProcessSnapshot


class ProcessJournal:
    def __init__(self, path=None):
        self._temporary = Path(tempfile.mkdtemp(prefix="process-journal-")) if path is None else None
        self.path = Path(path or self._temporary / "receipts.sqlite3")
        self._space_checked=0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS executions(
            pid TEXT PRIMARY KEY, command_hash TEXT NOT NULL, snapshot TEXT,
            instance_guid TEXT, correlation TEXT, confirmed INTEGER NOT NULL DEFAULT 0,
            visible INTEGER NOT NULL DEFAULT 1, updated REAL NOT NULL);
          CREATE TABLE IF NOT EXISTS requests(request_guid TEXT PRIMARY KEY,pid TEXT NOT NULL);
          CREATE INDEX IF NOT EXISTS requests_pid ON requests(pid);
          CREATE INDEX IF NOT EXISTS receipts_pending ON executions(confirmed,updated,pid);
        ''')

    @staticmethod
    def digest(command):
        return hashlib.sha256(json.dumps(asdict(command),sort_keys=True,separators=(',',':')).encode()).hexdigest()

    def request_pid(self, request):
        row=self.db.execute('SELECT pid FROM requests WHERE request_guid=?',(request,)).fetchone()
        return row['pid'] if row else None

    def get(self,pid):
        row=self.db.execute('SELECT * FROM executions WHERE pid=?',(pid,)).fetchone()
        return dict(row) if row else None

    def reserve(self,command,request):
        if time.monotonic()-self._space_checked>60:
            if shutil.disk_usage(self.path.parent).free<64*1024**2:
                raise RuntimeError('PROCESS_RECEIPT_BACKPRESSURE: insufficient local receipt storage')
            self._space_checked=time.monotonic()
        instance=next((a.partition('=')[2] for a in command.arguments if a.removeprefix('--').startswith('foremanInstanceGuid=')),None)
        with self.db:
            self.db.execute('INSERT INTO executions(pid,command_hash,instance_guid,updated) VALUES(?,?,?,?)',
                            (command.pid,self.digest(command),instance,time.time()))
            self.db.execute('INSERT INTO requests VALUES(?,?)',(request,command.pid))

    def alias(self,request,pid):
        with self.db:self.db.execute('INSERT OR IGNORE INTO requests VALUES(?,?)',(request,pid))

    def finish(self,snapshot,correlation=None,visible=True):
        if not snapshot.terminal:raise ValueError('Only terminal snapshots can be archived')
        snapshot=ProcessSnapshot(**{**asdict(snapshot),'message':snapshot.message[:8000]})
        with self.db:
            self.db.execute('UPDATE executions SET snapshot=?,correlation=COALESCE(?,correlation),visible=?,updated=? WHERE pid=?',
              (json.dumps(asdict(snapshot)),correlation,int(visible),time.time(),snapshot.pid))

    def correlation(self,pid,correlation):
        with self.db:self.db.execute('UPDATE executions SET correlation=? WHERE pid=?',(correlation,pid))

    def pending(self,limit=32):
        return [dict(r) for r in self.db.execute('SELECT * FROM executions WHERE confirmed=0 AND snapshot IS NOT NULL ORDER BY updated,pid LIMIT ?',(limit,))]

    def acknowledge(self,pid):
        # Keep the compact identity/snapshot for late queries and deduplication.
        with self.db:self.db.execute('UPDATE executions SET confirmed=1 WHERE pid=?',(pid,))

    def defer(self,pid):
        with self.db:self.db.execute('UPDATE executions SET updated=? WHERE pid=?',(time.time(),pid))

    def close(self):
        if self.db is not None:
            self.db.close();self.db=None
        if self._temporary and self._temporary.exists():shutil.rmtree(self._temporary)

    def __del__(self):
        try:self.close()
        except Exception:pass


class ArchivedProcess:
    def __init__(self,row):
        if not row['snapshot']:raise RuntimeError('PROCESS_STATE_UNCERTAIN: previous host stopped before durable termination; reconcile before retry')
        self._snapshot=ProcessSnapshot(**json.loads(row['snapshot']))
        self.pid=self._snapshot.pid

    def snapshot(self):return self._snapshot
    async def start(self):return None
    async def wait(self):return self._snapshot
    async def signal(self,name,grace_seconds):return self._snapshot
    def release(self):return None
