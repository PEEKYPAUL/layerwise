"""The fix engine: builds candidates in worker processes so the window stays alive, and uses the spare cores.

OpenCascade holds Python's interpreter lock for the whole of a boolean (measured 29/10/2026: a 2.5 s fuse let the
main thread run for 0.5 s in all), so a thread cannot keep the window painting and Windows soon calls it "Not
Responding". A second process can. The frozen app re-launches itself as the worker (see
`multiprocessing.freeze_support()` in app.py).

There are two engines, each with a worker process of its own running `_serve`:

  FixEngine          what the user is waiting for: one job, and the caller pumps the pipe behind a please-wait box.
  BackgroundEngine   what the user will probably ask for next (0.6.16, Paul, 14/12/2026: "the software feels a bit
                     slow ... are we only using 1 CPU core?"). While a preview is on the card, it runs every check
                     on that preview's model and builds the next card's preview, on other cores; the window polls
                     it from a timer and never waits for it unless what it is building is the very thing now asked
                     for. Everything it does is a guess that can be thrown away.

A worker keeps the last few models it has seen, by their uid. The model a job starts from is nearly always one it
built itself a moment ago (the candidate that was applied), so it is not sent again. When it is not there the
window sends it whole: the solid in the kernel's binary format and the mesh that was already made of it, so the
worker neither reads a text file nor meshes a quarter of a million triangles again (that was 7.5 s of a 20 s
preview on the trim; the binary file is a fifth of a second each way).

Messages to a worker: {"have": uid} -> ("have", bool); a build job -> ("stage", text)... ("result", {...});
{"checks": uid, "rules": [...]} -> ("check", (uid, rule id, RuleResult))... ("checks_done", uid). A job for a model
the worker does not hold and was not sent comes back ("need", uid).

The headless checks (tests/check_fix.py) keep calling build_candidate() directly; only the window goes through here.
"""
from __future__ import annotations

import multiprocessing as mp
import os
import tempfile
import time
from pathlib import Path

import numpy as np

from layerwise.fix.base import Candidate, FixOption, Target
from layerwise.model import LoadedModel
from layerwise.rules.base import PrinterProfile


def _brep_write(shape, path: str) -> None:
    """The solid to a file, in the kernel's BINARY format: with its triangulation, in a fifth of a second for the
    trim, where the text format took two (and one more to read back): three seconds of every preview."""
    try:
        from OCP.BinTools import BinTools
        (getattr(BinTools, "Write_s", None) or BinTools.Write)(shape, path)
    except ImportError:  # pragma: no cover (a kernel without BinTools)
        from OCP.BRepTools import BRepTools
        (getattr(BRepTools, "Write_s", None) or BRepTools.Write)(shape, path)


def _brep_read(path: str):
    from OCP.TopoDS import TopoDS_Shape
    shape = TopoDS_Shape()
    try:
        from OCP.BinTools import BinTools
        ok = (getattr(BinTools, "Read_s", None) or BinTools.Read)(shape, path)
    except ImportError:  # pragma: no cover
        from OCP.BRep import BRep_Builder
        from OCP.BRepTools import BRepTools
        ok = (getattr(BRepTools, "Read_s", None) or BRepTools.Read)(shape, path, BRep_Builder())
    if ok is False or shape.IsNull():
        raise ValueError(f"could not read {path}")
    return shape


KEEP = 4      # models a worker keeps: the one in the window, the candidates on its card, the one before


def pack_model(model: LoadedModel, brep: str) -> dict:
    """A model for a worker that does not hold it: the solid written to `brep`, and the mesh already made of it."""
    _brep_write(model.shape, brep)
    return {"brep": brep, "path": str(model.path), "vertices": np.asarray(model.mesh.vertices),
            "faces": np.asarray(model.mesh.faces), "face_ids": np.asarray(model.face_ids), "face_info": model.faces,
            "notes": list(model.load_notes)}


def _unpack_model(pack: dict) -> LoadedModel:
    import trimesh
    from layerwise.model.step_loader import seed_faces
    shape = _brep_read(pack["brep"])
    mesh = trimesh.Trimesh(vertices=pack["vertices"], faces=pack["faces"], process=False)
    model = LoadedModel(path=Path(pack["path"]), mesh=mesh, kind="brep", face_ids=pack["face_ids"],
                        faces=pack["face_info"], load_notes=list(pack.get("notes", [])), shape=shape)
    seed_faces(shape, mesh, model.face_ids, model.faces)     # so a fix's result re-reads only the faces it changed
    try:
        os.remove(pack["brep"])
    except OSError:
        pass
    return model


