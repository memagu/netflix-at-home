import os
import shutil
import stat
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def make_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    shutil.copy2(REPO / "setup", repo / "setup")
    shutil.copy2(REPO / ".env.example", repo / ".env.example")
    return repo


def read_env(path):
    values = {}
    for line in path.read_text().splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            if len(value) >= 2 and value[0] == value[-1] == "'":
                value = value[1:-1]
            values[key] = value
    return values


def fake_runtime(tmp_path, **flags):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    docker = bin_dir / "docker"
    docker.write_text(
        """#!/bin/sh
if [ "$1" = "info" ]; then
  [ "${FAKE_DOCKER_DAEMON:-1}" = "1" ] || exit 1
  exit 0
fi
if [ "$1" = "compose" ] && [ "$2" = "version" ]; then
  [ "${FAKE_DOCKER_COMPOSE:-1}" = "1" ] || exit 1
  exit 0
fi
if [ "$1" = "compose" ]; then
  if [ -n "${FAKE_COMPOSE_LOG:-}" ]; then
    printf '%s\\n' "$*" >> "$FAKE_COMPOSE_LOG"
  fi
  if [ "$2" = "wait" ] && [ "${FAKE_WAIT_FAIL:-0}" = "1" ]; then
    printf '%s\\n' "provisioner exited with error" >&2
    exit 1
  fi
  exit 0
fi
exit 0
"""
    )
    docker.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env.update(flags)
    return env


def run_setup(repo, env, stdin):
    return subprocess.run(
        ["/bin/bash", str(repo / "setup")],
        cwd=repo,
        env=env,
        input=stdin,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )


def test_setup_local_writes_config_and_starts_stack(tmp_path):
    repo = make_repo(tmp_path)
    log = tmp_path / "compose.log"
    env = fake_runtime(tmp_path, FAKE_COMPOSE_LOG=str(log))

    result = run_setup(repo, env, "n\n\ny\n")

    assert result.returncode == 0, result.stderr
    env_file = repo / ".env"
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    values = read_env(env_file)
    assert values["NAH_PUBLIC_BIND_ADDR"] == "127.0.0.1"
    assert values["NAH_ADMIN_BIND_ADDR"] == "127.0.0.1"
    assert values["NAH_WATCH_URL"] == "http://localhost:8096"
    assert values["NAH_REQUESTS_URL"] == "http://localhost:5055"
    assert len(values["NAH_ADMIN_PASSWORD"]) == 32
    assert values["NAH_ADMIN_PASSWORD"] != "change-this-password"
    assert values["NAH_ADMIN_PASSWORD"] in result.stdout
    assert result.stdout.count(values["NAH_ADMIN_PASSWORD"]) == 2
    assert "Setup complete" in result.stdout
    calls = log.read_text().splitlines()
    assert "compose up -d --build" in calls
    assert "compose logs -f provisioner" in calls
    assert "compose wait provisioner" in calls
    assert "Setup complete" in result.stdout


def test_setup_lan_uses_ip_and_custom_password(tmp_path):
    repo = make_repo(tmp_path)
    log = tmp_path / "compose.log"
    env = fake_runtime(tmp_path, FAKE_COMPOSE_LOG=str(log))

    password = "correct horse # battery"
    result = run_setup(repo, env, f"y\n192.168.50.10\n{password}\n{password}\ny\n")

    assert result.returncode == 0, result.stderr
    values = read_env(repo / ".env")
    assert values["NAH_PUBLIC_BIND_ADDR"] == "0.0.0.0"
    assert values["NAH_ADMIN_BIND_ADDR"] == "127.0.0.1"
    assert values["NAH_WATCH_URL"] == "http://192.168.50.10:8096"
    assert values["NAH_REQUESTS_URL"] == "http://192.168.50.10:5055"
    assert values["NAH_ADMIN_PASSWORD"] == password
    assert result.stdout.count(password) == 2
    calls = log.read_text().splitlines()
    assert "compose up -d --build" in calls
    assert "compose logs -f provisioner" in calls
    assert "compose wait provisioner" in calls


def test_setup_reuses_existing_env_without_overwrite(tmp_path):
    repo = make_repo(tmp_path)
    env_file = repo / ".env"
    env_file.write_text("KEEP=me\n")
    log = tmp_path / "compose.log"
    env = fake_runtime(tmp_path, FAKE_COMPOSE_LOG=str(log))

    result = run_setup(repo, env, "y\n")

    assert result.returncode == 0, result.stderr
    assert env_file.read_text() == "KEEP=me\n"
    assert "already exists" in result.stdout
    calls = log.read_text().splitlines()
    assert "compose up -d --build" in calls
    assert "compose logs -f provisioner" in calls
    assert "compose wait provisioner" in calls


def test_setup_missing_runtime_alerts(tmp_path):
    repo = make_repo(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    env = {"PATH": str(empty), "HOME": str(tmp_path)}

    result = subprocess.run(
        ["/bin/bash", str(repo / "setup")],
        cwd=repo,
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 1
    assert "Docker or Podman" in result.stderr
    assert not (repo / ".env").exists()


def test_setup_missing_compose_alerts(tmp_path):
    repo = make_repo(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text("#!/bin/sh\nexit 1\n")
    docker.chmod(0o755)

    result = run_setup(repo, {"PATH": str(bin_dir), "HOME": str(tmp_path)}, "")

    assert result.returncode == 1
    assert "Compose is missing" in result.stderr
    assert not (repo / ".env").exists()


def test_setup_docker_not_running_alerts(tmp_path):
    repo = make_repo(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(
        """#!/bin/sh
if [ "$1" = "compose" ] && [ "$2" = "version" ]; then exit 0; fi
if [ "$1" = "info" ]; then exit 1; fi
exit 0
"""
    )
    docker.chmod(0o755)
    env = {"PATH": str(bin_dir), "HOME": str(tmp_path)}

    result = run_setup(repo, env, "")

    assert result.returncode == 1
    assert "not running" in result.stderr
    assert not (repo / ".env").exists()


def test_setup_can_skip_starting_stack(tmp_path):
    repo = make_repo(tmp_path)
    log = tmp_path / "compose.log"
    env = fake_runtime(tmp_path, FAKE_COMPOSE_LOG=str(log))

    result = run_setup(repo, env, "n\n\nn\n")

    assert result.returncode == 0, result.stderr
    values = read_env(repo / ".env")
    assert values["NAH_WATCH_URL"] == "http://localhost:8096"
    assert values["NAH_ADMIN_PASSWORD"] in result.stdout
    assert "Not starting yet" in result.stdout
    assert not log.exists()


def test_setup_wait_failure_shows_logs_and_keeps_env(tmp_path):
    repo = make_repo(tmp_path)
    log = tmp_path / "compose.log"
    env = fake_runtime(tmp_path, FAKE_COMPOSE_LOG=str(log), FAKE_WAIT_FAIL="1")

    result = run_setup(repo, env, "n\n\ny\n")

    assert result.returncode == 1
    assert "provisioning failed" in result.stderr
    assert "provisioner exited with error" in result.stderr
    assert "rerun ./setup" in result.stderr
    assert (repo / ".env").exists()
    calls = log.read_text().splitlines()
    assert "compose up -d --build" in calls
    assert "compose logs -f provisioner" in calls
    assert "compose wait provisioner" in calls
    assert "compose logs --tail=50 provisioner" in calls
