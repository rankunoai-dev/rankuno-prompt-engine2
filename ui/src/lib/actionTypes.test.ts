import { actionTitle, humanize } from "./actionTypes";

describe("action wording", () => {
    it("writes platform names as words", () => {
        expect(humanize("Win GOOGLE_AI_MODE and CHATGPT_SEARCH")).toBe(
            "Win Google AI Mode and ChatGPT Search",
        );
    });

    it("trims a padded topic inside the sentence", () => {
        expect(actionTitle({ title: "Own  Pricing  on GEMINI", subtopic: " Pricing " })).toBe(
            "Own Pricing on Gemini",
        );
    });

    it("leaves other words alone", () => {
        expect(humanize("Refresh the page")).toBe("Refresh the page");
    });
});
