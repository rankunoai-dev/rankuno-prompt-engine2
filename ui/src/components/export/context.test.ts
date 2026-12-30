import type { ExportBlock } from "@/lib/exports/doc";
import { inReadingOrder, type Exportable } from "./context";

const part = (name: string, element: HTMLElement | null): Exportable => ({
    element: () => element,
    blocks: () => [{ type: "heading", text: name } as unknown as ExportBlock],
});

describe("inReadingOrder", () => {
    it("follows the page, and puts parts that are not on it last", () => {
        const page = document.createElement("div");
        const [a, b, c] = ["a", "b", "c"].map(() => page.appendChild(document.createElement("p")));
        const blocks = inReadingOrder([
            part("gone 1", null),
            part("c", c!),
            part("gone 2", null),
            part("a", a!),
            part("b", b!),
        ]);
        expect(blocks.map((x) => (x as unknown as { text: string }).text)).toEqual([
            "a",
            "b",
            "c",
            "gone 1",
            "gone 2",
        ]);
    });
});