def _serve(conn) -> None:
    """A worker: one job at a time, for ever."""
    try:
        os.environ.setdefault("LAYERWISE_WORKER", "1")
        import uuid
        from collections import OrderedDict
        from layerwise.fix.base import build_candidate, options_for
        from layerwise.rules import ALL_RULES
        from layerwise.rules.base import result_key, run_rule
        rules = {r.id: r for r in ALL_RULES}
        models: "OrderedDict[str, LoadedModel]" = OrderedDict()
    except Exception as exc:  # pragma: no cover
        conn.send(("fatal", f"the fix engine could not start ({exc})"))
        return
    conn.send(("ready", None))

    # Jobs are taken off the pipe by a thread of their own, into a queue. Without it the two ends can stop each
    # other for good: the window sending a job (a whole model: megabytes) while this worker is sending it a
    # trailing check, each waiting for the other to read (the tutorial's Do it for me hung that way, 14/12/2026).
    # With it this end is always reading, so the window's send always goes through.
    import queue
    import threading
    jobs: "queue.Queue" = queue.Queue()

    def reader() -> None:
        while True:
            try:
                job = conn.recv()
            except (EOFError, OSError):
                jobs.put(None)
                return
            jobs.put(job)
            if job is None:
                return

    threading.Thread(target=reader, daemon=True, name="jobs").start()

    def model_of(job: dict):
        uid = job.get("uid") or job.get("checks")
        model = models.get(uid)
        if model is None and job.get("model") is not None:
            conn.send(("stage", "Loading the solid"))
            model = _unpack_model(job["model"])
            model.uid = uid
            models[uid] = model
        if model is not None:
            models.move_to_end(uid)
            while len(models) > KEEP:
                models.popitem(last=False)
        return model

    while True:
        job = jobs.get()
        if job is None:
            return
        if "have" in job:
            conn.send(("have", job["have"] in models))
            continue
        try:
            model = model_of(job)
            if model is None:
                conn.send(("need", job.get("uid") or job.get("checks")))
                continue
            profile: PrinterProfile = job["profile"]
            if "checks" in job:
                for rid in job["rules"]:
                    try:
                        conn.send(("check", (job["checks"], rid, run_rule(rules[rid], model, profile))))
                    except Exception:
                        pass                                   # the window runs that one itself when it needs it
                conn.send(("checks_done", job["checks"]))
                continue
            target: Target = job["target"]
            opt = next((o for o in options_for(target, profile) if o.id == job["option"]), None)
            if opt is None:
                raise ValueError("the option is not offered for this finding")
            conn.send(("stage", f"Working in the kernel: {opt.label.lower()}"))
            t0 = time.perf_counter()
            cand = build_candidate(model, target, opt, job["params"], rules[job["rule"]], profile, None)
            kernel_s = time.perf_counter() - t0
            out = {"ok": cand.ok, "passes": cand.passes, "verdict": cand.verdict, "error": cand.error, "seconds": kernel_s}
            if cand.ok:
                conn.send(("stage", "Handing the result back"))
                m = cand.model
                m.uid = uuid.uuid4().hex
                models[m.uid] = m
                while len(models) > KEEP:
                    models.popitem(last=False)
                out_path = job["out"]
                _brep_write(m.shape, out_path)
                key = result_key(job["rule"], profile)
                out.update(brep=out_path, uid=m.uid, vertices=np.asarray(m.mesh.vertices), faces=np.asarray(m.mesh.faces),
                           face_ids=m.face_ids, face_info=m.faces, notes=list(m.load_notes),
                           results={job["rule"]: m.cache[key]} if key in m.cache else {})
            conn.send(("result", out))
            if cand.ok and job.get("trail"):
                # Nothing else to do until the next job: run the other checks on the model just made, so that
                # Apply does not have to (the window takes them as they come). Stop the moment a job arrives.
                for rid in job["trail"]:
                    if not jobs.empty():
                        break
                    try:
                        conn.send(("check", (cand.model.uid, rid, run_rule(rules[rid], cand.model, profile))))
                    except (BrokenPipeError, EOFError, OSError):
                        raise
                    except Exception:
                        pass
                else:
                    conn.send(("checks_done", cand.model.uid))
        except (BrokenPipeError, EOFError, OSError):
            raise
        except Exception as exc:
            conn.send(("result", {"ok": False, "passes": None, "verdict": f"The fix engine failed ({exc}).", "error": str(exc)}))


