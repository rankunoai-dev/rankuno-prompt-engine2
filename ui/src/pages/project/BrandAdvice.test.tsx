/**
 * Priorities and advice (ADR 0042), read through the page: gaps counted from
 * the tables with the sentences behind them, a model's wording marked until an
 * owner reviews it, and rulings that are one owner write each and never a
 * model call.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { BrandFilters } from "@/api/endpoints";
import { ProjectUnlockDialog } from "@/app/ProjectUnlock";
import { PROJECT_ID, mockState, protectMockProject } from "@/mocks/handlers";
import { renderApp } from "@/test/render";
import { BrandAdviceSection } from "./brands/BrandAdvice";

const BY = "owner, in the app";
const LATEST: BrandFilters = {
    period: "latest",
    from: null,
    to: null,
    engines: [],
    topic: null,
    names: null,
};
const APPROVED = "3f9c1a2b7d4e";
const WAITING = "8b21d07c5a96";
const OLD = "c4e07f19a2d3";
const CLOSED = "d91b3e60f7c2";
const DISMISSED = "e2a47c805b1f";
/** The second fixture project: nothing stored for it. */
const EMPTY_PROJECT = "44848df7cc57";

/** The section alone: the page around it is read in the brand page's own tests. */
const alone = (filters: BrandFilters = LATEST, projectId = PROJECT_ID) =>
    renderApp(<BrandAdviceSection projectId={projectId} filters={filters} />);

async function section() {
    const found = await screen.findByTestId("brand-advice", undefined, { timeout: 45_000 });
    await within(found).findByTestId("advice-notes");
    return found;
}
const group = (name: string) => screen.getByTestId(`advice-${name}`);
const gap = (key: string) => screen.getByTestId(`gap-${key}`);
const card = (id: string) => screen.getByTestId(`advice-card-${id}`);
const gapsIn = (name: string) =>
    [...group(name).querySelectorAll("[data-testid^='gap-']")].map((item) =>
        item.getAttribute("data-testid"),
    );

