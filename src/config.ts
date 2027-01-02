import { ReasoningMapper } from "./translate/reasoning.js";
import type { ReasoningEffort } from "./types.js";

export interface Config {
    port: number;
    /** Upstream MimirMind OpenAI-compatible base URL, including the /v1 suffix. */
    upstreamBaseUrl: string;
    /** Bearer token forwarded to MimirMind. */
    upstreamApiKey?: string;
    /** If set, incoming clients must present this key (x-api-key / Bearer). */
    clientApiKey?: string;
    /** If set, every request is routed onto this upstream model id. */
    forceModel?: string;
    defaultMaxTokens: number;
    /** Operator override for reasoning_effort (A/B runs); undefined = follow the client. */
    reasoningEffortOverride?: ReasoningEffort;
    /** Temperature to send when the client sends none; undefined = upstream generation_config (vLLM behaviour). */
    defaultTemperature?: number;
    logLevel: "debug" | "info" | "silent";
}

function env(name: string, fallback?: string): string | undefined {
    const v = process.env[name];
    return v === undefined || v === "" ? fallback : v;
}

function parseTemperature(value: string | undefined): number | undefined {
    if (value === undefined) return undefined;
    const t = Number(value);
    if (!Number.isFinite(t) || t < 0 || t > 2) {
        throw new Error(`DEFAULT_TEMPERATURE must be a number in [0, 2], got "${value}"`);
    }
    return t;
}

export function loadConfig(): Config {
    const base = env("UPSTREAM_BASE_URL", "http://localhost:8080/v1") as string;
    return {
        port: Number(env("PORT", "8787")),
        upstreamBaseUrl: base.replace(/\/+$/, ""),
        upstreamApiKey: env("UPSTREAM_API_KEY"),
        clientApiKey: env("CLIENT_API_KEY"),
        forceModel: env("UPSTREAM_MODEL"),
        defaultMaxTokens: Number(env("DEFAULT_MAX_TOKENS", "1024")),
        reasoningEffortOverride: ReasoningMapper.parseOverride(env("REASONING_EFFORT_OVERRIDE")),
        defaultTemperature: parseTemperature(env("DEFAULT_TEMPERATURE")),
        logLevel: env("LOG_LEVEL", "info") as Config["logLevel"],
    };
}