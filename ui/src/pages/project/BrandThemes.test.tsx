/**
 * Themes (ADR 0041), read through the page: counts of stored sentences, quotes
 * word for word, a model's theme name marked until someone reviews it, and
 * rulings that are one owner write each and never a model call.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { App } from "@/App";
import type { BrandFilters } from "@/api/endpoints";
import { ProjectUnlockDialog } from "@/app/ProjectUnlock";
import { PROJECT_ID, mockState, protectMockProject } from "@/mocks/handlers";
import { renderApp } from "@/test/render";
import { BrandThemesSection } from "./brands/BrandThemes";

const route = `/projects/${PROJECT_ID}/sentiment`;
const BY = "owner, in the app";
const LATEST: BrandFilters = {
    period: "latest",
    from: null,
    to: null,
    engines: [],
    topic: null,
    names: null,
};

/** The section alone: the page around it is read in the two tests that need it. */
const alone = (filters: BrandFilters = LATEST) =>
    renderApp(<BrandThemesSection projectId={PROJECT_ID} filters={filters} />);

async function section() {
    const found = await screen.findByTestId("brand-themes", undefined, { timeout: 45_000 });
    await within(found).findByTestId("theme-review");
    return found;
}
const list = (testId: string) => screen.getByTestId(testId);
const namesIn = (testId: string) =>
    [...list(testId).querySelectorAll("li")].map(
        (item) => item.querySelector("strong")?.textContent,
    );
const itemOf = (testId: string, theme: string) =>
    within(list(testId)).getByText(theme, { selector: "strong" }).closest("li") as HTMLElement;
const reviewRow = (theme: string) =>
    within(screen.getByTestId("theme-review"))
        .getByText(theme, { selector: "strong" })
        .closest("tr") as HTMLElement;
const cardOf = (within_: HTMLElement, title: string) =>
    within(within_).getByText(title).closest(".ant-card") as HTMLElement;
const rowOf = (card: HTMLElement, text: string) =>
    within(card).getByText(text, { selector: "td" }).closest("tr") as HTMLElement;

/** AntD renders options in a portal: find the open list's option by its title. */
async function choose(testId: string, option: string) {
    fireEvent.mouseDown(screen.getByTestId(testId).querySelector(".ant-select-selector")!);
    const found = await waitFor(() => {
        const item = document.querySelector(`.ant-select-item-option[title="${option}"]`);
        if (!item) throw new Error("the option list has not opened");
        return item;
    });
    fireEvent.click(found);
}

