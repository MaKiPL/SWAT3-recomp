"""DirectShow compatibility adapter for local GOG movies."""
from contextlib import ExitStack
from fractions import Fraction
import json
import os
from queue import Empty, Full, Queue
import shutil
import subprocess
from threading import Event, Thread
from time import monotonic, sleep

from audio import PCMOutput
import dd
import vfs


def wide_path(memory, address):
    if not 0 < address < len(memory) - 1:
        return None
    limit = min(address + 4096, len(memory) - 1)
    for end in range(address, limit, 2):
        if memory[end:end + 2] == b"\0\0":
            try:
                return bytes(memory[address:end]).decode("utf-16le").encode("cp1252")
            except UnicodeError:
                return None
    return None


class Decoder:
    """Bounded pipe reader. AppKit stays on the calling thread."""

    def __init__(self, command, size):
        self.process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        self.chunks = Queue(maxsize=4)
        self.stop = Event()
        self.thread = Thread(target=self.read, args=(size,), daemon=True)
        self.thread.start()

    def publish(self, chunk):
        while not self.stop.is_set():
            try:
                self.chunks.put(chunk, timeout=0.1)
                return True
            except Full:
                continue
        return False

    def read(self, size):
        try:
            while not self.stop.is_set():
                chunk = self.process.stdout.read(size)
                if chunk and not self.publish(chunk):
                    return
                if len(chunk) < size:
                    return
        except OSError:
            pass
        finally:
            self.publish(b"")

    def close(self):
        self.stop.set()
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.thread.join()
        self.process.stdout.close()


def movie_streams(probe, path):
    result = subprocess.run(
        [probe, "-v", "error", "-show_entries", "stream=codec_type,avg_frame_rate",
         "-of", "json", str(path)],
        capture_output=True, check=True, timeout=5,
    )
    streams = json.loads(result.stdout)["streams"]
    video = next(stream for stream in streams if stream["codec_type"] == "video")
    rate = Fraction(video["avg_frame_rate"])
    if not 0 < rate <= 120:
        raise ValueError("Unsupported movie frame rate")
    return rate, any(stream["codec_type"] == "audio" for stream in streams)


def play(path, output=None):
    if not path or os.getenv("SWAT_ISOLATE") or os.getenv("SWAT_TEST_EVENTS"):
        return
    ffmpeg, probe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not probe:
        print("Movie playback requires ffmpeg and ffprobe.", flush=True)
        return
    import screen

    path = path.resolve()
    try:
        rate, has_audio = movie_streams(probe, path)
        width, height = dd.mode
        period = float(1 / rate)
        frame_size = 2 * width * height
        decode = [ffmpeg, "-nostdin", "-v", "error", "-threads", "1",
                  "-filter_threads", "1", "-i", str(path)]
        filters = (
            f"fps={rate}:start_time=0,"
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
        )
        with ExitStack() as cleanup:
            video = Decoder(
                decode + ["-map", "0:v:0", "-an", "-vf", filters, "-pix_fmt", "rgb565le",
                          "-f", "rawvideo", "pipe:1"],
                frame_size,
            )
            cleanup.callback(video.close)
            audio = None
            if has_audio:
                if output is None:
                    try:
                        output = PCMOutput()
                    except OSError as error:
                        print(f"Movie audio unavailable: {error}", flush=True)
                    else:
                        cleanup.callback(output.close)
                if output:
                    audio = Decoder(
                        decode + ["-map", "0:a:0", "-vn", "-af", "aresample=async=1:first_pts=0",
                                  "-f", "s16le", "-ac", str(output.channels), "-ar", str(output.rate), "pipe:1"],
                        4096,
                    )
                    cleanup.callback(audio.close)
                    output.pause(True)
                    output.clear()
                    cleanup.callback(output.pause, False)
                    cleanup.callback(output.clear)
            screen.lib.set_relative_mouse(0, 0, 0)
            present_movie(screen, video, audio, output, width, height, period)
    except (OSError, ValueError, KeyError, StopIteration, ZeroDivisionError, subprocess.SubprocessError) as error:
        print(f"Could not play movie: {error}", flush=True)


def present_movie(screen, video, audio, output, width, height, period):
    import ctypes as C

    event = (C.c_int * 3)()
    frame = None
    start = None
    number = 0
    audio_done = audio is None
    video_done = False
    while True:
        for _ in range(32):
            result = screen.lib.poll_event(event)
            if result < 0:
                screen.events.append((18, 0, 0))
                return
            if not result:
                break
            if event[0] in (256, 513, 516):
                return

        if not audio_done and output.queued_bytes < 8192:
            try:
                pcm = audio.chunks.get_nowait()
            except Empty:
                pass
            else:
                if pcm:
                    output.queue(pcm)
                else:
                    audio_done = True

        if frame is None and not video_done:
            try:
                frame = video.chunks.get_nowait()
            except Empty:
                pass
            else:
                video_done = not frame
                if frame and len(frame) != 2 * width * height:
                    raise ValueError("Incomplete decoded movie frame")
                if video_done and start is None:
                    raise ValueError("No decoded movie frames")

        now = monotonic()
        if frame and (start is None or now >= start + number * period):
            first = start is None
            if first or now < start + (number + 1) * period:
                if screen.lib.frame(frame, width, height) < 0:
                    raise OSError("Metal could not display a movie frame")
            if first:
                start = monotonic()
                if audio:
                    output.pause(False)
            number += 1
            frame = None
            continue
        if video_done and audio_done and now >= start + number * period:
            if audio is None or not output.queued_bytes:
                return
        sleep(0.003)


source = None

def setup(wr,imports):
    for k in range(24):
        wr(0x44000+4*k,0x38400+4*k)
        imports[0x38400+4*k]='Movie'+str(k)
    for k in range(8):wr(0x44100+16*k,0x44000)
def call(name,ret,arg,back,wr,rd,put,memory,game,audio_output=None):
    global source
    def obj(i):return 0x44100+16*i
    if name=='CoCreateInstance':
        if ret!=0x57befd:return back(0x80040154,5)
        source = None
        wr(arg(5),obj(0));return back(0,5)
    k=int(name[5:])
    if k==0:
        if arg(2)==0x66b8f0:
            dd.desc(wr,put,0x45000,96,128)
            wr(0x45000+104,0x840)
            target=dd.create(rd,wr,0x45000)
        else:target=obj(2 if arg(2)==0x66b920 else 5)
        wr(arg(3),target);return back(0,3)
    if k in (1,2):return back(1,1)
    if k==4:wr(arg(3),obj(1));return back(0,3)
    if k==13:
        if arg(1)==obj(0):wr(arg(2),obj(4));return back(0,2)
        wr(arg(5),obj(3));return back(0,5)
    if k==8:wr(arg(2),obj(6));return back(0,3)
    if k==6:
        n=rd(obj(3)+4)
        wr(obj(3)+4,0)
        return back(0 if n else 1,5)
    if k==16:
        name = wide_path(memory,arg(2))
        path = vfs.resolve(game,name) if name else None
        source = path if path and path.suffix.lower()==".avi" and path.is_file() else None
    if k==7 and arg(2):
        play(source,audio_output)
        wr(obj(3)+4,1)
    return back(0,{7:2,9:2,12:4,14:5,15:5,16:3}[k])
