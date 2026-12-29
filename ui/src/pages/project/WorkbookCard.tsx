/**
 * Data workbooks over a chosen set of captures (ADR 0029).
 *
 * The dialog's whole job is to stop someone pooling captures they did not mean
 * to pool. It shows what the selection resolves to before anything is queued -
 * how many captures, which dates, how many answers behind the rates - because
 * "average over several runs" is the one request where a wrong selection
 * produces a plausible-looking number rather than an error.
 */
import { useMemo, useState } from "react";
import {
    Alert,
    App,
    Button,
    Card,
    Checkbox,
    DatePicker,
    Form,
    Input,
    Modal,
    Radio,
    Space,
    Switch,
    Table,
    Tag,
    Tooltip,
    Typography,
} from "antd";
import { FileExcelOutlined } from "@ant-design/icons";
import type { Dayjs } from "dayjs";
import dayjs from "dayjs";
import type { ExportFormat, Project, RunRow, WorkbookRequest } from "@/api/endpoints";
import { useCreateWorkbook, useRuns } from "@/api/queries";
import { fmtDateTime } from "@/app/format";

type Mode = "latest" | "date" | "runs";

/** Captures grouped by the UTC day they started, newest day first. */
function byDay(runs: RunRow[]): { day: string; runs: RunRow[] }[] {
    const groups = new Map<string, RunRow[]>();
    for (const run of runs) {
        const day = run.started_at.slice(0, 10);
        groups.set(day, [...(groups.get(day) ?? []), run]);
    }
    return [...groups.entries()]
        .sort((a, b) => b[0].localeCompare(a[0]))
        .map(([day, rows]) => ({ day, runs: rows }));
}

