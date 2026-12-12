# Auth And Release Verification

## Changes

The frontend subscribes to auth changes before reading the initial session. A late session response or restoration error cannot overwrite a newer login/logout event. Restoration errors finish loading safely, and callbacks after unmount are ignored.

The API provider creates a new query client and remounts its consumer subtree when the authenticated identity changes. This moves actual query/mutation observers onto the new client, clears the preceding cache, and prevents late prior-account responses from appearing in the new account. Token refresh for the same user preserves the identity cache.

The admin app applies the same restoration guards. Repeated auth events with the same identity/token retain in-flight admin checks; identity or token changes invalidate previous privileged requests. Logout removes privileged data.

## Local Evidence

- Full backend suite: 233 passed, 34 warnings, including three disposable Postgres concurrency scenarios.
- Frontend build passed; lint passed with zero errors and three existing warnings.
- Admin build passed.
- Both browser harnesses typechecked. In-app browser results: eight frontend checks passed and two admin checks passed.
- Independent source review found no remaining blocking auth issues after fixing query-observer remounting and same-token admin-event handling.
- The complete isolated Compose smoke passed: fresh migrations, app and admin serving, unauthenticated API rejection through both origins, an app-side query of Alembic state, Redis, Prometheus readiness, Grafana health, and Loki readiness. Compose also reported Promtail running. Log-delivery correctness was not tested.
- The smoke project's containers, network, data volumes, and generated image tags were removed. Cached dependencies/base images may remain. No application production database was migrated.

The smoke accepts either HTTP 401 or 403 for unauthenticated requests because installed FastAPI versions differ. It fails if those requests return success. Migration and sync URLs are explicitly overridden and checked against the generated local database before starting the stack.

## Reproduce

```powershell
.\frontend\scripts\verify_quiet.ps1
cd admin
npm run build
cd ..
.\backend\venv\Scripts\python.exe backend/scripts/compose_smoke.py
```

For browser checks, start each Vite app and open `/tests/auth-session.html` on its own development origin. The harnesses mount the actual components with synthetic auth/API responses. They do not sign in to a real account and are not included in production entry points.

The Compose runner builds isolated images, binds random loopback ports, overrides database/Redis settings, starts the complete stack, and removes only its generated project and volumes. It needs Docker and the normal local frontend/backend environment files. It never prints expanded Compose environment configuration.

Windows sandbox networking blocked Python asyncio socket-pair creation and browser access to the sandboxed Vite listener; these checks ran outside that sandbox. The Chrome extension connector was unavailable, so browser checks used the in-app browser.

## Remaining Verification

Real Google OAuth consent/callback, provider-side refresh/logout/revocation, and account switching with real Supabase accounts remain unverified. The browser harnesses establish local lifecycle/cache behavior, not live OAuth success.

Didit V3 local tests passed, and workflow discovery succeeded read-only. One generated provider session remained Not Started after reporting a Live environment despite initially intended Sandbox; no simulation/completion was performed. The user later authorized Live, and local configuration now matches that environment. Session creation remains disabled pending an AML-capable workflow and webhook verification. See `docs/didit-v3.md`.

Contract confirmation depth, reorganization recovery, approved data disposition/migrations, and marketplace settlement design remain separate workstreams. Accumulated local changes have not been committed, pushed, or published as a new PR in this pass.
