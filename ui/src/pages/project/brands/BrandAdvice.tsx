/**
 * Priorities and advice (ADR 0042). A priority is a gap this page's own tables
 * show, counted and ranked by code inside its section. An advice card is a
 * model's wording of one gap: the server let it through only if every figure
 * in it belongs to a fact it cites, and it stays marked as not reviewed until
 * an owner approves it here. Nothing on this page calls a model.
 */
import { Alert, App, Button, Card, Col, Row, Skeleton, Space, Tag, Typography } from "antd";
import type {
    AdviceCard,
    AdviceRuling,
    AdviceStatus,
    BrandAdvice,
    BrandFilters,
} from "@/api/endpoints";
import { useBrandAdvice, useRuleAdvice } from "@/api/queries";
import { fmtDate } from "@/app/format";
import { ExportButton } from "@/components/export";
import {
    ADVICE_STATUS_LABEL,
    FRESHNESS_LABEL,
    adviceSummary,
    bySection,
    freshness,
    sizeText,
    type AdviceGroup,
    type Gap,
} from "@/lib/brandAdvice";
import { counted } from "@/lib/brandView";
import { adviceBlocks } from "@/lib/exports/brands";

/** Who a ruling made on this page is recorded as: the page knows no person. */
const DECIDED_BY = "owner, in the app";
const STATUS_COLOUR: Record<AdviceStatus, string> = {
    approved: "green",
    pending: "gold",
    dismissed: "default",
};
const SMALL = { fontSize: 12 } as const;
const PLAIN_LIST = { margin: 0, paddingInlineStart: 18 } as const;

type Rule = (card: AdviceCard, status: AdviceStatus, done: string) => void;

function Facts({ card }: { card: AdviceCard }) {
    return (
        <details style={{ marginTop: 6 }}>
            <summary style={{ ...SMALL, cursor: "pointer" }}>
                The {counted(card.facts.length, "fact")} it was written from
            </summary>
            <ul style={{ ...PLAIN_LIST, ...SMALL, color: "var(--ant-color-text-secondary)" }}>
                {card.facts.map((fact) => (
                    <li key={fact.fact_id}>{fact.statement}</li>
                ))}
            </ul>
        </details>
    );
}

/** What changed since the card was written, in the server's own sentences. */
function Moved({ card }: { card: AdviceCard }) {
    const state = freshness(card);
    if (state === "current") return null;
    return (
        <Alert
            type="warning"
            showIcon
            style={{ marginTop: 8 }}
            message={
                state === "closed"
                    ? "The gap this card is about is no longer in the list."
                    : "Written before the latest answers were read."
            }
            description={
                card.moved.length > 0 && (
                    <ul style={{ ...PLAIN_LIST, ...SMALL }}>
                        {card.moved.map((change) => (
                            <li key={change.fact_id}>
                                Then: {change.was}{" "}
                                {change.now ? `Now: ${change.now}` : "Now: no longer counted."}
                            </li>
                        ))}
                    </ul>
                )
            }
        />
    );
}

function Rulings({ card, rule, busy }: { card: AdviceCard; rule: Rule; busy: boolean }) {
    return (
        <Space size={4} wrap style={{ marginTop: 8 }}>
            {card.status !== "approved" && (
                <Button
                    size="small"
                    type="primary"
                    ghost
                    disabled={busy}
                    aria-label={`Approve advice: ${card.title}`}
                    onClick={() => rule(card, "approved", "Approved.")}
                >
                    Approve
                </Button>
            )}
            {card.status !== "dismissed" && (
                <Button
                    size="small"
                    disabled={busy}
                    aria-label={`Dismiss advice: ${card.title}`}
                    onClick={() => rule(card, "dismissed", "Dismissed.")}
                >
                    Dismiss
                </Button>
            )}
            {card.status !== "pending" && (
                <Button
                    size="small"
                    type="text"
                    disabled={busy}
                    aria-label={`Mark advice as not reviewed: ${card.title}`}
                    onClick={() => rule(card, "pending", "Back to not reviewed.")}
                >
                    Undo
                </Button>
            )}
        </Space>
    );
}

