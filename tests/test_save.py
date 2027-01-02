"""Saving a recording must never hang or lose it:
- under the real app, Voidrec's standard input is a pipe from the launcher that it is always reading from; an ffmpeg that
  inherits it never ends (this froze "Saving the game..." for good);
- if the picture ends while the game is still on, it is started again and the parts are joined, keeping the timing;
- if the video cannot be finished, the raw recording is kept; if it is finished but cannot be used, the video is;
- an antivirus may have a file open at the wrong moment;
- League may stop answering, or the disk be very slow or full.

    py test_save.py pipe     # the first two
    py test_save.py kept     # the next two
    py test_save.py game     # the last one (without any: all)"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from common import PROJ, fresh_project

CHILD = "--under-launcher"
PARTS = sys.argv[1:] or ["pipe", "kept", "game"]


def record_like_the_app():
    """Runs in a child whose standard input is a pipe being read, like Voidrec under its launcher."""
    sys.path.insert(0, str(PROJ))
    from voidrec import capture
    from voidrec.ffmpegutil import probe
    threading.Thread(target=lambda: os.read(0, 1024), daemon=True).start()
    time.sleep(0.5)
    # ffmpeg only looks at its standard input in jobs longer than half a second: a long game's join is one, this
    # short clip's is not, so it is slowed down to the clip's own speed
    real_spawn = capture._spawn
    capture._spawn = lambda cmd, **kw: real_spawn([*cmd[:1], *(["-readrate", "1"] if "copy" in cmd else []), *cmd[1:]], **kw)
    cap = capture.Capture({}, PROJ / "rec-pipe")
    cap.start()
    assert cap.wait_for_picture(90), cap.problem
    time.sleep(1.5)
    out = cap.stop()
    assert out, cap.problem
    assert probe(out).get("duration", 0) > 1, probe(out)
    print("saved", flush=True)


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    if not ok:
        sys.exit(1)


def pipe():
    from voidrec import capture
    from voidrec.ffmpegutil import probe

    p = subprocess.Popen([sys.executable, __file__, CHILD], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    done = threading.Event()
    threading.Thread(target=lambda: (p.wait(), done.set()), daemon=True).start()
    finished = done.wait(40)
    if not finished:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    out = p.stdout.read()
    check(finished and p.returncode == 0 and "saved" in out, "saving ends while standard input is being read\n" + out)

    # the picture ends by itself (a clean exit of ffmpeg) -> a new part, same timeline
    cap = capture.Capture({"record_audio": False}, PROJ / "rec-parts")
    cap.start()
    check(cap.wait_for_picture(90), "recording started")
    time.sleep(2)
    first = cap._vproc
    first.stdin.write("q")
    first.stdin.flush()
    end = time.monotonic() + 20
    while len(cap.parts) < 2 and time.monotonic() < end:
        time.sleep(0.1)
    check(len(cap.parts) == 2, "the picture is started again after it ended")
    time.sleep(2)
    # (the estimate of when a part began only gets better, i.e. earlier, as ffmpeg reports on it: so compare the parts,
    # not with what was first estimated, which on a busy PC can be noticeably late)
    first_began, second_began = cap.parts[0][1], cap.parts[1][1]
    check(cap.rec_start == first_began and second_began - cap.rec_start > 1,
          f"video second 0 stays the first part's (the second began {second_began - cap.rec_start:.1f} s later)")
    length = time.monotonic() - cap.rec_start
    video = cap.stop()
    check(video is not None, f"the parts are joined ({cap.problem})")
    d = probe(video)["duration"]
    check(abs(d - length) < 1.0, f"the video is as long as the recording ({d:.1f} s of {length:.1f} s)")
    # (with the file's own times: rounded to 30 a second, as ffmpeg does by default here, two pictures can land on the same
    # tick where the second part begins between two ticks, and it complains about a video that is fine)
    r = subprocess.run([capture.find_ffmpeg(), "-v", "error", "-nostdin", "-i", str(video), "-fps_mode", "passthrough",
                        "-enc_time_base", "demux", "-f", "null", "-"], capture_output=True, text=True)
    check(r.returncode == 0 and not r.stderr.strip(), "the joined video decodes cleanly " + r.stderr[:300])
    check(sorted(f.name for f in (PROJ / "rec-parts").iterdir()) == ["video.mp4"], "the parts are removed")


def kept_all():
    from voidrec import capture, livejoin
    from voidrec.ffmpegutil import probe

    # joining fails -> nothing is deleted
    cap = capture.Capture({"record_audio": False}, PROJ / "rec-broken")
    cap.start()
    check(cap.wait_for_picture(90), "recording started")
    time.sleep(1)

    def broken(with_audio):
        raise capture.CaptureError("test")
    cap._mux = broken
    check(cap.stop() is None, "a failed join gives no video")
    game = PROJ / "rec-game"
    game.mkdir()
    kept = cap.keep(game)
    check(kept == ["video.mkv"] and (game / "video.mkv").stat().st_size > 0, f"the raw recording is kept ({kept})")

    # the video is finished, but the game cannot use it (League never said how far the game was): it is kept as well. (The raw recording is
    # gone by then, and so the video was deleted with its folder.)
    bound, real_bind = [], capture._bind_to_job
    capture._bind_to_job = lambda p: bound.append(p.args[-1]) or real_bind(p)
    cap = capture.Capture({"record_audio": False}, PROJ / "rec-unused")
    cap.start()
    check(cap.wait_for_picture(90), "recording started")
    time.sleep(1)
    check(cap.stop() == cap.final_file and cap.joined == "end", "the video is finished")
    check(str(cap.final_file) in bound, "the ffmpeg that joins it is tied to Voidrec: it ends with it, like the others")
    unused = PROJ / "rec-unused-kept"
    unused.mkdir()
    kept = cap.keep(unused)
    check(kept == ["video.mp4"] and probe(unused / "video.mp4").get("duration", 0) > 0.5 and not cap.dir.exists(), f"a finished video is kept, too ({kept})")

    # an antivirus looks at the video that was joined during the game, at the very moment it is to be renamed: that is waited for; and if it
    # does not let go of it, the video is joined once more from the raw files. (The game was then saved without a video.)
    capture.LIVE_JOIN_AFTER = 0.5
    real_finish = livejoin.LiveJoin.finish
    for lets_go, joined in ((0.5, "live"), (None, "end")):
        held = []

        def finish(self):
            done = real_finish(self)
            held.append(open(self.file, "rb"))
            if lets_go:
                threading.Timer(lets_go, held[0].close).start()
            return done
        livejoin.LiveJoin.finish = finish
        cap = capture.Capture({"record_audio": False}, PROJ / f"rec-held-{joined}")
        cap.start()
        check(cap.wait_for_picture(90), "recording started")
        end = time.monotonic() + 30
        while not cap.live_tried and time.monotonic() < end:
            time.sleep(0.05)
        time.sleep(1)
        video = cap.stop()
        check(video is not None and held and cap.joined == joined and probe(video).get("duration", 0) > 1,
              f"another program has the file open for {lets_go or 'more than two'} seconds: there is a video all the same (joined: {cap.joined})")
        held[0].close()


def game():
    """What can go wrong with a game's data and with its video. The real Session and recorder; only League and the filming are stood in for."""
    from voidrec import capture, config, session, status
    cfg = {**config.load_config(), "poll_interval": 0.05, "lost_grace_seconds": 0.5}
    lib = Path(cfg["library_dir"])
    session.clientresult.fill_in = lambda *a, **k: None
    me = {"summonerName": "Me", "championName": "Ahri"}

    class League:
        answers, events_work, polls = True, True, 10**9

        def all_game_data(self, connect=4.0):
            return {"activePlayer": me, "allPlayers": [me]}

        def game_stats(self, timeout=2.0):
            if not self.answers:
                raise OSError("no answer")
            self.polls -= 1
            if self.polls <= 0:
                self.stop.set()             # (Voidrec is quit)
            return {"gameTime": time.monotonic() - self.began}

        def events(self):
            if not self.events_work:
                raise OSError("404")
            return []

    def play(league, stop=None):
        """A game is recorded. Returns (its record, its video's place, the place for what has no game, what the user was told)."""
        league.stop, league.began = threading.Event(), time.monotonic()
        cap = capture.Capture(cfg, lib / ".recording" / "now")
        cap.dir.mkdir(parents=True)
        cap._rec_start = league.began

        def finished():
            cap.final_file.write_bytes(b"x" * 1000)
            cap.joined = "live"
            return cap.final_file
        cap.stop = lambda: (finished(), stop and stop())[0]
        status.clear_warning()
        s = session.Session(cfg, league, cap, stop=league.stop)
        s.run({"gameMode": "ARAM"})
        record = json.loads((PROJ / "library" / "games" / f"{s.id}.json").read_text(encoding="utf-8"))
        check(record["status"] == "complete" and not cap.dir.exists(), "the game is saved, and the recorder's folder is gone")
        return record, lib / f"{s.id}.mp4", lib / "unfinished" / s.id / "video.mp4", status.snapshot()["warning"] or ""

    def fails(error):
        def action(*a, **k):
            raise error
        return action

    # League's list of events cannot be read for the whole game (a patch has changed it, say): the recording goes on all the same
    league = League(); league.events_work, league.polls = False, 25
    g, video, kept, told = play(league)
    check(g["video"] and video.is_file() and g["events"] == [] and g["duration"] > 1 and not told,
          f"the events cannot be read: the game has its video, all {g['duration']} s of it, without events")
    # League answers nothing any more right after the start: nothing says where in the video the game begins
    league = League(); league.answers = False
    g, video, kept, told = play(league)
    check(g["video"] is None and kept.is_file() and told.endswith("What was recorded is in the games folder, under 'unfinished'."), f"League never answers: the finished video is kept: {told}")
    # looking at the finished video takes longer than it may: its length is looked up again when the game is opened
    league = League(); league.polls = 3
    real, session.probe = session.probe, fails(subprocess.TimeoutExpired("ffmpeg", 60))
    g, video, kept, told = play(league)
    session.probe = real
    check(g["video"] and g["video"]["file"] == video.name and g["video"]["size"] == 1000 and video.is_file() and g["video"]["duration"] is None and not told, f"a very slow disk: the game has its video: {g['video']}")
    # it does not fit into the games folder
    league = League(); league.polls = 3
    real, session.Session._store_video = session.Session._store_video, fails(OSError(28, "No space left on device"))
    g, video, kept, told = play(league)
    session.Session._store_video = real
    check(g["video"] is None and kept.is_file() and "games folder (No space left on device). What" in told, f"it cannot be stored: kept, and said: {told}")
    # ending the recording fails in a way nobody has thought of: the game's events are saved, and what was recorded stays
    league = League(); league.polls = 3
    g, video, kept, told = play(league, stop=fails(PermissionError(13, "Permission denied")))
    check(g["video"] is None and kept.is_file() and "could not be finished" in told, f"a bug while saving costs neither: {told}")

    # an antivirus has the finished video open when it is to go into the games folder: that is waited for; or it is copied
    s = session.Session.__new__(session.Session)
    s.library, s.game = lib, {}
    for lets_go in (0.3, None):
        src = lib / ".recording" / "held.mp4"
        src.write_bytes(b"y" * 1000)
        held, s.id = open(src, "rb"), f"held {lets_go}"
        if lets_go:
            threading.Timer(lets_go, held.close).start()
        dest = s._store_video(src)
        check(dest.read_bytes() == b"y" * 1000 and src.exists() != bool(lets_go), f"the video is open in another program ({lets_go or 'for good'}): it gets into the games folder")
        held.close()


def main():
    fresh_project()
    if "pipe" in PARTS:
        pipe()
    if "kept" in PARTS:
        kept_all()
    if "game" in PARTS:
        game()
    print("ALL OK")


if __name__ == "__main__":
    record_like_the_app() if CHILD in sys.argv else main()
