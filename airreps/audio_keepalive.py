"""Opt-in macOS audio activity experiment; no RACE power commands."""
from contextlib import contextmanager
import logging
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import wave


def make_audio(path):
    # 30 seconds of a quiet nonzero signal. No system volume changes.
    rate = 44100
    period = struct.pack('<' + 'h'*441, *(round(32*math.sin(2*math.pi*i/441*4)) for i in range(441)))
    with wave.open(str(path), 'wb') as f:
        f.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        f.writeframes(period*3000)


@contextmanager
def audio_keepalive(enabled):
    if not enabled:
        yield
        return
    if sys.platform != 'darwin':
        raise ValueError('Audio keepalive experiment requires macOS')
    with tempfile.TemporaryDirectory(prefix='airreps-audio-') as d:
        path = Path(d)/'keepawake.wav'
        make_audio(path)
        stop = threading.Event()
        logging.info('Experimental audio keepalive: select earbuds as macOS output manually; routing and effect unverified')
        def worker():
            while not stop.is_set():
                try:
                    child = subprocess.Popen(['/usr/bin/afplay', '-v', '0.1', str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    while not stop.wait(.2):
                        if child.poll() is not None: break
                    if child.poll() is None:
                        child.terminate()
                        try: child.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            child.kill(); child.wait()
                    elif child.returncode != 0:
                        logging.warning('Audio keepalive failed; backup continues without it')
                        return
                except OSError as exc:
                    logging.warning('Audio keepalive unavailable: %s', exc)
                    return
        thread = threading.Thread(target=worker, name='audio-keepalive', daemon=True)
        thread.start()
        try: yield
        finally:
            stop.set(); thread.join()
            logging.info('Audio keepalive stopped')