/** One card. The words are a model's and are printed as text, never as markup. */
function AdviceCardView({ card, rule, busy }: { card: AdviceCard; rule: Rule; busy: boolean }) {
    const state = freshness(card);
    const dismissed = card.status === "dismissed";
    return (
        <div
            data-testid={`advice-card-${card.advice_id}`}
            style={{
                marginTop: 8,
                padding: "8px 10px",
                border: "1px solid var(--ant-color-border-secondary)",
                borderRadius: 6,
                opacity: dismissed ? 0.75 : 1,
            }}
        >
            <Space size={6} wrap>
                <Tag color={STATUS_COLOUR[card.status]} style={{ marginInlineEnd: 0 }}>
                    {ADVICE_STATUS_LABEL[card.status]}
                </Tag>
                {state !== "current" && (
                    <Tag color="orange" style={{ marginInlineEnd: 0 }}>
                        {FRESHNESS_LABEL[state]}
                    </Tag>
                )}
                <Typography.Text type="secondary" style={SMALL}>
                    Written by a model ({card.model || "not recorded"}) on{" "}
                    {fmtDate(card.created_at)}
                    {card.status !== "pending" && card.decided_by
                        ? ` · ${ADVICE_STATUS_LABEL[card.status].toLowerCase()} by ${card.decided_by}`
                        : ""}
                </Typography.Text>
            </Space>
            <Typography.Paragraph strong style={{ margin: "6px 0 0" }}>
                {card.title}
            </Typography.Paragraph>
            {!dismissed && (
                <>
                    <Typography.Paragraph style={{ margin: "4px 0 0" }}>
                        {card.body}
                    </Typography.Paragraph>
                    {card.steps.length > 0 && (
                        <ol style={{ ...PLAIN_LIST, marginTop: 4 }}>
                            {card.steps.map((step, index) => (
                                <li key={`${index}:${step}`}>{step}</li>
                            ))}
                        </ol>
                    )}
                    <Moved card={card} />
                    <Facts card={card} />
                </>
            )}
            <div>
                <Rulings card={card} rule={rule} busy={busy} />
            </div>
        </div>
    );
}

function GapItem({
    gap,
    filtered,
    rule,
    busy,
}: {
    gap: Gap;
    filtered: boolean;
    rule: Rule;
    busy: boolean;
}) {
    const { priority, card } = gap;
    return (
        <li data-testid={`gap-${priority.key}`} style={{ marginBottom: 14 }}>
            <Space size={6} wrap>
                <Typography.Text strong>
                    {priority.rank}. {priority.title}
                </Typography.Text>
                <Tag style={{ marginInlineEnd: 0 }}>{sizeText(priority)}</Tag>
                {priority.unreviewed && (
                    <Tag color="gold" style={{ marginInlineEnd: 0 }}>
                        Theme not reviewed
                    </Tag>
                )}
            </Space>
            <ul style={{ ...PLAIN_LIST, ...SMALL, color: "var(--ant-color-text-secondary)" }}>
                {priority.facts.map((fact) => (
                    <li key={fact.fact_id}>{fact.statement}</li>
                ))}
            </ul>
            {card ? (
                <AdviceCardView card={card} rule={rule} busy={busy} />
            ) : (
                !filtered && (
                    <Typography.Text type="secondary" style={SMALL}>
                        No advice has been written about this gap.
                    </Typography.Text>
                )
            )}
        </li>
    );
}

function Group({
    group,
    filtered,
    rule,
    busy,
}: {
    group: AdviceGroup;
    filtered: boolean;
    rule: Rule;
    busy: boolean;
}) {
    return (
        <Card
            size="small"
            title={group.label}
            data-testid={`advice-${group.section}`}
            style={{ height: "100%" }}
        >
            {group.gaps.length > 0 && (
                <ol style={{ margin: 0, paddingInlineStart: 0, listStyle: "none" }}>
                    {group.gaps.map((gap) => (
                        <GapItem
                            key={gap.priority.key}
                            gap={gap}
                            filtered={filtered}
                            rule={rule}
                            busy={busy}
                        />
                    ))}
                </ol>
            )}
            {group.earlier.length > 0 && (
                <div data-testid={`advice-earlier-${group.section}`}>
                    <Typography.Text type="secondary" style={SMALL}>
                        Advice about a gap that is no longer listed
                    </Typography.Text>
                    {group.earlier.map((card) => (
                        <AdviceCardView key={card.advice_id} card={card} rule={rule} busy={busy} />
                    ))}
                </div>
            )}
        </Card>
    );
}