def _serve_quietly(conn) -> None:
    """The process's entry: `_serve`, ending without a traceback when the window closes the pipe under it."""
    try:
        _serve(conn)
    except (BrokenPipeError, EOFError, OSError, KeyboardInterrupt):
        pass


def _candidate(model: LoadedModel, target: Target, option: FixOption, params: dict, out: dict,
               profile: PrinterProfile | None = None) -> Candidate:
    """The Candidate from a worker's result: the new LoadedModel is built from what it sent, nothing is meshed."""
    import trimesh
    from layerwise.rules.base import result_key
    cand = Candidate(target, option, dict(params), passes=out.get("passes"), verdict=out.get("verdict", ""),
                     error=out.get("error", ""))
    if not out.get("ok"):
        return cand
    shape = _brep_read(out["brep"])
    mesh = trimesh.Trimesh(vertices=out["vertices"], faces=out["faces"], process=False)
    cand.shape = shape
    cand.model = LoadedModel(path=model.path, mesh=mesh, kind="brep", face_ids=out["face_ids"],
                             faces=out["face_info"], load_notes=out.get("notes", []), shape=shape)
    if out.get("uid"):
        cand.model.uid = out["uid"]              # that worker has this very model: its next fix starts from it there
    if profile is not None:
        for rid, res in (out.get("results") or {}).items():
            cand.model.cache[result_key(rid, profile)] = res      # the check the verdict came from: not run again here
    try:
        os.remove(out["brep"])
    except OSError:
        pass
    return cand


class _Worker:
    """A worker process and the pipe to it."""

    name = "layerwise-fix"

    def __init__(self) -> None:
        self._ctx = mp.get_context("spawn")
        self._proc = None
        self._conn = None
        self._ready = False
        self._trail: dict = {}
        self._tmp = Path(tempfile.gettempdir()) / "layerwise-fix"
        self._tmp.mkdir(parents=True, exist_ok=True)
        self._n = 0

    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.is_alive()

    def spawn(self) -> None:
        """Start the worker process without waiting for it (it takes a couple of seconds to load the kernel)."""
        if self.alive:
            return
        self._ready = False
        self._conn, child = self._ctx.Pipe()
        self._proc = self._ctx.Process(target=_serve_quietly, args=(child,), daemon=True, name=self.name)
        self._proc.start()
        child.close()

    def shutdown(self) -> None:
        self._trail = {}
        if self._conn is not None:
            try:
                self._conn.send(None)
            except Exception:
                pass
            self._conn.close()
            self._conn = None
        if self._proc is not None:
            if self._proc.pid is not None:
                self._proc.join(0.5)
                if self._proc.is_alive():
                    self._proc.kill()
            self._proc = None
        self._ready = False

    def _stem(self) -> str:
        self._n += 1
        return str(self._tmp / f"{self.name}{os.getpid()}_{self._n}")