export function WorkbookDialog({
    project,
    open,
    onClose,
}: {
    project: Project;
    open: boolean;
    onClose: () => void;
}) {
    const { message } = App.useApp();
    const create = useCreateWorkbook(project.id);
    const { data: runs, isLoading } = useRuns(project.id);
    const [mode, setMode] = useState<Mode>("latest");
    const [day, setDay] = useState<Dayjs | null>(null);
    const [picked, setPicked] = useState<string[]>([]);
    const [market, setMarket] = useState("");
    const [title, setTitle] = useState("");
    const [collapse, setCollapse] = useState(true);
    const [summary, setSummary] = useState(true);
    const [gaps, setGaps] = useState(true);
    const [formats, setFormats] = useState<ExportFormat[]>(["xlsx"]);

    const rows = useMemo(() => runs ?? [], [runs]);
    const days = useMemo(() => byDay(rows), [rows]);
    const ranDays = useMemo(() => new Set(days.map((d) => d.day)), [days]);

    /** The captures this selection actually covers — the number shown to the user. */
    const selected = useMemo(() => {
        if (mode === "runs") return rows.filter((r) => picked.includes(r.run_id));
        if (mode === "date") {
            const key = day?.format("YYYY-MM-DD");
            return key ? rows.filter((r) => r.started_at.slice(0, 10) === key) : [];
        }
        return rows.slice(0, 1);
    }, [mode, rows, picked, day]);

    const answers = selected.reduce(
        (sum, r) => sum + Math.max(r.engine_calls - r.failed_engine_calls, 0),
        0,
    );
    const pooled = selected.length > 1;
    const ready = mode === "latest" ? rows.length > 0 : selected.length > 0;

    const submit = async () => {
        const body: WorkbookRequest = {
            market: market.trim() || project.client.lob.slice(0, 31),
            title: title.trim() || null,
            collapse_identical: collapse,
            include_summary: summary,
            include_gap_analysis: gaps,
            // The server default; the card has no switch for it yet (ADR 0032).
            include_sentiment: true,
            // Excel is always produced: it is the workbook, not an extra.
            formats: ["xlsx", ...formats.filter((f) => f !== "xlsx")],
            run_ids: mode === "runs" ? picked : [],
            on_date: mode === "date" && day ? day.format("YYYY-MM-DD") : null,
            date_from: null,
            date_to: null,
            extra_media_domains: [],
        };
        try {
            await create.mutateAsync(body);
            message.success(
                pooled ? `Workbook queued over ${selected.length} captures.` : "Workbook queued.",
            );
            onClose();
        } catch (error) {
            message.error(error instanceof Error ? error.message : "Could not queue the workbook.");
        }
    };

    return (
        <Modal
            open={open}
            onCancel={onClose}
            onOk={submit}
            okText="Generate"
            okButtonProps={{ disabled: !ready }}
            confirmLoading={create.isPending}
            title="Download a data workbook"
            width={720}
            destroyOnHidden
        >
            <Typography.Paragraph type="secondary">
                One row per prompt and platform, with every citation, every mention and the full
                answers behind the numbers. It spends no vendor money — this reads captures you have
                already paid for.
            </Typography.Paragraph>

            <Form layout="vertical">
                <Form.Item label="Which captures">
                    <Radio.Group
                        value={mode}
                        onChange={(e) => setMode(e.target.value as Mode)}
                        optionType="button"
                        buttonStyle="solid"
                    >
                        <Radio.Button value="latest">Most recent</Radio.Button>
                        <Radio.Button value="date">A particular date</Radio.Button>
                        <Radio.Button value="runs">Pick several</Radio.Button>
                    </Radio.Group>
                </Form.Item>

                {mode === "date" && (
                    <Form.Item
                        label="Date"
                        extra="Every capture that started on this day, pooled into one set of numbers. Dates with no capture cannot be chosen."
                    >
                        <DatePicker
                            value={day}
                            onChange={setDay}
                            aria-label="Capture date"
                            disabledDate={(d) => !ranDays.has(d.format("YYYY-MM-DD"))}
                            style={{ width: 240 }}
                        />
                    </Form.Item>
                )}

                {mode === "runs" && (
                    <Form.Item label="Captures" extra="Tick the captures to pool.">
                        <Table<RunRow>
                            size="small"
                            loading={isLoading}
                            dataSource={rows}
                            rowKey="run_id"
                            pagination={{ pageSize: 6, hideOnSinglePage: true }}
                            rowSelection={{
                                selectedRowKeys: picked,
                                onChange: (keys) => setPicked(keys.map(String)),
                            }}
                            columns={[
                                {
                                    title: "Started",
                                    dataIndex: "started_at",
                                    render: (value: string) => fmtDateTime(value),
                                },
                                { title: "Prompts", dataIndex: "prompts_selected", width: 90 },
                                {
                                    title: "Answers",
                                    key: "answers",
                                    width: 110,
                                    render: (_: unknown, r: RunRow) => (
                                        <Tooltip
                                            title={
                                                r.failed_engine_calls
                                                    ? `${r.failed_engine_calls} call(s) failed and are excluded from the rates`
                                                    : undefined
                                            }
                                        >
                                            {r.engine_calls - r.failed_engine_calls}
                                            {r.failed_engine_calls > 0 && (
                                                <Typography.Text type="secondary">
                                                    {" "}
                                                    / {r.engine_calls}
                                                </Typography.Text>
                                            )}
                                        </Tooltip>
                                    ),
                                },
                            ]}
                        />
                    </Form.Item>
                )}

                {ready && (
                    <Alert
                        type={pooled ? "warning" : "info"}
                        showIcon
                        style={{ marginBottom: 16 }}
                        message={
                            pooled
                                ? `Pooling ${selected.length} captures — about ${answers} answers`
                                : `One capture — about ${answers} answers`
                        }
                        description={
                            pooled ? (
                                <span>
                                    Rates will be the share of all{" "}
                                    <strong>{answers} individual answers</strong> that cited or
                                    named the brand, not the average of each capture&rsquo;s
                                    percentage. Each capture&rsquo;s own figure stays in its own
                                    column so you can see whether they agreed. Pooling more captures
                                    narrows the confidence range on every rate.
                                </span>
                            ) : (
                                <span>
                                    {selected
                                        .map((r) => dayjs(r.started_at).format("D MMM YYYY HH:mm"))
                                        .join(", ")}
                                    . Rates from a single capture carry a wide range; pool two or
                                    more to narrow it.
                                </span>
                            )
                        }
                    />
                )}
                {!ready && mode !== "latest" && (
                    <Alert
                        type="info"
                        showIcon
                        style={{ marginBottom: 16 }}
                        message="Nothing selected yet"
                        description="Choose a date or tick at least one capture."
                    />
                )}

                <Space size={16} style={{ display: "flex", alignItems: "flex-start" }}>
                    <Form.Item
                        label="Sheet name"
                        extra="The market, e.g. Canada."
                        style={{ flex: 1 }}
                    >
                        <Input
                            value={market}
                            onChange={(e) => setMarket(e.target.value)}
                            placeholder={project.client.lob}
                            maxLength={31}
                            aria-label="Sheet name"
                        />
                    </Form.Item>
                    <Form.Item label="Title" extra="Shown in the list." style={{ flex: 1 }}>
                        <Input
                            value={title}
                            onChange={(e) => setTitle(e.target.value)}
                            placeholder="Canada data workbook"
                            maxLength={120}
                            aria-label="Workbook title"
                        />
                    </Form.Item>
                </Space>

                <Form.Item
                    label="Sheets to include"
                    extra="The market sheet, the answers and the method are always there. These two are the read-first pages."
                >
                    <Space direction="vertical" size={4}>
                        <Checkbox checked={summary} onChange={(e) => setSummary(e.target.checked)}>
                            Summary &mdash; platform standings and the four gap buckets on one page
                        </Checkbox>
                        <Checkbox checked={gaps} onChange={(e) => setGaps(e.target.checked)}>
                            Gap analysis &mdash; one row per prompt and platform, with the Google
                            rank and the evidence behind each gap
                        </Checkbox>
                    </Space>
                </Form.Item>

                <Form.Item
                    label="Also produce"
                    extra="Extra files alongside the workbook, downloadable from the same row. Only Excel carries the highlighting and the separate sheets."
                >
                    <Checkbox.Group
                        value={formats.filter((f) => f !== "xlsx")}
                        onChange={(value) => setFormats(["xlsx", ...(value as ExportFormat[])])}
                        options={[
                            { label: "CSV (the market sheet, flat)", value: "csv" },
                            { label: "JSON (the counts behind every sheet)", value: "json" },
                        ]}
                    />
                </Form.Item>

                <Form.Item
                    label="Identical answers"
                    extra="Two byte-identical answers are one observation, however many times the platform served them. Keeping them inflates every rate's denominator."
                >
                    <Switch
                        checked={collapse}
                        onChange={setCollapse}
                        checkedChildren="Count once"
                        unCheckedChildren="Keep both"
                        aria-label="Collapse identical answers"
                    />
                </Form.Item>
            </Form>
        </Modal>
    );
}

export function WorkbookCard({ project, onOpen }: { project: Project; onOpen: () => void }) {
    const { data: runs } = useRuns(project.id);
    const count = runs?.length ?? 0;
    return (
        <Card
            title="Data workbooks"
            extra={
                <Button
                    type="primary"
                    icon={<FileExcelOutlined />}
                    onClick={onOpen}
                    disabled={count === 0}
                >
                    Download a workbook
                </Button>
            }
        >
            <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
                The analyst&rsquo;s sheet: one row per prompt and platform, with the citations, the
                mentions in context and the full answers. Pick one capture, every capture from a
                particular date, or several to pool — pooled rates are computed across all the
                answers, and each capture keeps its own column.
            </Typography.Paragraph>
            <Space size={6} wrap>
                <Tag>{count} capture(s) available</Tag>
                <Tag color="blue">Reads stored answers only</Tag>
                <Tag color="green">No vendor spend</Tag>
            </Space>
        </Card>
    );
}
