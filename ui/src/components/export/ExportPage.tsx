/** Wraps a page so its parts can be saved one by one, or all in one file. */
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { DownloadMenu } from "./DownloadMenu";
import {
    ExportContext,
    documentOf,
    inReadingOrder,
    type ExportScope,
    type Exportable,
    type PageInfo,
} from "./context";

export function ExportPage({ children, ...info }: PageInfo & { children: ReactNode }) {
    const items = useRef(new Set<Exportable>());
    // A page with nothing on it yet (no log imported) has nothing to offer.
    const [parts, setParts] = useState(0);
    const latest = useRef<PageInfo>(info);
    useEffect(() => {
        latest.current = info;
    });
    const scope = useMemo<ExportScope>(
        () => ({
            info: () => latest.current,
            register: (item) => {
                items.current.add(item);
                setParts(items.current.size);
                return () => {
                    items.current.delete(item);
                    setParts(items.current.size);
                };
            },
        }),
        [],
    );
    return (
        <ExportContext.Provider value={scope}>
            {parts > 0 && (
                <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 8 }}>
                    <DownloadMenu
                        label={`Download the ${info.title} page`}
                        text="Download page"
                        build={() => documentOf(latest.current, inReadingOrder([...items.current]))}
                    />
                </div>
            )}
            {children}
        </ExportContext.Provider>
    );
}
