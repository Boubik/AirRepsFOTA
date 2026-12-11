"""Optional macOS IOBluetooth RFCOMM backend; no automatic device connection.

Only the existing selected read-only TWS profiles can be sent. PyObjC and
IOBluetooth are loaded only on explicit use. Synchronous OS open/write
calls may block beyond the requested timeout.
"""
import time
from collections import deque
from airreps.airreps_fota import require,QUERIES,TWS_SEQUENCE
from airreps.outbound_policy import validate


class MacTransport:
    def __init__(self,address,channel,timeout):
        try:
            import IOBluetooth
            from Foundation import NSObject,NSRunLoop,NSDate,NSData
        except ImportError as exc:
            raise RuntimeError('Install optional pyobjc-framework-IOBluetooth') from exc
        self.loop=NSRunLoop.currentRunLoop()
        self.date=NSDate
        self.data=NSData
        self.channel=None
        self.delegate=None
        queue=deque()
        state={'closed':False,'bytes':0,'error':None}
        self.queue=queue
        self.state=state

        class AirRepsFotaClassicDelegate(NSObject):
            def rfcommChannelData_data_length_(self,source,ptr,length):
                try:
                    if not 0<length<=65539 or state['bytes']+length>65539:
                        raise ValueError('Classic callback buffer exceeds bound')
                    chunk=bytes(ptr[:length])
                    require(len(chunk)==length,'Classic callback length mismatch')
                    queue.append(chunk)
                    state['bytes']+=length
                except Exception as exc:
                    state['error']=exc

            def rfcommChannelClosed_(self,source):
                state['closed']=True

        device=IOBluetooth.IOBluetoothDevice.deviceWithAddressString_(address)
        require(device is not None and device.isPaired() and device.isConnected(),
                'Select an already paired and connected Classic device')
        self.delegate=AirRepsFotaClassicDelegate.alloc().init()
        status,ch=device.openRFCOMMChannelSync_withChannelID_delegate_(None,channel,self.delegate)
        self.channel=ch
        if status!=0 or ch is None or not ch.isOpen():
            self.close()
            raise ConnectionError('Unable to open selected RFCOMM channel')
        ch.setDelegate_(self.delegate)

    def send(self,raw,timeout):
        require(raw in tuple(QUERIES[n] for n in TWS_SEQUENCE) and validate(raw)=='diagnostic',
                'Classic outbound policy rejected')
        require(self.channel is not None and self.channel.isOpen() and not self.state['closed'],
                'RFCOMM channel not open')
        require(not self.queue and self.state['error'] is None,'Unsolicited or failed Classic callback')
        data=self.data.dataWithBytes_length_(raw,len(raw))
        status=self.channel.writeSync_length_(data,len(raw))
        require(status==0,'Classic write failed')

    def receive(self,timeout):
        deadline=time.monotonic()+timeout
        while True:
            if self.state['error'] is not None:
                raise self.state['error']
            if self.queue:
                chunk=self.queue.popleft()
                self.state['bytes']-=len(chunk)
                return chunk
            if self.state['closed'] or not self.channel.isOpen():
                return b''
            remaining=deadline-time.monotonic()
            if remaining<=0:
                raise TimeoutError('Classic reply deadline')
            self.loop.runUntilDate_(self.date.dateWithTimeIntervalSinceNow_(min(.05,remaining)))

    def close(self):
        if self.channel is not None:
            try:
                if self.channel.isOpen():
                    self.channel.closeChannel()
            finally:
                self.channel=None
