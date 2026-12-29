/** Saves one part of a page as PDF, Word, Excel or CSV (ADR 0038). */
import { useEffect, useRef } from "react";
import type { ExportBlock } from "@/lib/exports/doc";
import { DownloadMenu } from "./DownloadMenu";
import { documentOf, useExportScope } from "./context";

interface Props {
    /** The part's own name; also the file's title. */
    title: string;
    /** Called on download, so it always sees the figures on screen now. */
    blocks: () => ExportBlock[];
}

export function ExportButton({ title, blocks }: Props) {
    const scope = useExportScope();
    const element = useRef<HTMLSpanElement>(null);
    const latest = useRef(blocks);
    useEffect(() => {
        latest.current = blocks;
    });
    useEffect(
        () =>
            scope?.register({
                element: () => element.current,
                blocks: () => latest.current(),
            }),
        [scope],
    );
    if (!scope) return null;
    return (
        <span ref={element}>
            <DownloadMenu
                label={`Download ${title}`}
                build={() => documentOf(scope.info(), blocks(), title)}
            />
        </span>
    );
}
