import { randomUUID } from "node:crypto";
import type { OpenAIRequest } from "../types.js";

/** OpenAI finish_reason -> Anthropic stop_reason. */
export function mapStopReason(finish: string | null | undefined, hadToolUse: boolean): string {
    if (hadToolUse) return "tool_use";
    switch (finish) {
        case "stop":
            return "end_turn";
        case "length":
            return "max_tokens";
        case "tool_calls":
            return "tool_use";
        default:
            return "end_turn";
    }
}

/**
 * Map a tool name the model produced onto a declared tool when it only differs in
 * case (open models often call `bash` for `Bash`). Unknown names pass through so the
 * client can report them.
 */
export function repairToolName(name: string, declared: readonly string[]): string {
    if (!name || declared.includes(name)) return name;
    const lower = name.toLowerCase();
    const hits = declared.filter((d) => d.toLowerCase() === lower);
    return hits.length === 1 ? hits[0] : name;
}

/** Anthropic tool_choice -> OpenAI tool_choice. */
export function mapToolChoice(tc: unknown): OpenAIRequest["tool_choice"] | undefined {
    if (!tc) return undefined;
    const obj = tc as { type?: string; name?: string };
    const t = typeof tc === "string" ? tc : obj.type;
    switch (t) {
        case "auto":
            return "auto";
        case "any":
            return "required";
        case "none":
            return "none";
        case "tool":
            return obj.name ? { type: "function", function: { name: obj.name } } : "required";
        default:
            return "auto";
    }
}

export function newId(prefix: string): string {
    return `${prefix}_${randomUUID().replace(/-/g, "")}`;
}