/**
 * Upstream fetch with one retry on a stale pooled connection.
 *
 * Node's fetch (undici) keeps idle keep-alive sockets in a pool. The upstream
 * (mimirmind, cpp-httplib) closes an idle keep-alive connection after 5 s and
 * after 100 requests without announcing it in a `Keep-Alive` header, so undici
 * sometimes writes the next request onto a socket the server is just closing.
 * The fetch then fails before any response with `SocketError: other side
 * closed` (or ECONNRESET / EPIPE). Behind an SSH tunnel the close arrives late,
 * which makes the race more frequent.
 *
 * Such a failure happens before the upstream produced a response, so sending
 * the same request again is safe. Several pooled sockets can be stale at once
 * (parallel sessions), so up to `maxRetries` attempts follow; each failed
 * socket is dropped from the pool. Only these connection-level errors are
 * retried; anything else (refused, DNS, timeout, HTTP error status) goes back
 * to the caller unchanged.
 */
export class UpstreamClient {
    private static readonly _staleSocketCodes: ReadonlySet<string> = new Set([
        "UND_ERR_SOCKET",
        "UND_ERR_CLOSED",
        "ECONNRESET",
        "EPIPE",
    ]);

    public constructor(
        private readonly _onRetry?: (reason: string, attempt: number) => void,
        private readonly _maxRetries: number = 2,
    ) {}

    /** True when `err` is a fetch failure caused by a dead pooled socket. */
    public static isStaleSocket(err: unknown): boolean {
        const cause = (err as { cause?: { code?: unknown } } | undefined)?.cause;
        const code = typeof cause?.code === "string" ? cause.code : undefined;
        return code !== undefined && UpstreamClient._staleSocketCodes.has(code);
    }

    /** fetch() with retries on a stale pooled connection. `init.body` must be re-sendable (string). */
    public async fetch(url: string, init: RequestInit & { body?: string }): Promise<Response> {
        for (let attempt = 1; ; attempt++) {
            try {
                return await fetch(url, init);
            } catch (e) {
                if (attempt > this._maxRetries || !UpstreamClient.isStaleSocket(e)) throw e;
                const err = e as Error & { cause?: unknown };
                this._onRetry?.(`${err.message} (${String(err.cause)})`, attempt);
            }
        }
    }
}