describe("what the answers say, by theme", () => {
    it("counts sentences by theme, quotes them word for word, and marks what nobody reviewed", async () => {
        alone();
        const themes = await section();

        expect(screen.getByTestId("theme-scope")).toHaveTextContent(
            "41 scored sentences · 30 in a theme · 14 phrases, 2 not filed yet",
        );
        expect(
            within(screen.getByTestId("theme-notes")).getByText(/2 themes have not been reviewed/),
        ).toBeInTheDocument();
        expect(mockState.brandThemeCalls.at(-1)).toEqual({
            period: "latest",
            from: null,
            to: null,
            engines: [],
            topic: null,
            names: null,
            brand: null,
        });

        // Strengths: the most praised first, each with its counts and its own sentences.
        expect(namesIn("theme-strengths")).toEqual(["Integration", "Ease of use"]);
        const praised = itemOf("theme-strengths", "Integration");
        expect(praised).toHaveTextContent("6 positive, 2 negative, 1 neutral");
        expect(praised).toHaveTextContent(
            "GEP connects to the main ERP systems without custom work.",
        );
        expect(praised).toHaveTextContent("ChatGPT Search · in 3 answers");
        // A complaint is not quoted under a strength.
        expect(praised).not.toHaveTextContent("take weeks to set up");
        expect(praised).not.toHaveTextContent("Not reviewed");
        // A theme a model named and nobody reviewed says so beside its name.
        expect(itemOf("theme-strengths", "Ease of use")).toHaveTextContent("Not reviewed");

        expect(namesIn("theme-improve")).toEqual(["Ease of use", "Integration"]);
        const criticised = itemOf("theme-improve", "Ease of use");
        expect(criticised).toHaveTextContent("2 positive, 4 negative");
        expect(criticised).toHaveTextContent(
            "Reviewers say GEP has a steep learning curve for new buyers.",
        );
        expect(criticised).toHaveTextContent("Perplexity · in 3 answers");
        expect(criticised).not.toHaveTextContent("guided buying for occasional users");

        // What rivals are praised for where nothing is said of the client.
        expect(namesIn("theme-rivals")).toEqual(["Pricing"]);
        expect(itemOf("theme-rivals", "Pricing")).toHaveTextContent("Coupa 3, Ivalua 2");

        // A dismissed theme is in no list and no chart, and stays in the review table.
        for (const id of ["theme-strengths", "theme-improve", "theme-rivals"]) {
            expect(list(id)).not.toHaveTextContent("Location");
        }
        expect(reviewRow("Location")).toHaveTextContent("Dismissed");
        expect(reviewRow("Location")).toHaveTextContent("based in new jersey");

        // Every cell of the grid is a count of sentences, and says which.
        const grid = cardOf(themes, "How much each brand is talked about, by theme");
        const cell = (label: string) => grid.querySelector(`[aria-label="${label}"]`);
        expect(cell("Coupa · Ease of use: 5 positive, 1 neutral")).toHaveTextContent("6");
        expect(cell("GEP · Pricing: no sentence")).toHaveTextContent("");
        expect(grid).not.toHaveTextContent("Location");

        const about = cardOf(themes, "What is said about GEP, by theme");
        fireEvent.click(within(about).getByText("Table view"));
        expect(rowOf(about, "Integration")).toHaveTextContent("Approved216");
        expect(rowOf(about, "Ease of use")).toHaveTextContent("Not reviewed402");
        // No sentence about the client under Pricing: no row, not a row of zeros.
        expect(within(about).queryByText("Pricing", { selector: "td" })).toBeNull();
    }, 120_000);

    it("reads a rival's sentences when asked, and quotes only what the server sent", async () => {
        alone();
        const themes = await section();
        expect(themes.querySelectorAll("blockquote").length).toBeGreaterThan(0);

        await choose("theme-about", "Coupa");
        await waitFor(() => expect(mockState.brandThemeCalls.at(-1)?.brand).toBe("Coupa"));
        await within(themes).findByText("What is said about Coupa, by theme");

        expect(namesIn("theme-strengths")).toEqual(["Ease of use", "Integration", "Pricing"]);
        expect(itemOf("theme-strengths", "Ease of use")).toHaveTextContent("5 positive, 1 neutral");
        expect(namesIn("theme-improve")).toEqual(["Pricing", "Integration"]);
        expect(list("theme-strengths")).toHaveTextContent(
            "Themes with a positive sentence about Coupa",
        );
        // The third list is about the client whoever is being read.
        expect(list("theme-rivals")).toHaveTextContent("Said of rivals, not of GEP");
        // No sentence came back for the rival, so none is shown: nothing is made up.
        expect(themes.querySelectorAll("blockquote")).toHaveLength(0);

        // Back to the client asks for no brand by name.
        await choose("theme-about", "GEP");
        await waitFor(() => expect(mockState.brandThemeCalls.at(-1)?.brand).toBeNull());
    }, 120_000);

    it("follows the page's period and filters", async () => {
        renderApp(<App />, { route });
        await section();

        await choose("period-select", "Week 37 · 7–13 Sep 2026");
        await waitFor(() => expect(mockState.brandThemeCalls.at(-1)?.period).toBe("2026-W37"));
        await choose("topic-select", "Pricing");
        await waitFor(() =>
            expect(mockState.brandThemeCalls.at(-1)).toMatchObject({
                period: "2026-W37",
                topic: "Pricing",
            }),
        );
    }, 120_000);

    it("before a pass, says how an owner builds themes and offers nothing to click", async () => {
        mockState.brandThemes[PROJECT_ID] = null;
        alone();

        const notice = await screen.findByTestId("no-themes", undefined, { timeout: 45_000 });
        expect(notice).toHaveTextContent("Themes have not been built for this project");
        expect(notice).toHaveTextContent("14 short phrases");
        expect(notice).toHaveTextContent(
            `python scripts/research.py themes --project ${PROJECT_ID}`,
        );
        expect(notice).toHaveTextContent("prints its price and spends nothing");
        expect(notice).toHaveTextContent("--approve-spend");

        const themes = screen.getByTestId("brand-themes");
        expect(within(themes).queryByTestId("theme-review")).toBeNull();
        expect(within(themes).queryByTestId("theme-strengths")).toBeNull();
        expect(themes.querySelector("button")).toBeNull();
        expect(mockState.themeRulings).toEqual([]);
    }, 120_000);
});

