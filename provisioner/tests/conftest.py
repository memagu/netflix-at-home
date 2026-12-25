import pytest
from provisioner.config import Env


@pytest.fixture
def make_env():
    def _make(**overrides):
        values = {
            "puid": 1000,
            "pgid": 1000,
            "admin_user": "admin",
            "admin_password": "secret",
            "admin_bind_addr": "127.0.0.1",
            "qbit_webui_port": 8080,
            "radarr_port": 7878,
            "sonarr_port": 8989,
            "bazarr_port": 6767,
            "admin_url_base": "http://localhost",
            "watch_url": "http://localhost:8096",
            "requests_url": "http://localhost:5055",
            "public_mode": False,
            "admin_local_bypass": False,
        }
        values.update(overrides)
        return Env(**values)

    return _make
