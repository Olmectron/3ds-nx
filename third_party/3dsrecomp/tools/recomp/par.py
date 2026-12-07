"""The recompiler's per-function work on every CPU: gen.py's Emitter.do_* run in other processes.

Finding the functions (Analyzer.discover) stays in one process: each function found changes where the others end. Everything after
it is one function at a time with the whole program's facts fixed, so the functions are dealt out in batches to whichever process
is free, and the results are handed back in the batches' order whichever process made them and whenever: the output doesn't depend
on how many processes there are or on which took what. Each process reads the program itself and decodes the functions it is
given (an instruction's decoding depends on the program alone), so nothing large crosses between processes but the C text.

A process keeps no instructions from one batch to the next. Decoded instructions are about 1 KB each in Python, a large game has
millions, and the PC that builds it has other things in its memory: holding them all in every process is what would be slow. The
price is decoding a function once for its facts and once more for its C.
"""
import multiprocessing
import multiprocessing.connection
import os
import pickle
import sys
import traceback
from collections import deque


class Local:
    """the same interface with no other process: the work is done as it is asked for"""

    def __init__(self, emitter):
        self.em = emitter

    def run(self, op, payloads):
        work = getattr(self.em, 'do_' + op)
        for p in payloads:
            yield work(p)

    def tell(self, op, payload):
        getattr(self.em, 'do_' + op)(payload)

    def close(self):
        pass


def serve(conn, gamedir, path):
    """A process's whole life: read the program, then answer ('program', ...) once and (op, payload) until told to stop (None)."""
    try:
        sys.path[:0] = [p for p in path if p not in sys.path]
        from . import gen
        from .image import Image
        img = Image(gamedir)
        em = None
        while True:
            msg = conn.recv()
            if msg is None:
                return
            op, payload = msg
            if op == 'program':
                keys, setjmp, abi, safe_ranges, flag_opt = payload
                an = gen.Analyzer(img, log=lambda *a: None)
                an.funcs = dict.fromkeys(keys, True)
                an.setjmp = set(setjmp)
                em = gen.Emitter(an, None)
                em.abi, em.safe_ranges, em.flag_opt = abi, safe_ranges, flag_opt
                conn.send((True, None))
            else:
                conn.send((True, getattr(em, 'do_' + op)(payload)))
                em.an.cache.clear()
    except (EOFError, KeyboardInterrupt):
        pass  # the main process went away
    except BaseException:
        try:
            conn.send((False, traceback.format_exc()))
        except OSError:
            pass


class Pool:
    def __init__(self, count, gamedir):
        ctx = multiprocessing.get_context('spawn')  # the same on every system: a process starts clean and reads the program itself
        self.conns, self.procs = [], []
        # (no more than 24: finding the functions is one process's work whatever the count, so more gain nothing, and Windows
        # waits on at most 64 things at once, two for each process here)
        for _ in range(min(count, 24)):
            here, there = ctx.Pipe()
            p = ctx.Process(target=serve, args=(there, os.path.abspath(gamedir), [os.path.abspath(p) for p in sys.path]), daemon=True)
            p.start()
            there.close()
            self.conns.append(here)
            self.procs.append(p)

    def gone(self, w):
        return RuntimeError('a recompiler process ended early (exit code %s)' % self.procs[w].exitcode)

    def answer(self, w):
        """what process w sends back; an error if it failed or is gone (its end of the pipe alone doesn't say so: a process that
        ends before it has taken the pipe over leaves it open)"""
        c, p = self.conns[w], self.procs[w]
        try:
            if c not in multiprocessing.connection.wait([c, p.sentinel]):
                raise self.gone(w)
            ok, value = c.recv()
        except (EOFError, OSError):
            raise self.gone(w) from None
        if not ok:
            raise RuntimeError('in a recompiler process:\n' + value)
        return value

    def give(self, w, data):
        try:
            self.conns[w].send_bytes(data)
        except OSError:
            raise self.gone(w) from None

    def tell(self, op, payload):
        """the same message to every process (the program's functions, the marks)"""
        data = pickle.dumps((op, payload), pickle.HIGHEST_PROTOCOL)
        for w in range(len(self.conns)):
            self.give(w, data)
        for w in range(len(self.conns)):
            self.answer(w)

    AHEAD = 4096  # a message this small can wait in a pipe (multiprocessing's pipes hold 8 KB on Windows)

    def run(self, op, payloads):
        """do_<op>(payload) for each payload, in the payloads' order. A process is sent its next payload while it works on one, so
        it never waits for this process, which is busy putting files together; only a small one, which the pipe holds: a larger
        one would have this process wait to send it while that one waits to send its answer."""
        waiting = [deque() for _ in self.conns]  # for each process: the payloads it has, the first being worked on
        done = {}
        msg = None
        given = out = 0
        while out < len(payloads):
            for depth in (1, 2):
                for w, q in enumerate(waiting):
                    if len(q) < depth and given < len(payloads):
                        if msg is None:
                            msg = pickle.dumps((op, payloads[given]), pickle.HIGHEST_PROTOCOL)
                        if depth == 1 or len(msg) <= self.AHEAD:
                            self.give(w, msg)
                            q.append(given)
                            given += 1
                            msg = None
            at_work = [w for w, q in enumerate(waiting) if q]
            ready = multiprocessing.connection.wait([self.conns[w] for w in at_work] + [self.procs[w].sentinel for w in at_work])
            for w in at_work:
                if self.conns[w] in ready or self.procs[w].sentinel in ready:
                    done[waiting[w].popleft()] = self.answer(w)
            while out in done:
                yield done.pop(out)
                out += 1

    def close(self):
        for c in self.conns:
            try:
                c.send(None)
            except OSError:
                pass
        for p in self.procs:
            p.join(10)
            if p.is_alive():
                p.terminate()
