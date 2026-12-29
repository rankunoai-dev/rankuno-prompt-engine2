/**
 * The dashboards added in ADR 0036, one test per page: the section is there,
 * each chart is named, and one thing a reader would rely on holds against the
 * fixture. The counting itself is tested in `lib/pageCharts.test.ts`.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { renderApp } from "@/test/render";
import { App } from "@/App";
import type { AtlasDataset } from "@/api/endpoints";
import { AtlasIndex, EMPTY_ATLAS_FILTERS } from "@/lib/atlas";
import { PROJECT_ID } from "@/mocks/handlers";
import atlas from "@/mocks/fixtures/atlas.json";
import costs from "@/mocks/fixtures/costs.json";
import prompts from "@/mocks/fixtures/prompts.json";
import { GapMap } from "./atlas/AtlasCharts";
import { AtlasCtx } from "./atlas/AtlasContext";

/** The type the Crawler logs page links to: `/actions?type=fetched_not_cited`. */
const LINKED_TYPE = "fetched_not_cited";

const cardOf = (section: HTMLElement, title: string) =>
    within(section).getByText(title).closest(".pe-viz-card") as HTMLElement;

/** The drawing alone, without the card's own controls. */
const drawingOf = (section: HTMLElement, title: string) =>
    cardOf(section, title).querySelector(".pe-viz > [role=group]") as HTMLElement;

function expectTitles(section: HTMLElement, titles: string[]) {
    for (const title of titles) expect(within(section).getByText(title)).toBeInTheDocument();
}

