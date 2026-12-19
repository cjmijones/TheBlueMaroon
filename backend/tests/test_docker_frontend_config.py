import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_docker_build_accepts_frontend_environment_variables():
    dockerfile = (ROOT / "Dockerfile").read_text()
    compose = (ROOT / "backend/ops/docker-compose.yml").read_text()
    source = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "frontend/src").rglob("*.ts*"))
    used = set(re.findall(r"import\.meta\.env\.(VITE_[A-Z0-9_]+)", source))
    docker_args = set(re.findall(r"^ARG (VITE_[A-Z0-9_]+)(?:=.*)?$", dockerfile, re.MULTILINE))
    compose_args = set(re.findall(r"^    (VITE_[A-Z0-9_]+):", compose.partition("services:")[0], re.MULTILINE))

    assert {"VITE_SUPABASE_URL", "VITE_SUPABASE_PUBLISHABLE_KEY"} <= used
    assert used <= docker_args
    assert used <= compose_args
    for key in used:
        assert f"{key}=${{{key}}}" in dockerfile
    assert compose.count("build: *app-build") == 2


def test_docker_forwards_public_auth_config_and_excludes_local_env():
    compose = (ROOT / "backend/ops/docker-compose.yml").read_text()
    ignored = (ROOT / ".dockerignore").read_text().splitlines()

    for key in ("VITE_SUPABASE_URL", "VITE_SUPABASE_PUBLISHABLE_KEY"):
        assert compose.count(f'{key}: "${{{key}:-}}"') == 2
    for prefix in ("", "frontend/", "backend/", "admin/"):
        assert f"{prefix}.env" in ignored
        assert f"{prefix}.env.*" in ignored
    assert "backend/ops/.env" in ignored
    assert ".agent" in ignored


def test_backend_dependencies_support_async_database_and_wallet_sign_in():
    requirements = (ROOT / "requirements.txt").read_text().splitlines()
    backend = (ROOT / "backend/requirements.txt").read_text().splitlines()
    assert "-r ../requirements.txt" in backend
    assert {"sqlalchemy[asyncio]", "asyncpg", "psycopg[binary]", "psycopg2-binary"} <= set(requirements)
    assert {"siwe", "abnf==2.2.0", "eth-abi>=5,<6", "eth-utils>=5,<6"} <= set(requirements)
