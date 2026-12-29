/**
 * The page a download button belongs to: what the file is called, whose brand
 * it carries, and the filters in force. Every button on a page registers here,
 * so "Download page" holds exactly what the page's own buttons hold.
 */
import { createContext, useContext } from "react";
import type { ExportBlock, ExportDocument } from "@/lib/exports/doc";

export interface PageInfo {
    title: string;
    subtitle?: string | null;
    /** Whose brand dresses the file; the brand itself is never sent. */
    projectId?: string | null;
    /** Our own costs and operations: marked internal, never client-branded. */
    internal?: boolean;
    /** The filters and settings behind the figures, as they stand now. */
    scope?: { label: string; value: string | null | undefined }[];
    /** Caveats that must travel with every file made from this page. */
    notes?: (string | null | undefined | false)[];
}

export interface Exportable {
    element: () => HTMLElement | null;
    blocks: () => ExportBlock[];
}

export interface ExportScope {
    info: () => PageInfo;
    register: (item: Exportable) => () => void;
}

export const ExportContext = createContext<ExportScope | null>(null);
export const useExportScope = () => useContext(ExportContext);

/** One file: the page's scope and caveats around the blocks chosen. */
export function documentOf(
    info: PageInfo,
    blocks: ExportBlock[],
    section?: string,
): ExportDocument {
    return {
        title: section ?? info.title,
        subtitle: section
            ? [info.title, info.subtitle].filter(Boolean).join(" · ")
            : (info.subtitle ?? null),
        project_id: info.projectId ?? null,
        internal: info.internal ?? false,
        scope: (info.scope ?? [])
            .filter((s): s is { label: string; value: string } => !!s.value)
            .slice(0, 40),
        notes: (info.notes ?? []).filter((n): n is string => !!n).slice(0, 60),
        blocks,
    };
}

/** What a page's buttons hold, in the order a reader meets them. */
export function inReadingOrder(items: Exportable[]): ExportBlock[] {
    return items
        .map((item) => ({ item, el: item.element() }))
        .sort((a, b) => {
            // A part that is not on the page goes last, so the order never depends on it.
            if (!a.el || !b.el) return Number(!a.el) - Number(!b.el);
            return a.el.compareDocumentPosition(b.el) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1;
        })
        .flatMap(({ item }) => item.blocks());
}