class FixEngine(_Worker):
    """What the user is waiting for. `run()` blocks the caller but pumps `tick` so a dialog can animate and cancel."""

    _trail: dict = {}
    _busy = False

    def start(self, tick=None) -> None:
        self.spawn()
        while not self._ready:
            if self._conn.poll(0.05):
                kind, payload = self._conn.recv()
                if kind == "ready":
                    self._ready = True
                    return
                if kind == "fatal":
                    self.shutdown()
                    raise RuntimeError(payload)
            if tick is not None and tick("Starting the fix engine (first time only)") is False:
                self.shutdown()
                raise InterruptedError("cancelled")
            if not self.alive:
                raise RuntimeError("the fix engine stopped before it was ready")

    def _trailing(self, kind: str, payload) -> bool:
        """A check the worker ran on a model it made, after handing that model back (see `_serve`): keep it on
        the model. True when the message was one of those."""
        if kind == "check":
            uid, rid, res = payload
            entry = self._trail.get(uid)
            if entry is not None:
                from layerwise.rules.base import result_key
                entry["model"].cache.setdefault(result_key(rid, entry["profile"]), res)
                need = entry.get("need")
                if need is not None and entry.get("then") is not None and all(
                        result_key(r, entry["profile"]) in entry["model"].cache for r in need):
                    fn, entry["then"] = entry["then"], None      # the checks it was waiting for are in: do not wait for the rest
                    try:
                        fn()
                    except Exception:
                        pass
            return True
        if kind == "checks_done":
            entry = self._trail.pop(payload, None)
            if entry is not None and entry.get("then") is not None:
                try:
                    entry["then"]()
                except Exception:
                    pass
            return True
        return False

    def then(self, model: LoadedModel, fn, need: list[str] | None = None) -> bool:
        """Call `fn()` once the worker has run the trailing checks on this model: all of them, or as soon as
        those in `need` are in (False: it is not doing that, or has already finished)."""
        entry = self._trail.get(model.uid)
        if entry is None:
            return False
        entry["then"], entry["need"] = fn, need
        return True

    @property
    def trailing(self) -> bool:
        return bool(self._trail)

    def drain(self) -> None:
        """Take whatever trailing checks have arrived. Never blocks (the window's timer, and before an Apply)."""
        if self._conn is None or not self._ready or self._busy:
            return                                     # (while run() is waiting, the pipe's messages are its own: the
        try:                                           # timer reaching here through the wait box took its answer)
            while self._conn.poll(0):
                self._trailing(*self._conn.recv())
        except (EOFError, OSError):
            self._trail = {}

    def _wait(self, want: str, tick, stage: str):
        """Pump the pipe until a message of this kind arrives: (payload, None), or (None, why) when the worker
        stops or the user cancels."""
        while True:
            if self._conn.poll(0.05):
                kind, payload = self._conn.recv()
                if kind == "stage":
                    stage = payload
                elif kind == want:
                    return payload, None
                else:
                    self._trailing(kind, payload)
            elif not self.alive:
                self.shutdown()
                return None, "stopped"
            if tick is not None and tick(stage) is False:
                self.shutdown()
                return None, "cancelled"

    def run(self, model: LoadedModel, target: Target, option: FixOption, params: dict, rule_id: str,
            profile: PrinterProfile, tick=None, trail: list[str] | None = None) -> Candidate:
        """Build one candidate in the worker. `tick(stage_text)` is called every 50 ms; returning False cancels
        (the worker is killed and restarted next time). `trail`: checks for the worker to run on the candidate's
        model afterwards, while it has nothing else to do (`drain`, `then`)."""
        self._busy = True
        try:
            return self._run(model, target, option, params, rule_id, profile, tick, trail)
        finally:
            self._busy = False

    def _run(self, model, target, option, params, rule_id, profile, tick, trail) -> Candidate:
        self.start(tick)
        self._trail = {}                               # a new job stops whatever was trailing
        stem = self._stem()
        pack = None
        self._conn.send({"have": model.uid})
        have, why = self._wait("have", tick, "Working in the kernel")
        if why is None and not have:
            if tick is not None:
                tick("Sending the solid to the fix engine")
            pack = pack_model(model, stem + ".brep")
        out = None
        if why is None:
            self._conn.send({"uid": model.uid, "model": pack, "out": stem + "_out.brep", "target": target,
                             "option": option.id, "params": dict(params), "rule": rule_id, "profile": profile,
                             "trail": [r for r in (trail or []) if r != rule_id]})
            out, why = self._wait("result", tick, "Working in the kernel")
        if why == "cancelled":
            return Candidate(target, option, dict(params), verdict="Cancelled.", error="cancelled")
        if why is not None:
            return Candidate(target, option, dict(params), verdict="The fix engine stopped unexpectedly.",
                             error="engine stopped")
        cand = _candidate(model, target, option, params, out, profile)
        if cand.ok and trail:
            self._trail = {cand.model.uid: {"model": cand.model, "profile": profile, "then": None}}
        return cand

    _candidate = staticmethod(_candidate)