describe("priorities and advice", () => {
    it("lists each gap in its section with its size and the sentences it was counted from", async () => {
        alone();
        await section();

        expect(screen.getByTestId("advice-scope")).toHaveTextContent(
            "7 priorities · 5 advice cards, 3 not reviewed",
        );
        expect(mockState.brandAdviceCalls.at(-1)).toEqual({
            period: "latest",
            from: null,
            to: null,
            engines: [],
            topic: null,
            names: null,
        });
        expect(gapsIn("performance")).toEqual(["gap-platform-low", "gap-not-linked"]);
        expect(gapsIn("drivers")).toEqual(["gap-questions-missing"]);
        expect(gapsIn("perception")).toEqual([
            "gap-negative-sentences",
            "gap-theme-negative:ease-of-use",
            "gap-theme-rival-only:pricing",
        ]);
        expect(gapsIn("questions")).toEqual(["gap-questions-open"]);

        const low = gap("platform-low");
        expect(low).toHaveTextContent("1. GEP is named least on Google AI Overview");
        expect(low).toHaveTextContent("4 answers");
        expect(low).toHaveTextContent(
            "GEP is named in 2 of 6 answers (33%) on Google AI Overview.",
        );
        expect(low).toHaveTextContent("GEP is named in 12 of 24 answers (50%).");
        expect(low).not.toHaveTextContent("Theme not reviewed");
        // A gap that rests on a theme nobody reviewed says so beside its name.
        expect(gap("theme-negative:ease-of-use")).toHaveTextContent("Theme not reviewed");
        expect(gap("theme-negative:ease-of-use")).toHaveTextContent("4 sentences");
        // A gap nobody wrote about says so; it is not given a card.
        expect(gap("not-linked")).toHaveTextContent("No advice has been written about this gap.");
        expect(gap("not-linked").querySelector("[data-testid^='advice-card-']")).toBeNull();

        const notes = screen.getByTestId("advice-notes");
        expect(notes).toHaveTextContent("3 advice cards have not been reviewed");
        expect(notes).toHaveTextContent("written before the figures last changed");
        expect(screen.queryByTestId("no-advice")).toBeNull();
    }, 120_000);

    it("shows a card's words, who wrote them, its review and the facts it was written from", async () => {
        alone();
        await section();

        const approved = card(APPROVED);
        expect(gap("platform-low")).toContainElement(approved);
        expect(approved).toHaveTextContent("Approved");
        expect(approved).toHaveTextContent("Written by a model (anthropic/claude-sonnet-5)");
        expect(approved).toHaveTextContent(`approved by ${BY}`);
        expect(approved).toHaveTextContent("Close the gap on Google AI Overview");
        expect(approved).toHaveTextContent("On Google AI Overview GEP is named in 2 of 6 answers");
        expect(
            [...approved.querySelectorAll(":scope > ol > li")].map((li) => li.textContent),
        ).toEqual([
            "List the pages Google AI Overview links for the tracked questions.",
            "Give each matching GEP page a plain answer to the question in its first paragraph.",
        ]);
        expect(approved).toHaveTextContent("The 4 facts it was written from");
        expect(approved.querySelector("details")).toHaveTextContent(
            "24 answers to 6 questions on ChatGPT Search, Google AI Overview and Perplexity.",
        );
        expect(approved).not.toHaveTextContent("Written before the latest answers");
        expect(approved.querySelector(".ant-alert")).toBeNull();

        // A card nobody reviewed says so, and says nothing about who ruled.
        const waiting = card(WAITING);
        expect(waiting).toHaveTextContent("Not reviewed");
        expect(waiting).not.toHaveTextContent(" by owner");
    }, 120_000);

    it("says when a card was written before the latest answers, and which facts moved", async () => {
        alone();
        await section();

        const old = card(OLD);
        expect(old).toHaveTextContent("Written before the latest answers");
        expect(old).toHaveTextContent("Written before the latest answers were read.");
        expect(old).toHaveTextContent(
            'Then: Theme "Ease of use": 2 positive, 0 neutral and 3 negative scored sentences about GEP. Now: Theme "Ease of use": 2 positive, 0 neutral and 4 negative scored sentences about GEP.',
        );

        // A card about a gap that is gone is kept under its section, apart from the list.
        const earlier = screen.getByTestId("advice-earlier-performance");
        expect(earlier).toHaveTextContent("Advice about a gap that is no longer listed");
        const closed = card(CLOSED);
        expect(earlier).toContainElement(closed);
        expect(closed).toHaveTextContent("Its gap is no longer listed");
        expect(closed).toHaveTextContent("The gap this card is about is no longer in the list.");
        expect(closed).toHaveTextContent(
            "Then: Coupa holds 38% of the mentions of tracked brands. Now: no longer counted.",
        );
        expect(screen.queryByTestId("advice-earlier-drivers")).toBeNull();
    }, 120_000);

    it("keeps a dismissed card to its title, so it can be taken back and not read as advice", async () => {
        alone();
        await section();

        const dismissed = card(DISMISSED);
        expect(dismissed).toHaveTextContent("Dismissed");
        expect(dismissed).toHaveTextContent("Take the open question");
        expect(dismissed).not.toHaveTextContent("no tracked brand is named in any answer");
        expect(dismissed.querySelector("ol")).toBeNull();
        expect(dismissed.querySelector("details")).toBeNull();
        expect(within(dismissed).queryByText("Dismiss")).toBeNull();
        expect(within(dismissed).getByText("Undo")).toBeInTheDocument();
    }, 120_000);

    it("prints a model's words as text, whatever they hold", async () => {
        const view = mockState.brandAdvice[PROJECT_ID]!;
        view.cards[1]!.title = "<img src=x onerror=alert(1)> title";
        view.cards[1]!.body = "<script>window.pwned = true</script> and <b>bold</b>";
        view.cards[1]!.steps = ["<a href='https://evil.example'>click</a>"];
        alone();
        await section();

        const shown = card(WAITING);
        expect(shown).toHaveTextContent("<img src=x onerror=alert(1)> title");
        expect(shown).toHaveTextContent("<script>window.pwned = true</script> and <b>bold</b>");
        expect(shown.querySelector("img, script, b, a")).toBeNull();
        expect((window as unknown as { pwned?: boolean }).pwned).toBeUndefined();
    }, 120_000);

    it("leaves the advice out while a filter is on, and still lists the gaps", async () => {
        alone({ ...LATEST, engines: ["PERPLEXITY"], topic: "Pricing" });
        const found = await section();

        expect(mockState.brandAdviceCalls.at(-1)).toMatchObject({
            engines: ["PERPLEXITY"],
            topic: "Pricing",
        });
        expect(screen.getByTestId("advice-notes")).toHaveTextContent(
            "it is left out while a filter is on",
        );
        expect(screen.getByTestId("advice-scope")).toHaveTextContent("7 priorities");
        expect(screen.getByTestId("advice-scope")).not.toHaveTextContent("advice card");
        expect(gapsIn("performance")).toEqual(["gap-platform-low", "gap-not-linked"]);
        expect(found.querySelector("[data-testid^='advice-card-']")).toBeNull();
        // Nothing claims a gap has no advice: the advice is only hidden.
        expect(found).not.toHaveTextContent("No advice has been written");
        expect(screen.queryByTestId("no-advice")).toBeNull();
        expect(found.querySelector("button[aria-label^='Approve']")).toBeNull();
    }, 120_000);

    it("before a pass, says how an owner has advice written and offers nothing to rule on", async () => {
        mockState.brandAdvice[PROJECT_ID] = null;
        alone();
        const found = await section();

        const notice = screen.getByTestId("no-advice");
        expect(notice).toHaveTextContent("No advice has been written for this period");
        expect(notice).toHaveTextContent(
            `python scripts/research.py advice --project ${PROJECT_ID}`,
        );
        expect(notice).toHaveTextContent("prints its price and spends nothing");
        expect(notice).toHaveTextContent("--approve-spend");
        // The gaps are counted with or without a pass.
        expect(gapsIn("drivers")).toEqual(["gap-questions-missing"]);
        expect(found.querySelector("[data-testid^='advice-card-']")).toBeNull();
        expect(found.querySelector("button[aria-label*='advice']")).toBeNull();
        expect(mockState.adviceRulings).toEqual([]);
    }, 120_000);

    it("says so when a project has no answer to read", async () => {
        alone(LATEST, EMPTY_PROJECT);
        const found = await section();
        expect(screen.getByTestId("advice-notes")).toHaveTextContent(
            "No stored answer matches this period and these filters.",
        );
        expect(screen.queryByTestId("advice-scope")).toBeNull();
        expect(screen.queryByTestId("no-advice")).toBeNull();
        expect(found.querySelector(".ant-card")).toBeNull();
    }, 120_000);
});

