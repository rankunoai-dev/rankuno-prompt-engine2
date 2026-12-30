import { intervalText } from "./format";

describe("intervalText", () => {
    it.each([
        ["1d", "every day"],
        ["2d", "every 2 days"],
        ["1w", "every week"],
        ["10h", "every 10 hours"],
        [" 2D ", "every 2 days"],
        ["daily", "daily"],
        ["soon", "soon"],
    ])("writes %s as words", (interval, words) => {
        expect(intervalText(interval)).toBe(words);
    });
});
