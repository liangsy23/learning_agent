"""Replay a selected Android checkpoint on an explicitly selected ephemeral emulator."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from uuid import UUID

import httpx
from productivity_fixture import require_lab

APP = "dev.learning.agent.productivity"
ORIGIN = "http://127.0.0.1:8010"
NAMESPACE = "dev.learning.agent."
TESTS = {
    "storage": "LessonMarkDeviceTest",
    "capture": "ProductivityJourneyTest#recordTwoPagesAndAttach",
    "links": "ProductivityJourneyTest#openMatchingBookFromRecording",
    "lesson": "ProductivityJourneyTest#openDesktopMarkAndReturnToTextbook",
    "teaching": "ProductivityJourneyTest#verifyEarlierReasonAndReturnToNewCourse",
    "experiment": "ProductivityJourneyTest#verifyWebExperimentAndOpenSource",
    "echo": "ProductivityJourneyTest#moveFaultReadPulsesAndTransfer",
}


def verify_capture(adb, data, student):
    from productivity_boundary import logged_in

    receipt = json.loads(adb("exec-out", "run-as", APP, "cat", "cache/demo-capture-receipt.json"))
    recording = str(UUID(receipt["recording"]))
    expected = receipt["marks"]
    assert [mark["page"] for mark in expected] == [13, 14]
    with logged_in(data, student) as api:
        rows = api.get(f"classroom/lessons/{student['lesson']}/marks").raise_for_status().json()
        stored = [item for item in rows if item["recording_id"] == recording]
        assert len(stored) == len({mark["mark_id"] for mark in expected}) == 2
        for mark in expected:
            assert mark["material_id"] == mark["file_revision"] == student["files"]["slides"]
            assert any(all(row[k] == v for k, v in mark.items()) for row in stored)
        wav = api.get(f"classroom/recordings/{recording}/audio").raise_for_status().content
    assert wav[:4] == b"RIFF" and hashlib.sha256(wav).hexdigest() == receipt["sha256"]
    duration = (len(wav) - 44) / 32
    assert 0 < expected[0]["offset_ms"] <= expected[1]["offset_ms"] <= duration
    print("PASS emulator foreground service, unassigned to lesson, two pages and identical WAV")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoint", choices=TESTS)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument(
        "--install", action="store_true", help="Install separately built lab application and tests"
    )
    parser.add_argument("--avd", required=True)
    parser.add_argument(
        "--prepare-echo", action="store_true", help="Request a fresh echo card before the UI test"
    )
    args = parser.parse_args()
    if args.prepare_echo and args.checkpoint != "echo":
        parser.error("--prepare-echo requires the echo checkpoint")
    require_lab()
    serial = os.environ.get("ANDROID_SERIAL", "")
    if not re.fullmatch("emulator-[0-9]+", serial) or not __debug__:
        raise SystemExit("Select a disposable ANDROID_SERIAL=emulator-… and keep assertions enabled")

    def adb(*cmd, stdin=None):
        return subprocess.run(
            ["adb", "-s", serial, *cmd], stdin=stdin, check=True, capture_output=True, timeout=390
        ).stdout.decode(errors="replace")

    assert adb("emu", "avd", "name").splitlines()[0].strip() == args.avd
    assert adb("shell", "getprop", "sys.boot_completed").strip() == "1"
    capture = args.checkpoint == "capture"
    if capture:
        assert os.getenv("ALAN_SIMULATED_MIC") == "1", "Use a muted test emulator with no host audio"
        assert adb("shell", "getprop", "ro.kernel.qemu").strip() == "1"
    assert httpx.get(ORIGIN + "/health/ready", trust_env=False).raise_for_status().json()["status"] == "ready"
    if args.install:
        root = Path(__file__).resolve().parents[3] / "apps/android/app/build/outputs/apk"
        for apk, name in [
            (root / "debug/app-debug.apk", APP),
            (root / "androidTest/debug/app-debug-androidTest.apk", APP + ".test"),
        ]:
            sdk = Path(os.environ["ANDROID_HOME"])
            aapt = sorted((sdk / "build-tools").glob("*/aapt"))[-1]
            info = subprocess.check_output([aapt, "dump", "badging", apk], text=True)
            assert info.startswith("package: name='" + name + "'"), "Build with -PalanApplicationId=" + APP
            assert "Success" in adb("install", "-r", "-t", str(apk))
    student = json.loads((args.data / "students.json").read_text())["independent"]
    name = student["name"]
    assert re.fullmatch(r"demo-independent-[a-f0-9]{8}", name)
    existing = [line for line in adb("reverse", "--list").splitlines() if " tcp:8010 " in line]
    if not existing:
        adb("reverse", "--no-rebind", "tcp:8010", "tcp:8010")
    assert " tcp:8010 tcp:8010" in adb("reverse", "--list")
    if args.prepare_echo:
        from productivity_boundary import demo_services, logged_in
        from productivity_experiments import seed

        with demo_services(args.data), logged_in(args.data, student) as api:
            seed(api, student, "echo", "我想探索用脉冲时差判断同轴线的断点位置。")
    if args.checkpoint != "storage":
        # The debug app reads and removes this private file once. No password in argv or logs.
        with (args.data / "password").open("rb") as secret:
            adb(
                "shell",
                "-T",
                f"run-as {APP} sh -c 'mkdir -p cache && umask 077 && cat > cache/demo-session-once'",
                stdin=secret,
            )
    test = NAMESPACE + TESTS[args.checkpoint]
    args_for_test = ["-e", "class", test, "-e", "origin", ORIGIN, "-e", "account", name]
    temporary_grant = False
    if capture:
        for key, value in (("lesson", student["lesson"]), ("slides", student["files"]["slides"])):
            args_for_test.extend(["-e", key, str(UUID(value))])
        args_for_test.extend(["-e", "microphone", "emulator-only"])
        permission = "android.permission.RECORD_AUDIO"
        temporary_grant = permission + ": granted=true" not in adb("shell", "dumpsys", "package", APP)
        if temporary_grant:
            adb("shell", "pm", "grant", APP, permission)
    try:
        result = adb(
            "shell",
            "am",
            "instrument",
            "-w",
            "-r",
            *args_for_test,
            APP + ".test/androidx.test.runner.AndroidJUnitRunner",
        )
    finally:
        if temporary_grant:
            adb("shell", "pm", "revoke", APP, permission)
    safe = [
        line
        for line in result.splitlines()
        if line.startswith(
            (
                "Time:",
                "OK (",
                "FAILURES",
                "Tests run:",
                "INSTRUMENTATION_CODE:",
                "INSTRUMENTATION_STATUS: test=",
            )
        )
    ]
    print("\n".join(safe))
    if not re.search(r"^OK \([1-9]\d* tests?\)", result, re.MULTILINE):
        raise SystemExit("Android checkpoint failed. Inspect the selected test emulator.")
    if capture:
        verify_capture(adb, args.data, student)
    if args.checkpoint == "echo":
        from productivity_boundary import logged_in
        from productivity_experiments import resume

        with logged_in(args.data, student) as api:
            view = resume(api, "echo")
            assert view["state"] == "done" and view["observation"]["on_peaks"]
            assert not view["prediction"]["results"][0]["correct"]
            assert view["changes"] >= 2 and len(view["evaluation"]) == 2
            assert all(item["correct"] and item["assistance"] == "none" for item in view["evaluation"])
        print("PASS first estimate preserved, both peaks and both new skills verified via API")


if __name__ == "__main__":
    main()
