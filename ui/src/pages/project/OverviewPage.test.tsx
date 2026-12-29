import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { renderApp } from "@/test/render";
import { App } from "@/App";
import type { Insights } from "@/api/endpoints";
import { PROJECT_ID, mockState } from "@/mocks/handlers";
import { buildInsights } from "@/mocks/insights";
import { server } from "@/mocks/server";

/** Action groups start closed; expand every one so the cards inside can be counted. */
async function openAllGroups() {
    const headers = await screen.findAllByRole("button", { expanded: false });
    for (const h of headers) {
        if (h.classList.contains("ant-collapse-header")) fireEvent.click(h);
    }
}

describe("overview and actions", () => {
    it("shows the confidence banner, one health tile per platform and the top actions", async () => {
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/overview` });
        expect(await screen.findByText(/Low confidence: 1 of 3 crawls/)).toBeInTheDocument();
        for (const e of ["GOOGLE_AI_OVERVIEW", "CHATGPT_SEARCH", "PERPLEXITY", "GEMINI"]) {
            expect(screen.getByTestId(`health-${e}`)).toBeInTheDocument();
        }
        expect(screen.getByText(/Top actions/)).toBeInTheDocument();
        // every rate on a health tile shows its 95% band, never a bare point estimate
        expect(screen.getAllByText(/likely \d+–\d+%/).length).toBeGreaterThan(0);
        // the sentiment strip: one tile per platform, scored count, negative share
        const strip = screen.getByTestId("sentiment-strip");
        expect(within(strip).getByText(/sentences scored/)).toBeInTheDocument();
        for (const e of ["GOOGLE_AI_OVERVIEW", "CHATGPT_SEARCH", "PERPLEXITY", "GEMINI"]) {
            expect(within(strip).getByTestId(`sentiment-${e}`)).toBeInTheDocument();
        }
        // every tile states its result, scored or not; never an empty card
        expect(within(strip).getAllByText(/negative|Not scored/).length).toBeGreaterThanOrEqual(4);
        expect(screen.getAllByLabelText(/Mark done:/).length).toBeGreaterThan(0);
        expect(screen.getAllByLabelText(/Mark done:/).length).toBeLessThanOrEqual(3);
        expect(screen.getByText(/No previous consolidation to compare/)).toBeInTheDocument();
    });

    it("says the figures come from a stored run when the project has no crawl of its own", async () => {
        const insights = buildInsights(
            mockState.projects[0]!,
            mockState.results[PROJECT_ID]!,
            null,
            [],
        );
        insights.basis = {
            ...insights.basis,
            computed_from: "stored_run",
            crawls: 0,
            samples: 300,
        };
        server.use(
            http.get("/api/projects/:id/insights", () =>
                HttpResponse.json(insights satisfies Insights),
            ),
        );
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/overview` });
        expect(await screen.findByText(/Low confidence: 0 of 3 crawls/)).toBeInTheDocument();
        expect(screen.getByText(/one stored run \(300 samples\)/)).toBeInTheDocument();
        expect(await screen.findByText(/300 answers over one stored run/)).toBeInTheDocument();
        expect(screen.queryByText(/No crawl yet/)).not.toBeInTheDocument();
    });

    it("checks an action off and it moves to the Done group on the actions page", async () => {
        const user = userEvent.setup();
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/actions` });
        await openAllGroups();
        const boxes = await screen.findAllByLabelText(/Mark done:/);
        const first = boxes[0]!;
        const title = first.getAttribute("aria-label")!.replace("Mark done: ", "");
        await user.click(first);
        await waitFor(() => expect(screen.getByText(/Done \(1\)/)).toBeInTheDocument());
        const actionId = Object.keys(mockState.actions[PROJECT_ID] ?? {})[0];
        expect(actionId).toBeTruthy();
        expect(mockState.actions[PROJECT_ID]![actionId!]!.status).toBe("done");
        await user.click(screen.getByText(/Done \(1\)/));
        const done = screen.getByText(/Done \(1\)/).closest(".ant-collapse-item") as HTMLElement;
        expect(within(done).getByText(title)).toBeInTheDocument();
        expect(within(done).getByText("Pending next consolidation")).toBeInTheDocument();
    });

    it("filters actions by platform", async () => {
        const user = userEvent.setup();
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/actions` });
        await openAllGroups();
        const total = (await screen.findAllByLabelText(/Mark done:/)).length;
        // Scoped: a whole-page role query walks every card and costs seconds in jsdom.
        const filters = screen.getByTestId("actions-filters");
        await user.click(within(filters).getByRole("combobox", { name: "Platform" }));
        await user.click(
            await screen.findByText("Gemini", { selector: ".ant-select-item-option-content" }),
        );
        await waitFor(() => {
            const shown = screen.queryAllByLabelText(/Mark done:/).length;
            expect(shown).toBeLessThan(total);
        });
    });

    it("names the tracked prompts each action is for, in words rather than ids", async () => {
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/actions` });
        await openAllGroups();
        const blocks = await screen.findAllByTestId("action-prompts");
        const block = blocks[0]!;
        expect(within(block).getByText(/Tracked prompts? this is for/)).toBeInTheDocument();
        await waitFor(() => {
            const text = within(block).getAllByRole("link")[0]!.textContent ?? "";
            expect(text).toMatch(/\s/); // a sentence, not an 8-character hash
        });
        expect(within(block).getAllByRole("link")[0]).toHaveAttribute(
            "href",
            expect.stringContaining("/battleground?prompt="),
        );
    });
    it("shows a crawler card that belongs to no prompt at all", async () => {
        // `fetched_not_cited` carries an empty prompt_ids (ADR 0022): a fetch is
        // per page, not per prompt, and the Actions page must not hide it.
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/actions` });
        // The group header carries its count, so match on the label itself. The
        // label is also a tile of the chart above the groups (ADR 0036).
        const labels = await screen.findAllByText(/Fetched but never cited/);
        expect(labels.some((el) => el.closest(".ant-collapse-header"))).toBe(true);
        await openAllGroups();
        expect(
            screen.getByText(/A search or live-fetch crawler read this page repeatedly/),
        ).toBeInTheDocument();
        expect(screen.getByText(/OAI-SearchBot fetched/)).toBeInTheDocument();
    });

    it("draws the dashboard and says why a chart has nothing to show yet", async () => {
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/overview` });

        const charts = await screen.findByTestId("overview-charts");
        for (const title of [
            "Cited and named, by platform",
            "Which platforms cite you",
            "What each platform cites",
            "How the answers describe you",
            "Cited rate over time",
            "Moves since the last window",
        ]) {
            expect(within(charts).getByText(title)).toBeInTheDocument();
        }
        // one consolidation is not a trend, and the chart says so instead of drawing a dot
        expect(within(charts).getByText(/A trend needs three consolidations/)).toBeInTheDocument();
        // every drawn rate names its 95% range
        expect(
            within(charts).getAllByLabelText(/, cited \d+% · likely \d+–\d+%$/).length,
        ).toBeGreaterThan(0);
        // the overlap chart can be switched from cited to named
        fireEvent.click(within(charts).getByText("Named"));
        expect(await within(charts).findByText("Which platforms name you")).toBeInTheDocument();
    });
});