class BackgroundEngine(_Worker):
    """What the user will probably ask for next, worked out on other cores while they look at the card.

    Tasks are queued and run one at a time; `poll()` (the window's timer) passes results to their callbacks.
    Nothing here is waited for unless `wait()` is called for a task, and `cancel_all()` forgets every task: the
    one the worker is in the middle of runs to its end and its result is dropped."""

    name = "layerwise-ahead"

    def __init__(self) -> None:
        super().__init__()
        self._queue: list[dict] = []
        self._current: dict | None = None
        self._has: set[str] = set()                # uids this worker has been sent (it may have let one go: "need")

    # ---- what to do
    def checks(self, model: LoadedModel, rule_ids: list[str], profile: PrinterProfile, on_result, on_done=None) -> dict:
        """Run these checks on the model; `on_result(rule id, RuleResult)` as each finishes, then `on_done()`."""
        return self._add({"kind": "checks", "model": model, "rules": list(rule_ids), "profile": profile,
                          "on_result": on_result, "on_done": on_done})

    def build(self, model: LoadedModel, target: Target, option: FixOption, params: dict, rule_id: str,
              profile: PrinterProfile, on_done) -> dict:
        """Build a candidate; `on_done(Candidate)` when it is there."""
        return self._add({"kind": "build", "model": model, "target": target, "option": option, "params": dict(params),
                          "rule": rule_id, "profile": profile, "on_done": on_done})

    def _add(self, task: dict) -> dict:
        task.update(done=False, dead=False, sent=False)
        self._queue.append(task)
        self.spawn()
        return task

    def cancel_all(self) -> None:
        for task in self._queue:
            task["dead"] = True
        self._queue = []
        if self._current is not None:
            self._current["dead"] = True

    @property
    def idle(self) -> bool:
        return self._current is None and not self._queue

    # ---- the pump
    def spawn(self) -> None:
        if not self.alive:
            self._has = set()
            if self._current is not None:              # the worker died under a task: that task is lost
                self._current["done"] = True
                self._current = None
        super().spawn()

    def poll(self) -> None:
        """Take what the worker has sent, hand results on, start the next task. Never blocks."""
        if self._conn is None:
            return
        try:
            while self._conn.poll(0):
                kind, payload = self._conn.recv()
                self._on_message(kind, payload)
        except (EOFError, OSError):
            self.shutdown()
            if self._current is not None:
                self._current["done"] = True
                self._current = None
            return
        if self._ready and self._current is None and self._queue:
            self._current = self._queue.pop(0)
            self._send(self._current, force=False)

    def _send(self, task: dict, force: bool) -> None:
        model = task["model"]
        stem = self._stem()
        pack = None
        if force or model.uid not in self._has:
            pack = pack_model(model, stem + ".brep")
            self._has.add(model.uid)
        if task["kind"] == "checks":
            self._conn.send({"checks": model.uid, "model": pack, "rules": task["rules"], "profile": task["profile"]})
        else:
            self._conn.send({"uid": model.uid, "model": pack, "out": stem + "_out.brep", "target": task["target"],
                             "option": task["option"].id, "params": task["params"], "rule": task["rule"],
                             "profile": task["profile"]})

    def _on_message(self, kind: str, payload) -> None:
        task = self._current
        if kind == "ready":
            self._ready = True
        elif kind == "fatal":
            self.shutdown()
        elif task is None:
            return
        elif kind == "need":
            self._send(task, force=True)               # the worker let that model go: send it again
        elif kind == "check":
            uid, rid, res = payload
            if not task["dead"] and task["kind"] == "checks" and uid == task["model"].uid:
                task["on_result"](rid, res)
        elif kind == "checks_done":
            self._finish(task, None)
        elif kind == "result":
            cand = None
            if task["kind"] == "build":
                try:
                    cand = _candidate(task["model"], task["target"], task["option"], task["params"], payload, task["profile"])
                    if cand.ok:
                        self._has.add(cand.model.uid)
                except Exception:
                    cand = None
            self._finish(task, cand)

    def _finish(self, task: dict, cand) -> None:
        self._current = None
        task["done"] = True
        task["candidate"] = cand
        if task["dead"]:
            return
        try:
            if task["kind"] == "build":
                task["on_done"](cand)
            elif task.get("on_done") is not None:
                task["on_done"]()
        except Exception:
            pass

    def wait(self, task: dict, tick=None) -> bool:
        """Pump until this task is done (the user has just asked for the very thing it is building). False if
        the user cancels or the worker stops; the task then counts as lost."""
        while not task["done"]:
            if task["dead"] or (not self.alive and self._conn is None):
                return False                             # (a cancelled task is never run: do not wait for it)
            self.poll()
            if task["done"]:
                break
            if not self.alive:
                self.shutdown()
                task["done"] = True
                return False
            if tick is not None and tick("Finishing the preview that was started ahead") is False:
                task["dead"] = True
                return False
            time.sleep(0.02)
        return not task["dead"]
