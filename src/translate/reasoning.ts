import type { AnthropicRequest, ReasoningEffort } from "../types.js";

/**
 * Maps the Anthropic reasoning controls (`thinking`, `output_config.effort`) onto
 * the OpenAI `reasoning_effort` field, the way vLLM's Anthropic entrypoint does:
 *
 * - `thinking.type == "disabled"`            -> `"none"` (answer directly)
 * - `output_config.effort` low/medium/high   -> passed through
 * - `minimal` -> `low`, `xhigh` / `max`      -> `high` (chat templates know low/medium/high)
 * - thinking on (adaptive/enabled), no effort -> omitted, so the model's chat
 *   template default applies (e.g. Bienenelfe: high)
 * - no reasoning controls at all             -> omitted
 *
 * `thinking.display` and `budget_tokens` are ignored, like in vLLM. An operator
 * override (env REASONING_EFFORT_OVERRIDE) wins over the client, for A/B runs.
 */
export class ReasoningMapper {
    private static readonly _levels: ReadonlySet<string> = new Set(["none", "low", "medium", "high"]);

    public constructor(private readonly _override?: ReasoningEffort) {}

    /** Parse an operator override value; undefined for "client" / unset, throws on junk. */
    public static parseOverride(value: string | undefined): ReasoningEffort | undefined {
        if (value === undefined || value === "" || value === "client") return undefined;
        const mapped = ReasoningMapper.normalize(value);
        if (mapped === undefined) {
            throw new Error(`REASONING_EFFORT_OVERRIDE must be client|none|low|medium|high, got "${value}"`);
        }
        return mapped;
    }

    /** Normalize an Anthropic / OpenAI effort name onto none|low|medium|high. */
    public static normalize(effort: string): ReasoningEffort | undefined {
        const e = effort.toLowerCase();
        if (ReasoningMapper._levels.has(e)) return e as ReasoningEffort;
        if (e === "minimal") return "low";
        if (e === "xhigh" || e === "max") return "high";
        return undefined;
    }

    /** The `reasoning_effort` to send upstream, or undefined to leave the template default. */
    public map(req: AnthropicRequest): ReasoningEffort | undefined {
        if (this._override !== undefined) return this._override;

        const thinkingType = ReasoningMapper._thinkingType(req.thinking);
        if (thinkingType === "disabled") return "none";

        const effort = req.output_config?.effort;
        if (typeof effort === "string") {
            const mapped = ReasoningMapper.normalize(effort);
            if (mapped !== undefined) return mapped;
        }
        return undefined;
    }

    private static _thinkingType(thinking: unknown): string | undefined {
        if (thinking === null || typeof thinking !== "object") return undefined;
        const t = (thinking as { type?: unknown }).type;
        return typeof t === "string" ? t : undefined;
    }
}
