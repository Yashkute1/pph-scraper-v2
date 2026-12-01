"""The cron script on the Hostinger server. Since late November 2026 the host refuses to read symbolic links in the home
folder that point at its Python ("cannot read symbolic link ... Permission denied"), so a virtualenv's bin/python can no
longer run. The script must use the host's Python directly, with our packages in a plain folder on PYTHONPATH."""
import os
import pathlib
import stat
import subprocess

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "tools" / "hostinger_sync.sh"


def tool(path, body):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def server(tmp_path):
    """A fake home with the code checked out, a fake git and a fake host Python that records how it was called."""
    home = tmp_path / "home"
    code = home / "pph" / "code"
    (code / "tools").mkdir(parents=True)
    (code / "requirements-server.txt").write_text("pymysql==1.1.2\n")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    calls = tmp_path / "calls.log"
    tool(bin_ / "git", "exit 0\n")
    # pip --target makes the folder, like the real one; a run of the sync records its PYTHONPATH.
    tool(bin_ / "python3.11", f"""echo "args=$* PYTHONPATH=${{PYTHONPATH:-}}" >> {calls}
prev=""; for a in "$@"; do [ "$prev" = "--target" ] && mkdir -p "$a" && touch "$a/pymysql.py"; prev="$a"; done
exit 0
""")
    env = {"HOME": str(home), "PATH": f"{bin_}:/usr/bin:/bin", "PPH_PYTHON": str(bin_ / "python3.11")}
    return home, calls, env


def run(env):
    return subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)


def test_the_sync_runs_on_the_host_python_with_our_packages_on_the_path(server):
    home, calls, env = server
    assert run(env).returncode == 0
    lines = calls.read_text().splitlines()
    site = home / "pph" / "site"
    assert any("-m pip install" in l and f"--target {site}.new" in l for l in lines), lines
    sync = [l for l in lines if "-m tools.hostinger_sync" in l]
    assert len(sync) == 1 and f"PYTHONPATH={site}" in sync[0]
    assert (site / "pymysql.py").exists() and (site / ".req").exists()
    assert not (home / "pph" / "venv").exists()                       # nothing runs from a virtualenv any more


def test_packages_are_installed_once_and_again_only_when_the_requirements_change(server):
    home, calls, env = server
    run(env); run(env)
    assert sum("-m pip install" in l for l in calls.read_text().splitlines()) == 1
    (home / "pph" / "code" / "requirements-server.txt").write_text("pymysql==1.1.2\nPyNaCl==1.6.2\n")
    run(env)
    assert sum("-m pip install" in l for l in calls.read_text().splitlines()) == 2
    assert sum("-m tools.hostinger_sync" in l for l in calls.read_text().splitlines()) == 3


def test_a_failed_install_keeps_the_last_good_packages(server):
    home, calls, env = server
    run(env)
    (home / "pph" / "code" / "requirements-server.txt").write_text("broken==9\n")
    fail = pathlib.Path(env["PPH_PYTHON"])
    tool(fail, f"""echo "args=$* PYTHONPATH=${{PYTHONPATH:-}}" >> {calls}
case "$*" in *"pip install"*) exit 1;; esac
exit 0
""")
    run(env)
    site = home / "pph" / "site"
    assert (site / "pymysql.py").exists() and not (home / "pph" / "site.new").exists()
    assert calls.read_text().splitlines()[-1].endswith(f"PYTHONPATH={site}")


def test_the_script_never_runs_anything_from_a_virtualenv():
    text = SCRIPT.read_text()
    assert "venv/bin" not in text and "-m venv" not in text
