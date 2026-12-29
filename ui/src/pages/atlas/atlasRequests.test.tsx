import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { useAtlas } from "@/api/queries";
import { server } from "@/mocks/server";

/** The dataset for every client is 10 MB+; no page may ask for it while it waits for a lob. */
describe("useAtlas", () => {
    let asked: string[] = [];
    const record = ({ request }: { request: Request }) => {
        const url = new URL(request.url);
        if (url.pathname.endsWith("prompt-atlas-data.json")) asked.push(url.search);
    };
    beforeEach(() => {
        asked = [];
        server.events.on("request:start", record);
    });
    afterEach(() => server.events.removeListener("request:start", record));

    it("asks for nothing while disabled, then only for the lob it is given", async () => {
        const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
        const wrapper = ({ children }: { children: ReactNode }) => (
            <QueryClientProvider client={client}>{children}</QueryClientProvider>
        );
        const { result, rerender } = renderHook(
            ({ lob, on }: { lob: string | null; on: boolean }) => useAtlas(lob, on),
            { wrapper, initialProps: { lob: null as string | null, on: false } },
        );
        expect(result.current.fetchStatus).toBe("idle");
        expect(asked).toEqual([]);

        rerender({ lob: "Copiers", on: true });
        await waitFor(() => expect(result.current.isPending).toBe(false));
        expect(asked).toEqual(["?lob=Copiers"]);
    });
});
