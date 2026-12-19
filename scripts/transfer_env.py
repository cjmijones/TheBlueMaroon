import argparse
import base64
import inspect
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "backend": "backend/.env",
    "frontend": "frontend/.env",
    "admin": "admin/.env.local",
    "ops": "backend/ops/.env",
    "gateway": ".env.local",
    "hardhat": ".env",
}


def ignored(root, name):
    import subprocess

    return subprocess.run(
        ["git", "check-ignore", "-q", "--", name], cwd=root,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ).returncode == 0


def check_source(root, names):
    sources = {}
    for name in names:
        path = root / name
        if not ignored(root, name):
            raise SystemExit(f"Local Git does not ignore {name}.")
        if path.resolve() != path or not path.is_file():
            raise SystemExit(f"Missing or linked local file: {name}")
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise SystemExit(f"Unsafe local file: {name}")
        sources[path] = info
    return sources


def encode_files(sources):
    files = []
    for path, original in sources.items():
        with path.open("rb") as handle:
            current = os.fstat(handle.fileno())
            if not os.path.samestat(current, original) or current.st_nlink != 1 or path.resolve() != path:
                raise SystemExit("A local file changed during the SSH check. No files sent.")
            files.append(base64.b64encode(handle.read()).decode("ascii"))
    return json.dumps(files).encode("ascii")


def receive():
    import base64
    import json
    import os
    from pathlib import Path
    import sys

    def reject(reason):
        print(reason, flush=True)
        sys.exit(1)

    root = Path(sys.argv[1]).expanduser()
    names = sys.argv[2:]
    if not root.is_absolute() or root.resolve() != root or not (root / ".git").exists():
        reject("checkout")
    if not all((root / p).exists() for p in ("hardhat.config.ts", "backend/app", "frontend/src")):
        reject("checkout")
    os.chdir(root)
    os.umask(0o077)
    targets = []
    for name in names:
        path = Path(name)
        parent = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
        for part in path.parent.parts:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = child
        if not ignored(root, name):
            reject("git " + name)
        if os.path.lexists(path):
            reject("exists " + name)
        if not os.access(".", os.W_OK, dir_fd=parent):
            reject("permissions " + name)
        targets.append((parent, path.name))

    print("thebluemaroon-env-ready", flush=True)
    payload = sys.stdin.buffer.read()
    if not payload:
        return
    files = [base64.b64decode(item, validate=True) for item in json.loads(payload)]
    if len(files) != len(targets):
        sys.exit("incomplete")
    created = []
    try:
        for (parent, leaf), data in zip(targets, files):
            fd = os.open(leaf, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600, dir_fd=parent)
            with os.fdopen(fd, "w+b") as handle:
                created.append((parent, leaf, os.fstat(fd)))
                handle.write(data)
                handle.seek(0)
                if handle.read() != data or os.fstat(fd).st_mode & 0o777 != 0o600:
                    sys.exit("verification")
    except BaseException:
        for parent, leaf, original in created:
            current = os.stat(leaf, dir_fd=parent, follow_symlinks=False)
            if os.path.samestat(current, original):
                os.unlink(leaf, dir_fd=parent)
        raise
    print("saved", flush=True)


def ssh_command(host, directory, port, names):
    if not re.fullmatch(r"(?:[\w.][\w.-]*@)?[\w.][\w.-]*", host, re.ASCII):
        raise SystemExit("Use an SSH alias or user@host.")
    if not directory.startswith(("/", "~/")) or not directory.isprintable():
        raise SystemExit("Use an absolute Linux path or ~/path.")
    command = [
        "ssh", "-T", "-a", "-x", "-o", "StrictHostKeyChecking=yes",
        "-o", "ClearAllForwardings=yes", "-o", "ConnectTimeout=15",
    ]
    if port is not None:
        if not 1 <= port <= 65535:
            raise SystemExit("Invalid SSH port.")
        command.extend(["-p", str(port)])
    code = inspect.getsource(ignored) + "\n" + inspect.getsource(receive) + "\nreceive()"
    return [*command, host, shlex.join(["python3", "-I", "-c", code, directory, *names])]


def transfer(command, root, names, send):
    sources = check_source(root, names)
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ) as process:
        reply = process.stdout.readline().rstrip(b"\r\n")
        if reply != b"thebluemaroon-env-ready":
            process.communicate()
            if reply == b"checkout":
                raise SystemExit("Check the Linux checkout path and use its real directory.")
            for name in names:
                if reply == f"exists {name}".encode():
                    raise SystemExit(f"Already exists on Linux: {name}. No files sent.")
                if reply == f"git {name}".encode():
                    raise SystemExit(f"Linux Git does not ignore {name}. No files sent.")
                if reply == f"permissions {name}".encode():
                    raise SystemExit(f"Cannot write {name} on Linux. No files sent.")
            raise SystemExit("SSH check failed. Check login, known host key, Git, Python 3 and directories.")
        payload = encode_files(sources) if send else b""
        result, _ = process.communicate(payload)
        if process.returncode or result.strip() != (b"saved" if send else b""):
            raise SystemExit("Transfer unconfirmed. Check the destination before retrying.")


def main():
    parser = argparse.ArgumentParser(
        description="Check or send selected environment files to Linux over SSH.", allow_abbrev=False,
    )
    parser.add_argument("host", help="SSH alias or user@host")
    parser.add_argument("directory", help="Linux checkout, absolute or ~/path")
    parser.add_argument("--port", type=int, help="override the configured SSH port")
    parser.add_argument("--files", nargs="+", choices=FILES, default=["backend", "frontend"],
                        help="replace the default selection (backend frontend). Hardhat may include private keys.")
    parser.add_argument("--send", action="store_true", help="send files after checks (default is check only)")
    args = parser.parse_args()
    names = [FILES[key] for key in dict.fromkeys(args.files)]
    command = ssh_command(args.host, args.directory, args.port, names)
    print(f"{args.host} {args.directory} <- {', '.join(names)}", flush=True)
    try:
        transfer(command, ROOT, names, args.send)
    except OSError:
        raise SystemExit("Could not access the selected files, Git or SSH.") from None
    print("Sent and verified (0600)." if args.send else "Checks passed. No files sent. Add --send to transfer.")


if __name__ == "__main__":
    main()
