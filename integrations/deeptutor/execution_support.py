"""Keep native numerical libraries within the native sandbox's memory limit."""
from dataclasses import replace
from functools import wraps


def install_exec_environment(service_class):
    original = service_class.run
    if getattr(original, "alan_numerical_threads", False):
        return

    @wraps(original)
    async def bounded_threads(self, request, *, user_id):
        # The runner intentionally inherits only PATH, so setting these on the
        # container itself would not reach numerical programs. Forward bounded
        # defaults in the actual native execution request, retaining all native
        # quotas, grants, workdir checks and memory/time limits.
        env = dict(request.env)
        for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
            env.setdefault(key, "1")
        return await original(self, replace(request, env=env), user_id=user_id)

    bounded_threads.alan_numerical_threads = True
    service_class.run = bounded_threads
