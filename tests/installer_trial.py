import json
from pathlib import Path
import subprocess
import sys
import tempfile


def trial(inputs, checkout):
    """IN-1 "Restore the pinned `skills@1.11.0` installer locally and exercise copy and symlink installs from the archived checkout." """
    tool = Path(__file__).resolve().parents[1] / "tools/installer"
    report = json.loads(subprocess.check_output([sys.executable, "-I", tool, "exercise", inputs, checkout]))
    count = len(list(Path(checkout).glob("skills/*/SKILL.md")))
    expected = [{"mode": mode, "skills": count, "integrations": "matched"} for mode in ("copy", "symlink")]
    if (not count or report["installer"] != "skills@1.11.0"
            or sorted(report["cases"], key=lambda item: item["mode"]) != expected):
        raise AssertionError(report)
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "tools/probe-subagent-install.py"
        probe.parent.mkdir()
        probe.write_text("""print('{"cases":[{"mode":"copy","error":"integration differs"}]}')
raise SystemExit(1)
""")
        failure = subprocess.run([sys.executable, "-I", tool, "exercise", inputs, tmp],
                                 text=True, capture_output=True)
        if failure.returncode != 1 or "copy: integration differs" not in failure.stderr:
            raise AssertionError(failure.stderr)
    print(json.dumps(report))


if __name__ == "__main__":
    trial(*sys.argv[1:])
