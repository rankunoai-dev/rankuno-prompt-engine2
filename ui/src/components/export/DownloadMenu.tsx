/** The format menu behind every download button, and the download itself. */
import { useState } from "react";
import { App, Button, Dropdown } from "antd";
import { DownloadOutlined } from "@ant-design/icons";
import { postForFile } from "@/api/client";
import type { ExportDocument, FileFormat } from "@/lib/exports/doc";

const FORMATS: { key: FileFormat; label: string }[] = [
    { key: "pdf", label: "PDF" },
    { key: "docx", label: "Word" },
    { key: "xlsx", label: "Excel" },
    { key: "csv", label: "CSV" },
];

function save(blob: Blob, name: string) {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = name;
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    // The browser reads the blob after the click returns; revoking now can cancel it.
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

interface Props {
    label: string;
    /** Shown beside the icon; the icon stands alone when left out. */
    text?: string;
    build: () => ExportDocument;
}

export function DownloadMenu({ label, text, build }: Props) {
    const { message } = App.useApp();
    const [busy, setBusy] = useState(false);

    const download = async (format: FileFormat) => {
        setBusy(true);
        try {
            const document = build();
            if (!document.blocks.length) {
                message.info("There is nothing to download here yet.");
                return;
            }
            const { blob, name } = await postForFile("/api/export", document, { format });
            save(blob, name ?? `export.${format}`);
        } catch (err) {
            message.error(err instanceof Error ? err.message : "The file could not be made.");
        } finally {
            setBusy(false);
        }
    };

    return (
        <Dropdown
            trigger={["click"]}
            disabled={busy}
            menu={{
                items: FORMATS,
                onClick: ({ key, domEvent }) => {
                    domEvent.stopPropagation();
                    void download(key as FileFormat);
                },
            }}
        >
            <Button
                size="small"
                type={text ? "default" : "text"}
                icon={<DownloadOutlined />}
                loading={busy}
                aria-label={label}
                onClick={(e) => e.stopPropagation()}
            >
                {text}
            </Button>
        </Dropdown>
    );
}
