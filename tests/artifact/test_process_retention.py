import asyncio
from dataclasses import replace
from uuid import uuid4
import pytest

from odin.proc.image.manager import ProcessImageManager
from odin.proc.image.contracts import ProcessCommand,ProcessSnapshot
from odin.proc.image.control import ProcessImageControl
from odin.protocol.generated import remote_process_lifecycle_pb2 as wire


class Handle:
    def __init__(self,pid):self.pid=pid;self.done=False;self.released=False
    def snapshot(self):return ProcessSnapshot(self.pid,'Terminated' if self.done else 'Created',exit_code=0)
    async def start(self):self.done=True
    async def wait(self):return self.snapshot()
    async def signal(self,*args):self.done=True;return self.snapshot()
    def release(self):self.released=True

class Image:
    def __init__(self):self.starts=0
    def supports(self,c):return True
    async def create(self,c):self.starts+=1;return Handle(c.pid)

def command():return ProcessCommand('','test','example.whl')

def test_ten_thousand_periodic_executions_release_and_deduplicate(tmp_path):
    async def scenario():
        image=Image();manager=ProcessImageManager((image,),max_records=2,journal_path=tmp_path/'state.db')
        control=ProcessImageControl(manager);sent=[]
        async def send(kind,correlation,payload):sent.append(kind)
        session=control.session(send)
        first=None
        for i in range(10050):
            request=str(uuid4());handle=await manager.create(command(),request)
            if first is None:first=(request,handle.pid)
            await handle.start()
            control.started[handle.pid]=request;session._monitor(handle.pid,request)
            await asyncio.gather(*tuple(session._monitors.values()))
            await asyncio.sleep(0)
            assert len(manager._records)==0 and len(manager._requests)==0
            assert len(session._monitors)==0 and not control.started
        assert image.starts==10050
        duplicate=await manager.create(command(),first[0]);await duplicate.start()
        assert duplicate.pid==first[1] and image.starts==10050
        await session.close();await manager.close()
        restored=ProcessImageManager((image,),journal_path=tmp_path/'state.db')
        duplicate=await restored.create(command(),first[0]);await duplicate.start()
        assert duplicate.snapshot().terminal and image.starts==10050
        with pytest.raises(ValueError,match='different process'):
            await restored.create(replace(command(),name='changed'),first[0])
        await restored.close()
    asyncio.run(scenario())

def test_disconnect_keeps_terminal_receipt_queryable_and_replayable(tmp_path):
    async def scenario():
        image=Image();manager=ProcessImageManager((image,),journal_path=tmp_path/'state.db')
        request=str(uuid4());handle=await manager.create(command(),request);await handle.start()
        async def broken(*args):raise ConnectionError('lost acknowledgement')
        session=ProcessImageControl(manager).session(broken)
        with pytest.raises(ConnectionError):await session._report_termination(handle.pid,request)
        assert not manager._records and manager.journal.pending()[0]['pid']==handle.pid
        assert (await manager.get(handle.pid)).snapshot().terminal
        await session.close();await manager.close()
        restored=ProcessImageManager((image,),journal_path=tmp_path/'state.db')
        assert restored.journal.pending()[0]['correlation']==request
        assert (await restored.create(command(),request)).snapshot().terminal
        assert image.starts==1
        await restored.close()
    asyncio.run(scenario())

def test_unresolved_execution_after_restart_is_never_reexecuted(tmp_path):
    async def scenario():
        image=Image();manager=ProcessImageManager((image,),max_records=1,journal_path=tmp_path/'state.db')
        request=str(uuid4());handle=await manager.create(command(),request)
        with pytest.raises(RuntimeError,match='active'):manager.forget(handle.pid)
        with pytest.raises(RuntimeError,match='ACTIVE_CAPACITY'):await manager.create(command(),str(uuid4()))
        # Simulate abrupt host loss: durable identity survived but no terminal receipt.
        manager.journal.close()
        restored=ProcessImageManager((image,),journal_path=tmp_path/'state.db')
        with pytest.raises(RuntimeError,match='STATE_UNCERTAIN'):await restored.create(command(),request)
        assert image.starts==1
        await restored.close()
    asyncio.run(scenario())


def test_second_frame_for_same_active_pid_survives_retirement(tmp_path):
    async def scenario():
        image=Image();manager=ProcessImageManager((image,),journal_path=tmp_path/'state.db')
        a,b=str(uuid4()),str(uuid4());handle=await manager.create(command(),a)
        assert await manager.create(replace(command(),pid=handle.pid),b) is handle
        await handle.start();manager.archive(handle.pid)
        duplicate=await manager.create(command(),b)
        assert duplicate.pid==handle.pid and image.starts==1
        await manager.close()
    asyncio.run(scenario())