describe("reviewing the advice", () => {
    it("approves, dismisses and takes a ruling back, one owner write each", async () => {
        alone();
        await section();

        fireEvent.click(
            screen.getByLabelText("Approve advice: Answer the Coupa alternatives question"),
        );
        await waitFor(() => expect(card(WAITING)).toHaveTextContent("Approved"));
        expect(mockState.adviceRulings).toEqual([
            { adviceId: WAITING, body: { status: "approved", decided_by: BY } },
        ]);
        // An approved card has nothing left to approve.
        expect(
            screen.queryByLabelText("Approve advice: Answer the Coupa alternatives question"),
        ).toBeNull();
        expect(card(WAITING)).toHaveTextContent(`approved by ${BY}`);

        fireEvent.click(
            screen.getByLabelText("Dismiss advice: Address the learning-curve complaints"),
        );
        await waitFor(() => expect(card(OLD)).toHaveTextContent("Dismissed"));
        expect(mockState.adviceRulings.at(-1)).toEqual({
            adviceId: OLD,
            body: { status: "dismissed", decided_by: BY },
        });
        expect(card(OLD).querySelector("ol")).toBeNull();

        fireEvent.click(
            screen.getByLabelText("Mark advice as not reviewed: Take the open question"),
        );
        await waitFor(() => expect(card(DISMISSED)).toHaveTextContent("Not reviewed"));
        expect(mockState.adviceRulings.at(-1)?.body).toEqual({ status: "pending", decided_by: BY });
        // Back in review, its words are readable again.
        expect(card(DISMISSED)).toHaveTextContent("no tracked brand is named in any answer");
        expect(mockState.adviceRulings).toHaveLength(3);
    }, 120_000);

    it("asks for the owner before a ruling on a protected project, then stores it once", async () => {
        protectMockProject(PROJECT_ID, "gaurav", "open sesame");
        // The shell mounts this dialog once; here it stands beside the section alone.
        renderApp(
            <>
                <ProjectUnlockDialog />
                <BrandAdviceSection projectId={PROJECT_ID} filters={LATEST} />
            </>,
        );
        await section();

        fireEvent.click(
            screen.getByLabelText("Approve advice: Answer the Coupa alternatives question"),
        );
        const asked = await screen.findByText("Unlock this project to make changes");
        const dialog = asked.closest(".ant-modal-content") as HTMLElement;
        // Refused by the server: nothing is stored and the card still says so.
        expect(mockState.adviceRulings).toEqual([]);
        expect(card(WAITING)).toHaveTextContent("Not reviewed");

        fireEvent.change(within(dialog).getByLabelText("Password"), {
            target: { value: "open sesame" },
        });
        fireEvent.click(within(dialog).getByText("Unlock", { selector: "span" }));
        await waitFor(() => expect(card(WAITING)).toHaveTextContent("Approved"));
        expect(mockState.adviceRulings).toEqual([
            { adviceId: WAITING, body: { status: "approved", decided_by: BY } },
        ]);
    }, 120_000);
});
