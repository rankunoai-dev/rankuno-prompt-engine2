/**
 * Downloads (ADR 0038), one test per page: what "Download page" posts holds
 * every part the page's own buttons hold, in a shape the server accepts.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { App } from "@/App";
import type { Insights } from "@/api/endpoints";
import type { ExportBlock, ExportDocument } from "@/lib/exports/doc";
import { PROJECT_ID } from "@/mocks/handlers";
import { server } from "@/mocks/server";
import { renderApp } from "@/test/render";

const saved: string[] = [];
let posted: { format: string | null; body: ExportDocument }[] = [];

beforeEach(() => {
    saved.length = 0;
    posted = [];
    URL.createObjectURL = () => "blob:file";
    URL.revokeObjectURL = () => undefined;
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
        this: HTMLAnchorElement,
    ) {
        saved.push(this.download);
    });
    server.use(
        http.post("/api/export", async ({ request }) => {
            const format = new URL(request.url).searchParams.get("format");
            posted.push({ format, body: (await request.json()) as ExportDocument });
            return new HttpResponse("file", {
                headers: { "Content-Disposition": `attachment; filename="report.${format}"` },
            });
        }),
    );
});
afterEach(() => vi.restoreAllMocks());

async function choose(button: HTMLElement, format: string) {
    fireEvent.click(button);
    fireEvent.click(
        await screen.findByText(format, { selector: ".ant-dropdown-menu-title-content" }),
    );
}

const tableOf = (block: ExportBlock) =>
    block.type === "chart" ? block.table : block.type === "table" ? block : null;

/** Rules the server refuses a document over. */
function expectSendable(body: ExportDocument) {
    for (const block of body.blocks) {
        const table = tableOf(block);
        if (!table) continue;
        for (const row of table.rows) expect(row).toHaveLength(table.columns.length);
        if (block.type === "chart") expect(block.series.length).toBeGreaterThan(0);
    }
}

const at = (tab: string) => `/projects/${PROJECT_ID}/${tab}`;

/** One action card carries an owner and a note, as staff would leave it. */
async function withStaffNote() {
    const reply = await fetch(`/api/projects/${PROJECT_ID}/insights`);
    const insights = (await reply.json()) as Insights;
    const [first, ...rest] = insights.actions;
    const actions = [{ ...first!, owner: "Staff Person", note: "Private remark" }, ...rest];
    server.use(
        http.get("/api/projects/:id/insights", () => HttpResponse.json({ ...insights, actions })),
    );
}

const PAGES: [string, string[]][] = [
    [at("overview"), []],
    [at("battleground"), []],
    [at("prompts"), []],
    [at("runs"), []],
    [at("actions"), []],
    [
        at("visibility"),
        ["By platform", "Your performing topics", "Your cited pages", "Kinds of page cited"],
    ],
    [at("brands"), ["Tracked brands", "Brands by platform", "Questions", "Cited sites"]],
    [at("crawlers"), []],
    ["/costs", []],
    ["/trends", []],
    ["/atlas", []],
];

