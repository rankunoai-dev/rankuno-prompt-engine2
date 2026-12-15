/**
 * Import prompts from a file or pasted text, or add one prompt.
 *
 * Plain text is read in the browser. A spreadsheet, a Word document, a CSV or a
 * TSV goes to the server, which reads it and sends back what it found - see
 * `SERVER_READ` below for why each one. Either way the result lands in the box
 * below as editable text, and nothing is written until Import is pressed: a
 * prompt id is minted once and never recomputed (ADR 0016), so a bad parse has
 * to be caught before the write, not after it.
 */
import { useState } from "react";
import { App, Alert, Button, Card, Col, Input, Row, Space, Typography, Upload } from "antd";
import { UploadOutlined } from "@ant-design/icons";
import { useAddPrompt, useImportPrompts } from "@/api/mutations";
import { useImportPromptFile } from "@/api/queries";
import { parseImportText } from "@/lib/promptView";

/**
 * A file's bytes, via FileReader.
 *
 * Not `file.arrayBuffer()`: that method is missing from older DOM
 * implementations, including the one the tests run against, and its absence
 * only shows up at the moment someone uploads a real spreadsheet.
 */
function readBytes(file: File): Promise<ArrayBuffer> {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result as ArrayBuffer);
        reader.onerror = () => reject(new Error("Could not read that file."));
        reader.readAsArrayBuffer(file);
    });
}

/**
 * Extensions the server parses rather than the browser.
 *
 * Spreadsheets and Word because they are ZIPs of XML. CSV and TSV because they
 * have headers and delimiters, and reading them here would put a `Prompt`
 * header row in the box as a prompt - the server already knows to skip it.
 * Plain text is left alone: it is already the format the box expects.
 */
const SERVER_READ = [".xlsx", ".xlsm", ".docx", ".csv", ".tsv"];

const ACCEPT = ".txt,.csv,.tsv,.xlsx,.xlsm,.docx";

export function ImportCard({ projectId }: { projectId: string }) {
    const { message } = App.useApp();
    const importPrompts = useImportPrompts(projectId);
    const addPrompt = useAddPrompt(projectId);
    const [text, setText] = useState("");
    const [single, setSingle] = useState("");
    const [keyword, setKeyword] = useState("");
    const [subtopic, setSubtopic] = useState("");
    const readOnServer = useImportPromptFile(projectId);
    const [source, setSource] = useState<string | null>(null);
    const parsed = parseImportText(text);

    const readFile = (file: File) => {
        const name = file.name.toLowerCase();
        if (SERVER_READ.some((ext) => name.endsWith(ext))) {
            void readBytes(file)
                .then((bytes) =>
                    readOnServer.mutateAsync({ filename: file.name, bytes, preview: true }),
                )
                .then((result) => {
                    setText(
                        result.parsed
                            .map((row) =>
                                [row.prompt_text, row.keyword ?? "", row.subtopic ?? ""]
                                    .join(" | ")
                                    .replace(/( \| )+$/, ""),
                            )
                            .join("\n"),
                    );
                    setSource(`${file.name} — ${result.found} prompt(s) found`);
                })
                .catch((err: unknown) => {
                    setSource(null);
                    message.error(err instanceof Error ? err.message : "Could not read that file.");
                });
            return;
        }
        const reader = new FileReader();
        reader.onload = () => {
            setText(String(reader.result ?? ""));
            setSource(file.name);
        };
        reader.onerror = () => message.error("Could not read that file.");
        reader.readAsText(file);
    };

    return (
        <Card title="Add prompts">
            <Row gutter={[24, 16]}>
                <Col xs={24} lg={14}>
                    <Space direction="vertical" style={{ width: "100%" }} size={8}>
                        <Space wrap>
                            <Upload
                                accept={ACCEPT}
                                showUploadList={false}
                                beforeUpload={(file) => {
                                    readFile(file);
                                    return false;
                                }}
                            >
                                <Button icon={<UploadOutlined />} loading={readOnServer.isPending}>
                                    Choose a prompts file
                                </Button>
                            </Upload>
                            <Typography.Text type="secondary">
                                Excel, Word, CSV or plain text. One prompt per line or per row; a
                                column headed <code>Prompt</code>, <code>Keyword</code> or{" "}
                                <code>Section</code> is used when present.
                            </Typography.Text>
                        </Space>
                        {source && (
                            <Alert
                                type="info"
                                showIcon
                                message={source}
                                description="Check the prompts below before importing. Nothing has been saved yet."
                            />
                        )}
                        <Input.TextArea
                            aria-label="Prompts to import"
                            rows={5}
                            value={text}
                            onChange={(e) => setText(e.target.value)}
                            placeholder={
                                "How do I implement GEP procurement software? | gep implementation | Implementation"
                            }
                        />
                        <Space>
                            <Button
                                type="primary"
                                disabled={!parsed.length}
                                loading={importPrompts.isPending}
                                onClick={async () => {
                                    try {
                                        const added = await importPrompts.mutateAsync(text);
                                        message.success(`Imported ${added.length} prompt(s).`);
                                        setText("");
                                    } catch (err) {
                                        message.error(
                                            err instanceof Error ? err.message : "Import failed.",
                                        );
                                    }
                                }}
                            >
                                {parsed.length ? `Import ${parsed.length} prompt(s)` : "Import"}
                            </Button>
                        </Space>
                    </Space>
                </Col>
                <Col xs={24} lg={10}>
                    <Space direction="vertical" style={{ width: "100%" }} size={8}>
                        <Input
                            aria-label="New prompt text"
                            placeholder="Type one prompt exactly as a user would ask it"
                            value={single}
                            onChange={(e) => setSingle(e.target.value)}
                        />
                        <Space.Compact block>
                            <Input
                                aria-label="Keyword"
                                placeholder="keyword (optional)"
                                value={keyword}
                                onChange={(e) => setKeyword(e.target.value)}
                            />
                            <Input
                                aria-label="Subtopic"
                                placeholder="subtopic (optional)"
                                value={subtopic}
                                onChange={(e) => setSubtopic(e.target.value)}
                            />
                        </Space.Compact>
                        <Button
                            disabled={single.trim().length < 3}
                            loading={addPrompt.isPending}
                            onClick={async () => {
                                try {
                                    await addPrompt.mutateAsync({
                                        prompt_text: single.trim(),
                                        keyword: keyword.trim() || null,
                                        subtopic: subtopic.trim() || null,
                                        important: false,
                                        enabled: true,
                                    });
                                    message.success("Prompt added.");
                                    setSingle("");
                                    setKeyword("");
                                    setSubtopic("");
                                } catch (err) {
                                    message.error(
                                        err instanceof Error
                                            ? err.message
                                            : "Could not add the prompt.",
                                    );
                                }
                            }}
                        >
                            Add prompt
                        </Button>
                    </Space>
                </Col>
            </Row>
        </Card>
    );
}