describe("page dashboards", () => {
    it("costs: a column per day of the ledger and a part per vendor that spent", async () => {
        renderApp(<App />, { route: "/costs" });
        const charts = await screen.findByTestId("cost-charts");
        expectTitles(charts, [
            "Spend by vendor",
            "Spend per day",
            "What became of the calls",
            "Configured price against the price paid",
        ]);
        const days = (costs as { daily: unknown[] }).daily.length;
        expect(cardOf(charts, "Spend per day").querySelectorAll('[data-missing="no"]').length).toBe(
            days,
        );
        // The table view holds the numbers the chart draws.
        const byVendor = cardOf(charts, "Spend by vendor");
        fireEvent.click(within(byVendor).getByText("Table view"));
        const spent = (costs as { vendors: { vendor: string; actual_usd: number }[] }).vendors
            .filter((v) => v.actual_usd > 0)
            .slice(0, 5);
        for (const v of spent) expect(within(byVendor).getByText(v.vendor)).toBeInTheDocument();
    });

    it("prompts: every prompt is counted once in the verdict chart", async () => {
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/prompts` });
        const charts = await screen.findByTestId("prompt-charts");
        expectTitles(charts, [
            "Where the prompts stand",
            "Linked prompts by intent and stage",
            "How settled each answer is",
            "Calls in the next crawl",
        ]);
        const verdicts = cardOf(charts, "Where the prompts stand");
        fireEvent.click(within(verdicts).getByText("Table view"));
        const counts = within(verdicts)
            .getAllByRole("row")
            .slice(1)
            .map((r) => Number(within(r).getAllByRole("cell")[1]!.textContent));
        expect(counts.reduce((a, b) => a + b, 0)).toBe((prompts as unknown[]).length);
    });

    it("runs: calls per run and the running estimate", async () => {
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/runs` });
        const charts = await screen.findByTestId("run-charts");
        expectTitles(charts, ["Platform calls per run", "Estimated spend, running total"]);
        expect(
            cardOf(charts, "Platform calls per run").querySelectorAll("[data-missing]").length,
        ).toBeGreaterThan(0);
    });

    it("actions: choosing a bar opens the group that holds the card", async () => {
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/actions` });
        const charts = await screen.findByTestId("action-charts");
        expectTitles(charts, [
            "Open actions with the largest impact",
            "What became of the actions",
            "Where the actions cluster",
        ]);
        expect(document.querySelectorAll(".ant-collapse-item-active").length).toBe(0);
        const bar = within(drawingOf(charts, "Open actions with the largest impact")).getAllByRole(
            "button",
        )[0]!;
        fireEvent.click(bar);
        await waitFor(() =>
            expect(document.querySelectorAll(".ant-collapse-item-active").length).toBe(1),
        );
    });

    it("actions: a link that names a type opens that group", async () => {
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/actions?type=${LINKED_TYPE}` });
        await screen.findByTestId("action-charts");
        const open = document.querySelectorAll(".ant-collapse-item-active");
        expect(open.length).toBe(1);
        expect(open[0]!.closest("[data-group]")?.getAttribute("data-group")).toBe(LINKED_TYPE);
    });

    it("crawler logs: the five charts over the stored view", async () => {
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/crawlers` });
        const charts = await screen.findByTestId("crawler-charts");
        expectTitles(charts, [
            "Fetches per day",
            "What the crawlers came for",
            "Crawlers by fetches",
            "From fetch to citation",
            "Read, cited, or both",
        ]);
    });

    it("battleground: counts the matrix and says why movement is not drawn yet", async () => {
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/battleground` });
        const charts = await screen.findByTestId("matrix-charts");
        expectTitles(charts, [
            "Where you stand, by platform",
            "How the cells moved since the window before",
        ]);
        // No window has been consolidated in the fixture: a sentence, not an empty chart.
        expect(
            within(charts).getByText("Movement appears once two windows have been consolidated."),
        ).toBeInTheDocument();
        // The bars count the same cells as the badges below them.
        const linkedBadges = screen.getAllByRole("button", { name: /: linked/ }).length;
        const states = cardOf(charts, "Where you stand, by platform");
        fireEvent.click(within(states).getByText("Table view"));
        const linked = within(states)
            .getAllByRole("row")
            .slice(1)
            .map((r) => parseInt(within(r).getAllByRole("cell")[1]!.textContent ?? "0", 10));
        expect(linked.reduce((a, b) => a + b, 0)).toBe(linkedBadges);
    });

    it("atlas: overlap, flow and the site grid, with the brand's site first", async () => {
        renderApp(<App />, { route: "/atlas" });
        const charts = await screen.findByTestId("atlas-charts");
        expectTitles(charts, [
            "Which platforms cite you",
            "Who each platform's citations go to",
            "Which sites each platform cites",
        ]);
        const grid = cardOf(charts, "Which sites each platform cites");
        const firstRow = within(grid).getAllByRole("row")[1]!;
        expect(within(firstRow).getByText("gep.com (you)")).toBeInTheDocument();
    });

    it("atlas gaps: one tile per missing page, sized by the prompts it would serve", () => {
        const index = new AtlasIndex(atlas as unknown as AtlasDataset);
        render(
            <AtlasCtx.Provider
                value={{
                    index,
                    filters: EMPTY_ATLAS_FILTERS,
                    setFilters: () => undefined,
                    asOf: null,
                    engines: index.engines,
                    prompts: index.prompts,
                    project: null,
                    openPrompt: () => undefined,
                    goView: () => undefined,
                }}
            >
                <GapMap />
            </AtlasCtx.Provider>,
        );
        expect(
            screen.getByText("Pages to create, by the prompts they would serve"),
        ).toBeInTheDocument();
        fireEvent.click(screen.getByText("Table view"));
        const rows = screen.getAllByRole("row").slice(1);
        const gapPrompts = index.prompts.filter((p) => p.content_gap);
        expect(rows.length).toBe(new Set(gapPrompts.map((p) => p.subtopic)).size);
        const counted = rows.map((r) => Number(within(r).getAllByRole("cell")[1]!.textContent));
        expect(counted.reduce((a, b) => a + b, 0)).toBe(gapPrompts.length);
    });

    it("trends: prompts cited and best position on the axis of the rate charts", async () => {
        renderApp(<App />, { route: `/trends?project=${PROJECT_ID}` });
        const charts = await screen.findByTestId("trend-charts");
        expectTitles(charts, ["Share of prompts cited", "Median best position when cited"]);
        const marks = within(drawingOf(charts, "Share of prompts cited")).getAllByRole("img");
        expect(marks.length).toBeGreaterThan(0);
        expect(marks[0]!.getAttribute("aria-label")).toMatch(/of \d+ prompts/);
    });

    it("projects: a card shows a cited-rate column per platform that has answers", async () => {
        renderApp(<App />, { route: "/projects" });
        const rates = await screen.findAllByTestId("card-rates");
        expect(within(rates[0]!).getAllByRole("img").length).toBeGreaterThan(0);
        expect(within(rates[0]!).getAllByRole("img")[0]!.getAttribute("aria-label")).toMatch(
            /: cited \d+%$/,
        );
    });
});