describe("page downloads", () => {
    it.each(PAGES)("%s: the whole page is one file", async (route, expected) => {
        renderApp(<App />, { route });
        // Each page is its own lazy chunk; loading one can outlast the default wait.
        const button = await screen.findByLabelText(/^Download the .* page$/, undefined, {
            timeout: 45_000,
        });
        const parts = await waitFor(() => {
            const found = screen.getAllByLabelText(/^Download (?!the .* page$)/);
            expect(found.length).toBeGreaterThan(0);
            return found;
        });
        expect(button).toBeVisible();
        await choose(screen.getByLabelText(/^Download the .* page$/), "Excel");
        await waitFor(() => expect(saved).toEqual(["report.xlsx"]));
        const { body, format } = posted[0]!;
        expect(format).toBe("xlsx");
        expect(body.blocks.length).toBeGreaterThanOrEqual(parts.length);
        expectSendable(body);
        const titles = body.blocks.map((b) => tableOf(b)?.title ?? ("title" in b ? b.title : ""));
        expect(titles).toEqual(expect.arrayContaining(expected));
    });

    it("the brand trend goes out with its page: every period, every brand", async () => {
        renderApp(<App />, { route: at("brands") });
        // The trend is its own request, so wait for it before saving the page.
        await screen.findByLabelText("Download Brands over time", undefined, {
            timeout: 45_000,
        });
        await screen.findByLabelText("Download Named in answers over time");
        await choose(screen.getByLabelText(/^Download the .* page$/), "Excel");
        await waitFor(() => expect(saved).toEqual(["report.xlsx"]));
        const { body } = posted[0]!;
        expectSendable(body);
        const named = (title: string) => body.blocks.find((b) => tableOf(b)?.title === title);
        const periods = tableOf(named("Periods read")!)!;
        expect(periods.rows).toHaveLength(6);
        // The week nobody ran in is listed with no run, and has no figure after it.
        expect(periods.rows[2]).toEqual(expect.arrayContaining(["17 Aug 2026", 0]));
        const brands = tableOf(named("Brands over time")!)!;
        expect(brands.rows).toHaveLength(5 * 4);
        expect(brands.rows.some((row) => row[0] === "17 Aug 2026")).toBe(false);
        const drawn = named("Named in answers over time")!;
        expect(drawn.type === "chart" && drawn.shape).toBe("line");
        expect(tableOf(drawn)!.rows[2]!.slice(2)).toEqual([null, null, null, null]);
    });

    it("the themes go out with their page: sentences counted by theme and quoted word for word", async () => {
        renderApp(<App />, { route: at("sentiment") });
        // Themes are their own request, so wait for them before saving the page.
        await screen.findByLabelText("Download Themes", undefined, { timeout: 45_000 });
        await choose(screen.getByLabelText(/^Download the .* page$/), "Excel");
        await waitFor(() => expect(saved).toEqual(["report.xlsx"]));
        const { body } = posted[0]!;
        expectSendable(body);
        const named = (title: string) => body.blocks.find((b) => tableOf(b)?.title === title);
        // The page's own tables go with them: a brand nobody scored is not a zero.
        const split = tableOf(named("Every tracked brand")!)!;
        expect(split.rows.map((row) => [row[0], ...row.slice(2, 6)])).toEqual([
            ["GEP", 7, 3, 1, 11],
            ["Coupa", 3, 1, 0, 4],
            ["SAP Ariba", null, null, null, null],
            ["Ivalua", null, null, null, null],
        ]);
        expect(tableOf(named("Every scored sentence")!)!.rows).toHaveLength(15);
        const themes = tableOf(named("Themes by brand")!)!;
        const line = (theme: string, brand: string) =>
            themes.rows.find((row) => row[0] === theme && row[2] === brand);
        expect(themes.rows).toHaveLength(9);
        // A theme a model named and nobody reviewed says so on its own row.
        expect(line("Ease of use", "GEP")!.slice(0, 8)).toEqual([
            "Ease of use",
            "Not reviewed",
            "GEP",
            "The brand",
            2,
            0,
            4,
            5,
        ]);
        expect(line("Location", "GEP")![1]).toBe("Dismissed");
        // The client keeps a row where nothing is said of it; a silent rival has none.
        expect(line("Pricing", "GEP")!.slice(4, 8)).toEqual([0, 0, 0, 0]);
        expect(line("Pricing", "SAP Ariba")).toBeUndefined();

        const quoted = tableOf(named("What is said about GEP")!)!;
        expect(quoted.rows).toHaveLength(5);
        expect(quoted.rows[0]!.slice(0, 5)).toEqual([
            "Integration",
            "Approved",
            "positive",
            "GEP connects to the main ERP systems without custom work.",
            "ChatGPT Search",
        ]);
        const drawn = named("What is said about GEP, by theme")!;
        expect(drawn.type === "chart" && drawn.shape).toBe("stacked");
    });

    it("priorities and advice go out with their page: each gap with its evidence, each card with its review", async () => {
        renderApp(<App />, { route: at("brands") });
        // Advice is its own request, so wait for it before saving the page.
        await screen.findByLabelText("Download Priorities and advice", undefined, {
            timeout: 45_000,
        });
        await choose(screen.getByLabelText(/^Download the .* page$/), "Excel");
        await waitFor(() => expect(saved).toEqual(["report.xlsx"]));
        const { body } = posted[0]!;
        expectSendable(body);
        const named = (title: string) => body.blocks.find((b) => tableOf(b)?.title === title);
        const gaps = tableOf(named("Priorities")!)!;
        expect(gaps.rows).toHaveLength(7);
        // Sections in page order, the largest gap of each first.
        expect(gaps.rows.map((row) => [row[0], row[1]])).toEqual([
            ["Brand performance", 1],
            ["Brand performance", 2],
            ["What drives it", 1],
            ["How the brand is described", 1],
            ["How the brand is described", 2],
            ["How the brand is described", 3],
            ["What people ask", 1],
        ]);
        expect(gaps.rows[0]).toEqual([
            "Brand performance",
            1,
            "GEP is named least on Google AI Overview",
            4,
            "answers",
            "",
            [
                "GEP is named in 2 of 6 answers (33%) on Google AI Overview.",
                "GEP is named in 4 of 6 answers (67%) on Perplexity.",
                "GEP is named in 12 of 24 answers (50%).",
            ],
        ]);
        // A gap resting on a theme nobody reviewed says so in its own column.
        expect(gaps.rows[4]!.slice(2, 6)).toEqual([
            "Ease of use: some answers criticise GEP",
            4,
            "sentences",
            "Not reviewed",
        ]);

        const advice = tableOf(named("Advice")!)!;
        expect(advice.rows).toHaveLength(5);
        const about = (title: string) => advice.rows.find((row) => row[4] === title)!;
        expect(about("Close the gap on Google AI Overview").slice(0, 4)).toEqual([
            "Brand performance",
            "GEP is named least on Google AI Overview",
            "Approved",
            "Written from these answers",
        ]);
        // A model's card nobody reviewed, written before the latest answers, says both.
        expect(about("Address the learning-curve complaints").slice(2, 4)).toEqual([
            "Not reviewed",
            "Written before the latest answers",
        ]);
        // A card whose gap is gone is named by its key and marked.
        expect(about("Coupa is named in more answers").slice(1, 4)).toEqual([
            "behind-leader",
            "Not reviewed",
            "Its gap is no longer listed",
        ]);
        expect(about("Take the open question")[2]).toBe("Dismissed");
    });

    it("the project list goes out as one table, marked internal", async () => {
        renderApp(<App />, { route: "/projects" });
        await choose(await screen.findByLabelText("Download the project list"), "CSV");
        await waitFor(() => expect(saved).toEqual(["report.csv"]));
        expect(posted[0]!.body.internal).toBe(true);
        expect(tableOf(posted[0]!.body.blocks[0]!)?.rows.length).toBeGreaterThan(0);
    });

    it("owners and notes on actions leave only in a file marked internal", async () => {
        await withStaffNote();
        renderApp(<App />, { route: at("actions") });

        await choose(await screen.findByLabelText("Download the Actions page"), "Excel");
        await waitFor(() => expect(posted).toHaveLength(1));
        expect(posted[0]!.body.internal).toBe(false);
        expect(JSON.stringify(posted[0]!.body)).not.toMatch(/Staff Person|Private remark/);
    });

    it("the owners and notes file is marked internal and holds only noted cards", async () => {
        await withStaffNote();
        renderApp(<App />, { route: at("actions") });

        await choose(await screen.findByLabelText("Download owners and notes (internal)"), "CSV");
        await waitFor(() => expect(posted).toHaveLength(1));
        const { body } = posted[0]!;
        expect(body.internal).toBe(true);
        const rows = tableOf(body.blocks[0]!)!.rows;
        expect(rows).toHaveLength(1);
        expect(JSON.stringify(rows)).toMatch(/Staff Person.*Private remark/);
    });

    it("one part goes out alone, with the page's filters and caveats", async () => {
        renderApp(<App />, { route: at("visibility") });
        await choose(await screen.findByLabelText("Download By platform"), "PDF");
        await waitFor(() => expect(saved).toEqual(["report.pdf"]));
        const { body } = posted[0]!;
        expect(body.title).toBe("By platform");
        expect(body.blocks).toHaveLength(1);
        expect(body.scope?.map((s) => s.label)).toContain("Period");
    });

    it("says why when the server refuses, and saves nothing", async () => {
        server.use(
            http.post("/api/export", () =>
                HttpResponse.json({ detail: "This page is too large." }, { status: 413 }),
            ),
        );
        renderApp(<App />, { route: "/costs" });
        const page = await screen.findByLabelText(/^Download the .* page$/);
        await choose(page, "Word");
        expect(await within(document.body).findByText("This page is too large.")).toBeVisible();
        expect(saved).toEqual([]);
    });
});
