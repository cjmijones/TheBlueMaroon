import json
import os
import secrets
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[2]
PORTS = {"app": 8000, "admin": 5174, "prometheus": 9090, "grafana": 3000, "loki": 3100, "promtail": 9080}


def main():
    project = "bluemaroon-smoke-" + secrets.token_hex(5)
    password = secrets.token_hex(24)
    logs = ROOT / ".agent" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / f"{project}.log"
    app_image = f"blue-maroon-app:{project}"
    admin_image = f"blue-maroon-admin:{project}"
    database = {
        "POSTGRES_USER": "postgres", "POSTGRES_PASSWORD": password,
        "POSTGRES_DB": "bluemaroon_smoke",
    }
    sync_url = f"postgresql://postgres:{password}@postgres:5432/bluemaroon_smoke"
    app_config = {
        **database,
        "MIGRATION_DATABASE_URL": sync_url,
        "SYNC_DATABASE_URL": sync_url,
        "DATABASE_URL": f"postgresql+asyncpg://postgres:{password}@postgres:5432/bluemaroon_smoke",
        "NEON_DATABASE_URL": "",
        "SUPABASE_URL": "https://smoke.invalid",
        "ALCHEMY_API_KEY": "smoke",
        "ALCHEMY_ETH_SEPOLIA_URL": "https://smoke.invalid",
        "ALCHEMY_ETH_MAINNET_URL": "https://smoke.invalid",
        "ALCHEMY_SHAPE_SEPOLIA_URL": "https://smoke.invalid",
        "ALCHEMY_SHAPE_MAINNET_URL": "https://smoke.invalid",
    }
    public_config = {
        "VITE_SUPABASE_URL": "https://smoke.invalid",
        "VITE_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_smoke",
    }
    environment = {
        key: value for key, value in os.environ.items()
        if not key.startswith(("VITE_", "GRAFANA_", "COMPOSE_")) and not key.endswith("_HOST_PORT")
    }
    with tempfile.TemporaryDirectory(prefix="compose-smoke-", dir=logs) as temporary:
        interpolation = Path(temporary) / "smoke.env"
        interpolation.write_text("".join(f"{key}={value}\n" for key, value in public_config.items()), encoding="utf-8")
        override = Path(temporary) / "override.yaml"
        override.write_text(
            "services:\n"
            f"  app:\n    image: {app_image}\n"
            "    env_file: !reset []\n"
            "    ports: !override ['127.0.0.1::8000']\n"
            f"    environment: {json.dumps(app_config)}\n"
            f"  migrate:\n    image: {app_image}\n    env_file: !reset []\n"
            f"    environment: {json.dumps(app_config)}\n"
            "  postgres:\n    env_file: !reset []\n    ports: !reset []\n"
            f"    environment: {json.dumps(database)}\n"
            f"  admin:\n    image: {admin_image}\n    ports: !override ['127.0.0.1::5174']\n"
            "    environment:\n      VITE_API_DEV_URL: ''\n"
            "  redis:\n    ports: !reset []\n"
            "  prometheus:\n    ports: !override ['127.0.0.1::9090']\n"
            "  grafana:\n    ports: !override ['127.0.0.1::3000']\n"
            f"    environment:\n      GF_SECURITY_ADMIN_PASSWORD: {password}\n"
            "  loki:\n    ports: !override ['127.0.0.1::3100']\n"
            "  promtail:\n    ports: !override ['127.0.0.1::9080']\n"
            "    volumes: !override ['../promtail-config.yaml:/etc/promtail/promtail-config.yaml:ro']\n"
            f"networks:\n  default:\n    name: {project}\n",
            encoding="utf-8",
        )
        command = [
            "docker", "compose", "--project-name", project,
            "--profile", "observability", "--env-file", str(interpolation),
            "--file", str(ROOT / "backend" / "ops" / "docker-compose.yml"),
            "--file", str(override),
        ]

        def run(*args, timeout=600):
            with log_path.open("a", encoding="utf-8") as log:
                result = subprocess.run(command + list(args), stdout=log, stderr=log, timeout=timeout, env=environment)
            if result.returncode:
                raise RuntimeError(f"Compose {args[0]} failed; inspect {log_path}")

        def port(service, container_port):
            result = subprocess.run(
                command + ["port", service, str(container_port)],
                check=True, capture_output=True, text=True, env=environment,
            )
            return int(result.stdout.strip().rsplit(":", 1)[1])

        def check(service, container_port, path, expected=200):
            accepted = (expected,) if isinstance(expected, int) else expected
            address = f"http://127.0.0.1:{port(service, container_port)}{path}"
            deadline = time.monotonic() + 60
            while True:
                try:
                    with urlopen(address, timeout=3) as response:
                        if response.status not in accepted:
                            raise RuntimeError(f"Unexpected {service} status")
                        return response.read()
                except HTTPError as error:
                    if error.code in accepted:
                        return error.read()
                    if time.monotonic() >= deadline:
                        raise RuntimeError(f"{service} failed readiness") from None
                except (URLError, TimeoutError):
                    if time.monotonic() >= deadline:
                        raise RuntimeError(f"{service} failed readiness") from None
                time.sleep(0.5)

        try:
            merged = json.loads(subprocess.run(
                command + ["config", "--format", "json"],
                check=True, capture_output=True, text=True, env=environment,
            ).stdout)
            services = merged["services"]
            assert set(services) == set(PORTS) | {"migrate", "postgres", "redis"}
            for name, service in services.items():
                assert not service.get("env_file") and not service.get("container_name")
                published = service.get("ports", [])
                if name in PORTS:
                    assert len(published) == 1 and published[0]["target"] == PORTS[name]
                    assert published[0]["host_ip"] == "127.0.0.1" and published[0].get("published") in (None, "", 0, "0")
                else:
                    assert not published
            assert [mount["target"] for mount in services["promtail"]["volumes"]] == ["/etc/promtail/promtail-config.yaml"]
            assert services["admin"]["image"] == admin_image
            for service in ("app", "migrate"):
                assert services[service]["image"] == app_image
                settings = services[service]["environment"]
                assert settings["MIGRATION_DATABASE_URL"] == sync_url
                assert settings["SYNC_DATABASE_URL"] == sync_url
                assert not settings.get("NEON_DATABASE_URL")
                assert public_config.items() <= services[service]["build"]["args"].items()
            assert public_config.items() <= services["admin"]["environment"].items()
            print("Compose smoke: building isolated app/admin images", flush=True)
            run("build", "app", "admin")
            print("Compose smoke: starting the complete isolated stack", flush=True)
            run("up", "--detach", "--wait", "--wait-timeout", "180")
            assert json.loads(check("app", 8000, "/api/health"))["status"] == "ok"
            assert b"<html" in check("app", 8000, "/").lower()
            check("app", 8000, "/api/me", (401, 403))
            assert b"<html" in check("admin", 5174, "/").lower()
            check("admin", 5174, "/api/admin/me", (401, 403))
            run("exec", "-T", "redis", "redis-cli", "ping", timeout=10)
            run("exec", "-T", "app", "python", "-c", "\n".join([
                "import asyncio", "from sqlalchemy import text", "from app.db.session import engine",
                "async def check():", "    async with engine.connect() as connection:",
                "        assert (await connection.execute(text('SELECT version_num FROM alembic_version'))).scalar_one()",
                "    await engine.dispose()", "asyncio.run(check())",
            ]), timeout=15)
            check("prometheus", 9090, "/-/ready")
            check("grafana", 3000, "/api/health")
            check("loki", 3100, "/ready")
            check("promtail", 9080, "/metrics")
            print("Compose smoke: PASS - migrations, app/admin, auth boundaries, Redis, Prometheus, Grafana, Loki and Promtail", flush=True)
        finally:
            print("Compose smoke: removing only the isolated project and volumes", flush=True)
            run("down", "--volumes", "--remove-orphans", timeout=90)
            subprocess.run(["docker", "image", "rm", app_image, admin_image], capture_output=True)
    print(f"log: {log_path}", flush=True)


if __name__ == "__main__":
    main()
