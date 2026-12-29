/**
 * The Crawler logs tab as a file. Built from the per-day and per-page counts
 * only: no address, log line, referer or user agent reaches the browser, so
 * none can reach a file (ADR 0022).
 */
import type {
    BotSummary,
    CrawlerImportRecord,
    CrawlerLogView,
    FetchedNotCited,
    FunnelPage,
} from "@/api/endpoints";
import { ENGINE_LABEL } from "@/app/theme";
import { BASIS_LABEL, FORMAT_LABEL, MATCH_TAG, PURPOSE } from "@/lib/crawlerLog";
import { figures, link, prose, table, type ExportBlock } from "./doc";

const platform = (engine: string | null | undefined) =>
    engine ? (ENGINE_LABEL[engine] ?? engine) : null;
const purpose = (p: string) => PURPOSE[p]?.label ?? p;
const sum = (counts: Record<string, number> | undefined) =>
    Object.values(counts ?? {}).reduce((total, n) => total + Number(n), 0);

export const coverageNote = (view: CrawlerLogView) =>
    `Logs cover ${view.covered_days} of the last ${view.days} days. A day no log covers is unknown, not a day without crawlers.`;

export function coverageBlocks(view: CrawlerLogView): ExportBlock[] {
    const stealth = Object.entries(view.stealth ?? {});
    return [
        ...figures("Coverage", [
            { label: "Days covered", value: view.covered_days, note: `of the last ${view.days}` },
            { label: "From", value: view.since, kind: "date" },
            { label: "To", value: view.until, kind: "date" },
        ]),
        ...prose(
            stealth.length ? "Crawlers that did not say who they were" : null,
            stealth.map(
                ([vendor, hits]) =>
                    `${Number(hits).toLocaleString("en-US")} requests came from ${vendor}'s published crawler addresses without naming a crawler.`,
            ),
        ),
    ];
}

export const botBlocks = (rows: BotSummary[]): ExportBlock[] => [
    table(
        "Which crawlers came",
        rows,
        [
            { title: "Crawler", value: (b) => b.bot },
            { title: "Vendor", value: (b) => b.vendor },
            { title: "Purpose", value: (b) => purpose(b.purpose) },
            { title: "Platform", value: (b) => platform(b.engine) },
            { title: "Fetches", kind: "number", value: (b) => b.hits },
            {
                title: "Verified",
                kind: "number",
                note: "Came from an address the vendor publishes",
                value: (b) => b.verified_hits,
                blank: "cannot be verified",
            },
            { title: "Blocked", kind: "number", value: (b) => b.blocked },
            { title: "Pages", kind: "number", value: (b) => b.pages },
            { title: "Last seen", kind: "datetime", value: (b) => b.last_seen },
        ],
        { empty: "No named crawler fetched a page in this window." },
    ),
];

export const neverCitedBlocks = (rows: FetchedNotCited[]): ExportBlock[] => [
    table(
        "Fetched, never cited",
        rows,
        [
            { title: "Page", kind: "link", value: (r) => link(`https://${r.url_key}`, r.url_key) },
            { title: "Crawler", value: (r) => r.bot },
            { title: "Platform", value: (r) => platform(r.engine) },
            { title: "Fetches", kind: "number", value: (r) => r.fetches },
            { title: "Days", kind: "number", value: (r) => r.days },
            { title: "Blocked", kind: "number", value: (r) => r.blocked },
            {
                title: "Answers that read it",
                kind: "number",
                note: "Only ChatGPT reports what it read",
                value: (r) => r.consulted,
                blank: "not reported",
            },
            {
                title: "Searches it could have answered",
                kind: "list",
                value: (r) => r.queries ?? [],
                dataOnly: true,
            },
        ],
        {
            basis: "Pages a crawler fetched successfully at least three times whose platform, over at least three answers, never cited them.",
            empty: "No page meets that rule in this window.",
        },
    ),
];

const state = (p: FunnelPage) =>
    p.match === "near"
        ? "Cited as a variant"
        : p.match === "exact"
          ? "Cited"
          : (MATCH_TAG[p.match]?.label ?? "Never cited");

export function funnelBlocks(rows: FunnelPage[], filters: string | null): ExportBlock[] {
    const fetches = rows.flatMap((p) => p.fetches.map((f) => ({ ...f, page: p.url_key })));
    return [
        table(
            "Pages: fetched, read, cited",
            rows,
            [
                {
                    title: "Page",
                    kind: "link",
                    value: (p) => link(`https://${p.url_key}`, p.url_key),
                },
                { title: "Fetches", kind: "number", value: (p) => p.total_fetches },
                { title: "Served", kind: "number", value: (p) => p.ok_fetches },
                {
                    title: "Read",
                    kind: "number",
                    note: "Answers that read the page; only ChatGPT reports it",
                    value: (p) => p.consulted,
                    blank: "not reported",
                },
                { title: "Cited", kind: "number", value: (p) => sum(p.cited) },
                { title: "Result", value: state },
                { title: "Last fetch", kind: "date", value: (p) => p.last_fetch },
                { title: "Last cited", kind: "date", value: (p) => p.last_cited },
                {
                    title: "Cited on",
                    kind: "list",
                    dataOnly: true,
                    value: (p) =>
                        Object.entries(p.cited ?? {}).map(([e, n]) => `${platform(e)}: ${n}`),
                },
                {
                    title: "Cited variants",
                    kind: "list",
                    dataOnly: true,
                    value: (p) => p.near_urls ?? [],
                },
                { title: "Asset file", kind: "flag", dataOnly: true, value: (p) => p.is_asset },
                {
                    title: "Only ever redirected",
                    kind: "flag",
                    dataOnly: true,
                    value: (p) => p.redirected_only,
                },
            ],
            {
                basis: filters ?? "Every page a crawler requested.",
                empty: "No page matches these filters.",
            },
        ),
        table("Fetches per page and crawler", fetches, [
            { title: "Page", value: (f) => f.page },
            { title: "Crawler", value: (f) => f.bot },
            { title: "Purpose", value: (f) => purpose(f.purpose) },
            { title: "Fetches", kind: "number", value: (f) => f.hits },
            { title: "Served", kind: "number", value: (f) => f.ok },
            { title: "Blocked", kind: "number", value: (f) => f.blocked },
            { title: "Redirected", kind: "number", value: (f) => f.redirected },
            {
                title: "Verified",
                kind: "number",
                value: (f) => f.verified,
                blank: "cannot be verified",
            },
            { title: "Last seen", kind: "datetime", value: (f) => f.last_seen },
        ]),
    ];
}

export const importBlocks = (rows: CrawlerImportRecord[]): ExportBlock[] => [
    table("Imports", rows, [
        { title: "Imported", kind: "datetime", value: (r) => r.imported_at },
        { title: "Format", value: (r) => FORMAT_LABEL[r.format] ?? r.format },
        { title: "From", kind: "date", value: (r) => r.span_from },
        { title: "To", kind: "date", value: (r) => r.span_to },
        { title: "Lines", kind: "number", value: (r) => r.lines },
        { title: "Read", kind: "number", value: (r) => r.parsed },
        { title: "From crawlers", kind: "number", value: (r) => r.matched },
        {
            title: "Verified by",
            value: (r) => BASIS_LABEL[r.verification_basis] ?? r.verification_basis,
        },
        { title: "Sampled", kind: "flag", value: (r) => r.sampled },
        { title: "Counts deleted", kind: "datetime", value: (r) => r.purged_at, dataOnly: true },
        { title: "Note", value: (r) => r.note, dataOnly: true },
    ]),
];
