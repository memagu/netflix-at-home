import pytest
from provisioner.config import Env, Service, Topology


@pytest.fixture
def make_env():
    def _make(**overrides):
        values = {
            "puid": 1000,
            "pgid": 1000,
            "admin_user": "admin",
            "admin_password": "secret",
            "admin_bind_addr": "127.0.0.1",
            "qbit_webui_port": 19180,
            "radarr_port": 17101,
            "sonarr_port": 17102,
            "bazarr_port": 17103,
            "admin_url_base": "http://admin.test",
            "watch_url": "http://watch.test:17205",
            "requests_url": "http://requests.test:17206",
            "public_mode": False,
            "admin_local_bypass": False,
            "services": Topology(
                radarr=Service("radarr", 17201, "api/v3"),
                sonarr=Service("sonarr", 17202, "api/v3"),
                prowlarr=Service("prowlarr", 17203, "api/v1"),
                bazarr=Service("bazarr", 17204, "api"),
                jellyfin=Service("jellyfin", 17205),
                seerr=Service("seerr", 17206, "api/v1"),
                flaresolverr=Service("flaresolverr", 17207),
            ),
        }
        values.update(overrides)
        return Env(**values)

    return _make
