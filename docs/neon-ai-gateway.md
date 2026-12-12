# Neon AI Gateway Smoke Test

The server-side smoke script lists enabled branch models and sends a short prompt through `@neon/ai-sdk-provider`. It does not expose the gateway token to the browser or add a public application endpoint.

Neon AI Gateway inference requires an eligible paid plan. After enabling gateway access for the linked project, run:

```powershell
neon deploy --no-env-pull
neon env pull --service ai-gateway --file .env.local
npm run neon:gateway:smoke
```

The targeted environment pull avoids replacing the application's existing database URL. `.env.local` is ignored by Git and contains a gateway credential; do not publish it. The script reads `.env.local` first and then `.env`, with existing process variables taking precedence.

The script chooses an enabled model from a short list. To select another enabled text model, set `NEON_AI_GATEWAY_MODEL` in the environment before running it. The call can incur usage charges. A successful result should include the branch's enabled model IDs and a short model reply.
