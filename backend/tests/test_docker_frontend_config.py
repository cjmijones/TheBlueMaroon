import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_docker_build_accepts_frontend_environment_variables():
    dockerfile = (ROOT / "Dockerfile").read_text()
    compose = (ROOT / "backend/ops/docker-compose.yml").read_text()
    source = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "frontend/src").rglob("*.ts*"))
    used = set(re.findall(r"import\.meta\.env\.(VITE_[A-Z0-9_]+)", source))
    docker_args = set(re.findall(r"^ARG (VITE_[A-Z0-9_]+)$", dockerfile, re.MULTILINE))
    compose_args = set(re.findall(r"^    (VITE_[A-Z0-9_]+):", compose, re.MULTILINE))

    assert used <= docker_args
    assert used <= compose_args
    assert compose.count("build: *app-build") == 2


def test_docker_requires_public_auth_config_and_excludes_local_env():
    dockerfile = (ROOT / "Dockerfile").read_text()
    ignored = (ROOT / ".dockerignore").read_text().splitlines()

    assert 'test -n "$VITE_SUPABASE_URL"' in dockerfile
    assert 'test -n "$VITE_SUPABASE_PUBLISHABLE_KEY"' in dockerfile
    assert "frontend/.env" in ignored
    assert "**/.env.local" in ignored


def test_backend_dependencies_support_async_database_and_wallet_sign_in():
    dockerfile = (ROOT / "Dockerfile").read_text()
    for path in (ROOT / "requirements.txt", ROOT / "backend/requirements.txt"):
        requirements = path.read_text().splitlines()
        assert "sqlalchemy[asyncio]" in requirements
        assert "siwe==4.4.0" in requirements
        assert "abnf==2.3.1" in requirements
    assert "libpq5" in dockerfile
