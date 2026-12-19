import { config } from "dotenv";
import { neon } from "@neon/ai-sdk-provider";
import { generateText } from "ai";

config({ path: ".env.local" });
config({ path: ".env" });

const base = process.env.NEON_AI_GATEWAY_BASE_URL;
const token = process.env.NEON_AI_GATEWAY_TOKEN;
if (!base || !token) {
  console.error("Neon gateway credentials are not configured in the environment.");
  process.exit(1);
}

let url;
try {
  url = new URL(base);
  if (url.protocol !== "https:" || !url.hostname.endsWith(".neon.tech") || url.pathname !== "/" || url.username || url.password || url.search || url.hash) {
    throw new Error("Unexpected gateway URL");
  }
} catch {
  console.error("The Neon gateway base URL is invalid.");
  process.exit(1);
}

try {
  const response = await fetch(new URL("/v1/models", url), {
    headers: { Authorization: `Bearer ${token}` },
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) throw new Error(`Model listing failed (HTTP ${response.status})`);
  const catalog = await response.json();
  const models = catalog.data.filter((model) => model.enabled !== false).map((model) => model.id);
  console.log(`Catalog entries: ${catalog.data.length}; enabled: ${models.length}`);
  console.log("Enabled models:", models.join(", ") || "none");
  const candidates = [process.env.NEON_AI_GATEWAY_MODEL, "gpt-5-mini", "gemini-3-flash", "claude-haiku-4-5"];
  const model = candidates.find((id) => id && models.includes(id));
  if (!model) throw new Error("No supported smoke-test model is available on this branch");
  const result = await generateText({
    model: neon(model),
    prompt: "Reply with one short sentence saying the gateway is working.",
    maxOutputTokens: 100,
    maxRetries: 0,
    abortSignal: AbortSignal.timeout(30000),
  });
  console.log(`Reply from ${model}: ${result.text}`);
} catch (error) {
  console.error("Neon gateway smoke test failed.");
  if (error instanceof Error && /^Model listing failed \(HTTP \d+\)$|^No supported smoke-test model/.test(error.message)) {
    console.error(error.message);
  }
  process.exitCode = 1;
}
