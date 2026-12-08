import asyncio
from dataclasses import dataclass, field
import unittest
from execution_support import install_exec_environment


@dataclass
class Request:
    env: dict = field(default_factory=dict)
    memory_mb: int = 512


class ExecutionEnvironmentTest(unittest.TestCase):
    def test_native_identity_limits_and_existing_environment_are_preserved(self):
        class Native:
            async def run(self, request, *, user_id):
                return request, user_id
        install_exec_environment(Native)
        install_exec_environment(Native)
        original = Request(env={"PATH":"/existing", "OMP_NUM_THREADS":"2"})
        updated, actor = asyncio.run(Native().run(original, user_id="owned-user"))
        self.assertEqual(actor, "owned-user")
        self.assertEqual(updated.memory_mb, 512)
        self.assertEqual(updated.env, {"PATH":"/existing", "OMP_NUM_THREADS":"2", "OPENBLAS_NUM_THREADS":"1", "MKL_NUM_THREADS":"1"})
        self.assertEqual(original.env, {"PATH":"/existing", "OMP_NUM_THREADS":"2"})


if __name__ == "__main__":
    unittest.main()
