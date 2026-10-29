"""The fix engine: builds candidates in a worker process so the window stays alive.

OpenCascade holds Python's interpreter lock for the whole of a boolean (measured 29/10/2026: a 2.5 s fuse let the
main thread run for 0.5 s in all), so a thread cannot keep the window painting and Windows soon calls it "Not
Responding". A second process can. The engine starts one lazily (the frozen app re-launches itself; see
`multiprocessing.freeze_support()` in app.py), keeps it alive between fixes, and talks to it over a pipe:

    job     the current solid as a .brep file in the temp folder, the Target, the option id, the parameters,
            the rule id and the printer profile (all plain Python and numpy, so they pickle)
    stages  ("stage", text) messages while it works, for the please-wait dialog
    result  ok / passes / verdict / error, plus the edited solid as a .brep file and its tessellation (vertices,
            triangles, face ids, face data), so the main process builds the new LoadedModel without meshing again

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
    from OCP.BRepTools import BRepTools
    (getattr(BRepTools, "Write_s", None) or BRepTools.Write)(shape, path)


def _brep_read(path: str):
    from OCP.BRep import BRep_Builder
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Shape
    shape = TopoDS_Shape()
    ok = (getattr(BRepTools, "Read_s", None) or BRepTools.Read)(shape, path, BRep_Builder())
    if ok is False:
        raise ValueError(f"could not read {path}")
    return shape


def _serve(conn) -> None:
    """The worker: one job at a time, for ever."""
    try:
        os.environ.setdefault("LAYERWISE_WORKER", "1")
        from layerwise.fix.base import build_candidate, options_for
        from layerwise.model.loader import model_from_shape
        from layerwise.rules import ALL_RULES
        rules = {r.id: r for r in ALL_RULES}
    except Exception as exc:  # pragma: no cover
        conn.send(("fatal", f"the fix engine could not start ({exc})"))
        return
    conn.send(("ready", None))
    while True:
        try:
            job = conn.recv()
        except (EOFError, OSError):
            return
        if job is None:
            return
        try:
            conn.send(("stage", "Loading the solid"))
            shape = _brep_read(job["brep"])
            model = model_from_shape(Path(job["path"]), shape)
            target: Target = job["target"]
            profile: PrinterProfile = job["profile"]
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
                out_path = job["brep"][:-5] + "_out.brep"
                _brep_write(cand.model.shape, out_path)
                m = cand.model
                out.update(brep=out_path, vertices=np.asarray(m.mesh.vertices), faces=np.asarray(m.mesh.faces),
                           face_ids=m.face_ids, face_info=m.faces, notes=list(m.load_notes))
            conn.send(("result", out))
        except Exception as exc:
            conn.send(("result", {"ok": False, "passes": None, "verdict": f"The fix engine failed ({exc}).", "error": str(exc)}))


class FixEngine:
    """Owns the worker process. `run()` blocks the caller but pumps `tick` so a dialog can animate and cancel."""

    def __init__(self) -> None:
        self._ctx = mp.get_context("spawn")
        self._proc = None
        self._conn = None
        self._tmp = Path(tempfile.gettempdir()) / "layerwise-fix"
        self._tmp.mkdir(parents=True, exist_ok=True)
        self._n = 0

    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.is_alive()

    def start(self, tick=None) -> None:
        if self.alive:
            return
        self._conn, child = self._ctx.Pipe()
        self._proc = self._ctx.Process(target=_serve, args=(child,), daemon=True, name="layerwise-fix")
        self._proc.start()
        child.close()
        while True:
            if self._conn.poll(0.05):
                kind, payload = self._conn.recv()
                if kind == "ready":
                    return
                if kind == "fatal":
                    self.shutdown()
                    raise RuntimeError(payload)
            if tick is not None and tick("Starting the fix engine (first time only)") is False:
                self.shutdown()
                raise InterruptedError("cancelled")
            if not self.alive:
                raise RuntimeError("the fix engine stopped before it was ready")

    def shutdown(self) -> None:
        if self._conn is not None:
            try:
                self._conn.send(None)
            except Exception:
                pass
            self._conn.close()
            self._conn = None
        if self._proc is not None:
            self._proc.join(0.5)
            if self._proc.is_alive():
                self._proc.kill()
            self._proc = None

    def run(self, model: LoadedModel, target: Target, option: FixOption, params: dict, rule_id: str,
            profile: PrinterProfile, tick=None) -> Candidate:
        """Build one candidate in the worker. `tick(stage_text)` is called every 50 ms; returning False cancels
        (the worker is killed and restarted next time)."""
        self.start(tick)
        self._n += 1
        brep = str(self._tmp / f"job{os.getpid()}_{self._n}.brep")
        if tick is not None:
            tick("Sending the solid to the fix engine")
        _brep_write(model.shape, brep)
        self._conn.send({"brep": brep, "path": str(model.path), "target": target, "option": option.id,
                         "params": dict(params), "rule": rule_id, "profile": profile})
        stage = "Working in the kernel"
        while True:
            if self._conn.poll(0.05):
                kind, payload = self._conn.recv()
                if kind == "stage":
                    stage = payload
                elif kind == "result":
                    return self._candidate(model, target, option, params, payload)
            elif not self.alive:
                self.shutdown()
                return Candidate(target, option, dict(params), verdict="The fix engine stopped unexpectedly.",
                                 error="engine stopped")
            if tick is not None and tick(stage) is False:
                self.shutdown()
                return Candidate(target, option, dict(params), verdict="Cancelled.", error="cancelled")

    @staticmethod
    def _candidate(model: LoadedModel, target: Target, option: FixOption, params: dict, out: dict) -> Candidate:
        import trimesh
        cand = Candidate(target, option, dict(params), passes=out.get("passes"), verdict=out.get("verdict", ""),
                         error=out.get("error", ""))
        if not out.get("ok"):
            return cand
        shape = _brep_read(out["brep"])
        mesh = trimesh.Trimesh(vertices=out["vertices"], faces=out["faces"], process=False)
        cand.shape = shape
        cand.model = LoadedModel(path=model.path, mesh=mesh, kind="brep", face_ids=out["face_ids"],
                                 faces=out["face_info"], load_notes=out.get("notes", []), shape=shape)
        for p in (out["brep"], out["brep"][:-9] + ".brep"):
            try:
                os.remove(p)
            except OSError:
                pass
        return cand
