"""The wheel speed loop as compiled code that MuJoCo calls once per physics step.

Upstream computes the wheel torques in Python before every 1 ms step. Leaving MuJoCo and coming back 20 times per control
tick costs more than the physics itself. MuJoCo has a hook for this, `mjcb_control`, which it calls in each step after it
knows the speeds and before it needs the torques; numba compiles the same few lines of arithmetic for it (no fast-math, so
the results are the same bits). The hook is global in a process, so it is only set during a call and guarded by a lock, and
the compiled code ignores every simulation but the one it was called for.
"""
from __future__ import annotations

import ctypes
import functools
import threading

import mujoco
import numpy as np

N = 4  # wheels


class WheelLoop:
    def __init__(self) -> None:
        from numba import carray, cfunc, types

        # Fixed memory shared with the compiled code: addresses and wheel indices, then speeds and limits.
        self.i, self.f = np.zeros(3 + 2 * N, dtype=np.int64), np.zeros(3 + 3 * N, dtype=np.float64)
        where_i, where_f, ni, nf = self.i.ctypes.data, self.f.ctypes.data, self.i.size, self.f.size
        self._point_i, self._point_f = ctypes.c_void_p(where_i), ctypes.c_void_p(where_f)
        ptr_i, ptr_f = _pointer(types.int64), _pointer(types.float64)

        @cfunc(types.void(types.intp, types.intp))
        def control(model, data):
            i = carray(ptr_i(where_i), ni)
            if data != i[0]:
                return
            f = carray(ptr_f(where_f), nf)
            qvel, ctrl = ptr_f(i[1]), ptr_f(i[2])
            step, limit, kp = f[0], f[1], f[2]
            for k in range(N):
                want, now = f[3 + k], f[3 + N + k]
                delta = want - now
                if delta > step:
                    now = now + step
                elif delta < -step:
                    now = now - step
                else:
                    now = want
                f[3 + N + k] = now
                t = kp * (now - qvel[i[3 + k]])
                t = limit if t > limit else -limit if t < -limit else t
                f[3 + 2 * N + k] = t
                ctrl[i[3 + N + k]] = t

        self._keep = control
        self.hook = control.ctypes
        self.lock = threading.Lock()

    def run(self, m, d, n: int, dof, act, wants, now, step: float, limit: float, kp: float):
        """`n` physics steps. Returns the slewed wheel speeds and the last torques."""
        with self.lock:
            self.i[:] = (d._address, d.qvel.ctypes.data, d.ctrl.ctypes.data, *dof, *act)
            self.f[:] = (step, limit, kp, *wants, *now, 0.0, 0.0, 0.0, 0.0)
            before = mujoco.get_mjcb_control()
            mujoco.set_mjcb_control(self.hook)
            try:
                mujoco.mj_step(m, d, nstep=n)
            finally:
                mujoco.set_mjcb_control(before)
            f = self.f.tolist()
        return f[3 + N: 3 + 2 * N], f[3 + 2 * N:]


def _pointer(kind):
    """Compiled cast of an address to a typed pointer."""
    from numba import types
    from numba.extending import intrinsic

    @intrinsic
    def cast(typingctx, address):
        def codegen(context, builder, signature, args):
            return builder.inttoptr(args[0], context.get_value_type(signature.return_type))

        return types.CPointer(kind)(types.intp), codegen

    return cast


@functools.lru_cache(maxsize=1)
def load() -> WheelLoop | None:
    """The compiled loop, or None where numba is not installed. Compiling takes about a second, once per process."""
    try:
        return WheelLoop()
    except ImportError:
        return None