describe("reviewing the themes", () => {
    it("approves, dismisses and takes a ruling back, one owner write each", async () => {
        alone();
        await section();

        fireEvent.click(screen.getByLabelText("Approve Ease of use"));
        await waitFor(() => expect(reviewRow("Ease of use")).toHaveTextContent("Approved"));
        expect(mockState.themeRulings).toEqual([
            { themeKey: "ease-of-use", body: { status: "approved", decided_by: BY } },
        ]);
        await waitFor(() =>
            expect(itemOf("theme-strengths", "Ease of use")).not.toHaveTextContent("Not reviewed"),
        );
        // An approved theme has nothing left to approve.
        expect(screen.queryByLabelText("Approve Ease of use")).toBeNull();

        // Dismissing takes the theme out of what a reader sees, not out of review.
        fireEvent.click(screen.getByLabelText("Dismiss Pricing"));
        await waitFor(() => expect(reviewRow("Pricing")).toHaveTextContent("Dismissed"));
        expect(mockState.themeRulings.at(-1)).toEqual({
            themeKey: "pricing",
            body: { status: "dismissed", decided_by: BY },
        });
        await waitFor(() => expect(namesIn("theme-rivals")).toEqual([]));
        expect(list("theme-rivals")).toHaveTextContent(
            "Every theme a rival is praised for has a sentence about GEP too.",
        );

        fireEvent.click(screen.getByLabelText("Mark Pricing as not reviewed"));
        await waitFor(() => expect(reviewRow("Pricing")).toHaveTextContent("Not reviewed"));
        expect(mockState.themeRulings.at(-1)?.body).toEqual({ status: "pending", decided_by: BY });
        await waitFor(() => expect(namesIn("theme-rivals")).toEqual(["Pricing"]));
        expect(mockState.themeRulings).toHaveLength(3);
    }, 120_000);

    it("renames a theme, shows why a name was refused, and merges one theme into another", async () => {
        alone();
        await section();

        const rename = async (from: string, to: string) => {
            fireEvent.click(screen.getByLabelText(`Rename ${from}`));
            const box = await waitFor(() => {
                const found = screen.getByTestId("theme-review").querySelector("textarea");
                if (!found) throw new Error("the name is not being edited yet");
                return found;
            });
            fireEvent.change(box, { target: { value: to } });
            fireEvent.blur(box);
        };

        await rename("Integration", "Connectors");
        await waitFor(() => expect(namesIn("theme-strengths")).toContain("Connectors"));
        expect(mockState.themeRulings).toEqual([
            { themeKey: "integration", body: { label: "Connectors", decided_by: BY } },
        ]);

        // A name the server refuses is said in its words, and nothing changes.
        await rename("Connectors", "x");
        expect(await screen.findByText(/A theme name is 2 to 40 letters/)).toBeInTheDocument();
        expect(reviewRow("Connectors")).toBeInTheDocument();
        expect(mockState.themeRulings).toHaveLength(2);

        // The same name again, or an empty one, sends nothing.
        await rename("Connectors", "  Connectors ");
        await rename("Connectors", "   ");
        expect(mockState.themeRulings).toHaveLength(2);

        fireEvent.click(screen.getByLabelText("Merge Ease of use into another theme"));
        fireEvent.click(
            await screen.findByText("Connectors", {
                selector: ".ant-dropdown-menu-title-content",
            }),
        );
        // Merging removes a theme, so it asks first and sends nothing until answered.
        const asked = await screen.findByText('Merge "Ease of use" into "Connectors"?', {
            selector: ".ant-modal-confirm-title",
        });
        expect(mockState.themeRulings).toHaveLength(2);
        const dialog = asked.closest(".ant-modal-content") as HTMLElement;
        fireEvent.click(within(dialog).getByText("Merge", { selector: "span" }));
        await waitFor(() =>
            expect(mockState.themeRulings.at(-1)).toEqual({
                themeKey: "ease-of-use",
                body: { merge_into: "integration", decided_by: BY },
            }),
        );
        await waitFor(() =>
            expect(
                within(screen.getByTestId("theme-review")).queryByText("Ease of use", {
                    selector: "strong",
                }),
            ).toBeNull(),
        );
        expect(reviewRow("Connectors")).toHaveTextContent("7");
    }, 120_000);

    it("asks for the owner before a ruling on a protected project, then stores it once", async () => {
        protectMockProject(PROJECT_ID, "gaurav", "open sesame");
        // The shell mounts this dialog once; here it stands beside the section alone.
        renderApp(
            <>
                <ProjectUnlockDialog />
                <BrandThemesSection projectId={PROJECT_ID} filters={LATEST} />
            </>,
        );
        await section();

        fireEvent.click(screen.getByLabelText("Approve Ease of use"));
        const asked = await screen.findByText("Unlock this project to make changes");
        const dialog = asked.closest(".ant-modal-content") as HTMLElement;
        // Refused by the server: nothing is stored and the page still says so.
        expect(mockState.themeRulings).toEqual([]);
        expect(reviewRow("Ease of use")).toHaveTextContent("Not reviewed");

        fireEvent.change(within(dialog).getByLabelText("Password"), {
            target: { value: "open sesame" },
        });
        fireEvent.click(within(dialog).getByText("Unlock", { selector: "span" }));
        await waitFor(() => expect(reviewRow("Ease of use")).toHaveTextContent("Approved"));
        expect(mockState.themeRulings).toEqual([
            { themeKey: "ease-of-use", body: { status: "approved", decided_by: BY } },
        ]);
    }, 120_000);
});