function Notes({ view }: { view: BrandAdvice }) {
    if (!view.notes.length) return null;
    return (
        <ul
            data-testid="advice-notes"
            style={{
                ...PLAIN_LIST,
                ...SMALL,
                marginBottom: 12,
                color: "var(--ant-color-text-secondary)",
            }}
        >
            {view.notes.map((note) => (
                <li key={note}>{note}</li>
            ))}
        </ul>
    );
}

export function BrandAdviceSection({
    projectId,
    filters,
}: {
    projectId: string;
    /** The page's own filters and period: priorities count the same answers. */
    filters: BrandFilters;
}) {
    const { message } = App.useApp();
    const { data: view, isLoading, error } = useBrandAdvice(projectId, filters);
    const ruling = useRuleAdvice(projectId);
    const rule: Rule = (card, status, done) => {
        const body: AdviceRuling = { status, decided_by: DECIDED_BY };
        ruling.mutate(
            { adviceId: card.advice_id, body },
            {
                onSuccess: () => void message.success(done),
                onError: (err) =>
                    void message.error(
                        err instanceof Error ? err.message : "The card could not be changed.",
                    ),
            },
        );
    };
    const groups = view ? bySection(view) : [];
    const unwritten =
        view !== undefined &&
        !view.filtered &&
        view.priorities.length > 0 &&
        view.cards.length === 0;
    return (
        <section aria-label="Priorities and advice" data-testid="brand-advice">
            <div
                style={{
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "center",
                    gap: 12,
                    margin: "20px 0 12px",
                }}
            >
                <Typography.Text strong>Priorities and advice</Typography.Text>
                {view && view.priorities.length + view.cards.length > 0 && (
                    <Typography.Text type="secondary" data-testid="advice-scope">
                        {adviceSummary(view)}
                    </Typography.Text>
                )}
                {view && view.priorities.length + view.cards.length > 0 && (
                    <ExportButton title="Priorities and advice" blocks={() => adviceBlocks(view)} />
                )}
            </div>
            {isLoading ? (
                <Skeleton active paragraph={{ rows: 4 }} />
            ) : error || !view ? (
                <Alert
                    type="error"
                    showIcon
                    message={
                        error instanceof Error ? error.message : "The priorities could not be read."
                    }
                />
            ) : (
                <>
                    <Typography.Paragraph type="secondary" style={{ ...SMALL, marginBottom: 8 }}>
                        Each priority is a gap counted from the tables above, the largest first
                        within its section; a difference too close to call is not listed. The
                        sentences under a priority are its evidence.
                    </Typography.Paragraph>
                    <Notes view={view} />
                    {unwritten && (
                        <Alert
                            type="info"
                            showIcon
                            data-testid="no-advice"
                            style={{ marginBottom: 12 }}
                            message="No advice has been written for this period"
                            description={
                                <>
                                    An owner has a model write advice about the largest gaps from
                                    the command line:{" "}
                                    <Typography.Text code>
                                        python scripts/research.py advice --project {projectId}
                                    </Typography.Text>
                                    . That command lists the gaps, prints its price and spends
                                    nothing; it runs only when repeated with{" "}
                                    <Typography.Text code>--approve-spend</Typography.Text>.
                                </>
                            }
                        />
                    )}
                    <Row gutter={[12, 12]}>
                        {groups.map((group) => (
                            <Col xs={24} xl={12} key={group.section}>
                                <Group
                                    group={group}
                                    filtered={view.filtered}
                                    rule={rule}
                                    busy={ruling.isPending}
                                />
                            </Col>
                        ))}
                    </Row>
                </>
            )}
        </section>
    );
}
