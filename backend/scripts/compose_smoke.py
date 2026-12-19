import json
import secrets
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[2]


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
    with tempfile.TemporaryDirectory(prefix="compose-smoke-", dir=logs) as temporary:
        override = Path(temporary) / "override.yaml"
        override.write_text(
            "services:\n"
            f"  app:\n    image: {app_image}\n"
            "    build:\n      args:\n        VITE_API_DEV_URL: ''\n"
            "    ports: !override ['127.0.0.1::8000']\n"
            "    environment:\n"
            + "".join(f"      {key}: {json.dumps(value)}\n" for key, value in database.items())
            + f"      MIGRATION_DATABASE_URL: {sync_url}\n      SYNC_DATABASE_URL: {sync_url}\n"
            + f"      DATABASE_URL: postgresql+asyncpg://postgres:{password}@postgres:5432/bluemaroon_smoke\n"
            "      NEON_DATABASE_URL: ''\n      REDIS_URL: redis://redis:6379/0\n"
            "      DEBUG: 'false'\n      ALLOWED_HOSTS: '[\"localhost\",\"127.0.0.1\",\"app\"]'\n"
            f"  migrate:\n    image: {app_image}\n    environment:\n"
            + "".join(f"      {key}: {json.dumps(value)}\n" for key, value in database.items())
            + f"      MIGRATION_DATABASE_URL: {sync_url}\n      SYNC_DATABASE_URL: {sync_url}\n"
            + "  postgres:\n    environment:\n"
            + "".join(f"      {key}: {json.dumps(value)}\n" for key, value in database.items())
            + f"  admin:\n    image: {admin_image}\n    ports: !override ['127.0.0.1::5174']\n"
            "    environment:\n      VITE_API_DEV_URL: ''\n"
            f"  redis:\n    container_name: {project}-redis\n    ports: !reset []\n"
            "  prometheus:\n    ports: !override ['127.0.0.1::9090']\n"
            "  grafana:\n    ports: !override ['127.0.0.1::3000']\n"
            f"    environment:\n      GF_SECURITY_ADMIN_PASSWORD: {password}\n"
            "  loki:\n    ports: !override ['127.0.0.1::3100']\n"
            f"networks:\n  default:\n    name: {project}\n",
            encoding="utf-8",
        )
        command = [
            "docker", "compose", "--project-name", project,
            "--env-file", str(ROOT / "frontend" / ".env"),
            "--file", str(ROOT / "backend" / "ops" / "docker-compose.yml"),
            "--file", str(override),
        ]

        def run(*args, timeout=600):
            with log_path.open("a", encoding="utf-8") as log:
                result = subprocess.run(command + list(args), stdout=log, stderr=log, timeout=timeout)
            if result.returncode:
                raise RuntimeError(f"Compose {args[0]} failed; inspect {log_path}")

        def port(service, container_port):
            result = subprocess.run(
                command + ["port", service, str(container_port)],
                check=True, capture_output=True, text=True,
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
                check=True, capture_output=True, text=True,
            ).stdout)
            for service in ("app", "migrate"):
                environment = merged["services"][service]["environment"]
                assert environment["MIGRATION_DATABASE_URL"] == sync_url
                assert environment["SYNC_DATABASE_URL"] == sync_url
            del merged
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
            print("Compose smoke: PASS - migrations, app/admin, auth boundaries, Redis, Prometheus, Grafana and Loki", flush=True)
        finally:
            print("Compose smoke: removing only the isolated project and volumes", flush=True)
            run("down", "--volumes", "--remove-orphans", timeout=90)
            subprocess.run(["docker", "image", "rm", app_image, admin_image], capture_output=True)
    print(f"log: {log_path}", flush=True)


if __name__ == "__main__":
    main()
