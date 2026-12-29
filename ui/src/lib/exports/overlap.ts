/** An overlap chart as a file holds it: one bar per exact combination. */
import type { OverlapRow } from "@/components/viz/Venn";
import { chart, table, type ExportBlock } from "./doc";

export function overlapBlock(
    title: string,
    rows: OverlapRow[],
    words: { first: string; counted: string; note?: string; empty?: string },
): ExportBlock {
    return chart(
        table(
            title,
            rows,
            [
                { title: words.first, value: (r) => r.label },
                { title: words.counted, kind: "number", value: (r) => r.count },
                { title: "Share", kind: "percent", value: (r) => r.share },
            ],
            { note: words.note, empty: words.empty },
        ),
        { shape: "bars", series: [{ column: 1 }] },
    );
}
