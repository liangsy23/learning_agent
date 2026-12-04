"""Resolve the installed instrumentation runner for the current Android package."""
import os
import re
import subprocess

APP_ID = "dev.learning.agent.lan"


def instrumentation_runner(device):
    result = subprocess.run(
        [os.getenv("ADB", "adb"), "-s", device, "shell", "pm", "list", "instrumentation"],
        capture_output=True, text=True, timeout=20, check=True,
    )
    candidates = re.findall(r"instrumentation:([^\s]+)\s+\(target=([^\s)]+)\)", result.stdout)
    matches = [runner for runner, target in candidates if target == APP_ID]
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected one installed test runner targeting {APP_ID}; install both "
            "app-debug.apk and app-debug-androidTest.apk on the dedicated test device."
        )
    return matches[0]
