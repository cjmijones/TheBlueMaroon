# Move project settings from Windows to Linux

Use a Linux account and checkout you trust with the selected credentials. Install Git and Python 3 on both machines. The Windows sender needs Python 3.8+ and OpenSSH. Linux needs an accessible SSH server, a POSIX-compatible login shell, and an existing TheBlueMaroon checkout. Only Windows needs [the transfer script](../scripts/transfer_env.py).

## Check the destination

In PowerShell at the Windows repository root, replace the SSH login and Linux path. An SSH config alias also works.

```powershell
$target = 'you@linux-host'
$repo = '~/projects/TheBlueMaroon'
ssh -o StrictHostKeyChecking=ask $target
```

On first connection, compare the host key fingerprint to one obtained independently from the Linux console before accepting it. For an ED25519 host key, run `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` at that console. Stop on a mismatch. The helper requires a [known host key](https://man.openbsd.org/ssh_config.5#StrictHostKeyChecking). For a custom port, use `-p 2222` with SSH and `--port 2222` with the helper, or configure the port in your SSH alias.

In the Linux checkout, check the ignore rules. The script uses [git check-ignore](https://git-scm.com/docs/git-check-ignore) on both sides and stops on tracked or unignored paths. Older branches may lack the local overrides. If needed, add the following lines to the Linux checkout's Git exclude file, located by `git rev-parse --git-path info/exclude`.

```text
/.env.local
/admin/.env.local
```

Before building containers on an older branch, check that the root [Docker ignore file](https://docs.docker.com/build/building/context/#dockerignore-files) covers all selected paths. The patterns `**/.env` and `**/.env.local` cover these filenames at any depth. Git exclusions alone do not exclude files from Docker builds.

## Select and send

Type `exit` to return to Windows. The first command checks the source paths and Linux checkout without opening the environment files. Confirm the target and file list before running the second.

```powershell
python .\scripts\transfer_env.py $target $repo
python .\scripts\transfer_env.py $target $repo --send
```

The default selection is `backend frontend`. Use `--files` to replace it. Each choice sends the entire file, including any live credentials and local overrides. Choose only the ones this machine needs.

| Choice | Path | Used by |
| --- | --- | --- |
| `backend` | `backend/.env` | FastAPI and Compose |
| `frontend` | `frontend/.env` | Vite browser settings |
| `admin` | `admin/.env.local` | Admin portal |
| `ops` | `backend/ops/.env` | Local Compose settings |
| `gateway` | `.env.local` | Optional Neon AI gateway setup |
| `hardhat` | `.env` | Contract deployments. May contain wallet private keys. |

For example, to transfer just the admin settings and local Compose file, run these in PowerShell.

```powershell
python .\scripts\transfer_env.py $target $repo --files admin ops
python .\scripts\transfer_env.py $target $repo --files admin ops --send
```

The helper streams file contents over SSH without a temporary archive. It creates owner-only files (mode `0600`) and verifies each by reading it back on Linux. It never overwrites files. If any selected destination already exists, use `--files` to select only missing paths. After an interrupted transfer, check the destination filenames and permissions before retrying. No application processes are started or restarted.

This moves only the selected files. It leaves shell variables, SSH keys, separate login exports, databases and uncommitted code in place. Review machine-specific paths, service endpoints and active environments privately before starting services on Linux.
