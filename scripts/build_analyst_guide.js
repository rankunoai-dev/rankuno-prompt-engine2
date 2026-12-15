/**
 * Builds AI-Visibility-Analyst-Guide.docx - how to read an AI visibility
 * report, written for analysts rather than engineers.
 *
 * Deliberately contains no infrastructure language: no vendors, no caches, no
 * run identifiers, no settings. An analyst needs the dynamics of what the
 * engines do and how to act on it, not how the capture is plumbed.
 *
 *   node scripts/build_analyst_guide.js
 */
const fs = require("fs");
const path = require("path");
const {
    AlignmentType,
    BorderStyle,
    Document,
    Footer,
    HeadingLevel,
    LevelFormat,
    Packer,
    PageBreak,
    PageNumber,
    Paragraph,
    ShadingType,
    Table,
    TableCell,
    TableRow,
    TextRun,
    WidthType,
} = require("docx");

const W = 9000;
const INK = "1F2933";
const ACCENT = "1D4ED8";
const MUTED = "5B6670";
const BAND = "EEF2F7";
const WARN = "9A3412";

const VERSION = "1.0";
const UPDATED = "30 November 2026";

const h1 = (t) =>
    new Paragraph({
        heading: HeadingLevel.HEADING_1,
        spacing: { before: 360, after: 160 },
        children: [new TextRun({ text: t, bold: true, size: 32, color: ACCENT })],
    });
const h2 = (t) =>
    new Paragraph({
        heading: HeadingLevel.HEADING_2,
        spacing: { before: 260, after: 120 },
        children: [new TextRun({ text: t, bold: true, size: 25, color: INK })],
    });

function p(content, opts = {}) {
    const runs = (typeof content === "string" ? [{ text: content }] : content).map(
        (r) =>
            new TextRun({
                text: r.text,
                bold: r.bold ?? false,
                italics: r.italics ?? false,
                size: opts.size ?? 22,
                color: r.color ?? opts.color ?? INK,
            }),
    );
    return new Paragraph({ spacing: { after: opts.after ?? 140, line: 300 }, children: runs });
}

const quiet = (t) => p(t, { color: MUTED, size: 20 });

function bullet(content) {
    const runs = (typeof content === "string" ? [{ text: content }] : content).map(
        (r) =>
            new TextRun({
                text: r.text,
                bold: r.bold ?? false,
                italics: r.italics ?? false,
                size: 22,
                color: INK,
            }),
    );
    return new Paragraph({
        numbering: { reference: "b", level: 0 },
        spacing: { after: 80, line: 300 },
        children: runs,
    });
}

function cell(text, { bold = false, width, shade, color = INK } = {}) {
    return new TableCell({
        width: { size: width, type: WidthType.DXA },
        shading: shade ? { type: ShadingType.CLEAR, fill: shade, color: "auto" } : undefined,
        margins: { top: 80, bottom: 80, left: 120, right: 120 },
        children: [
            new Paragraph({
                spacing: { after: 0, line: 280 },
                children: [new TextRun({ text, bold, size: 20, color })],
            }),
        ],
    });
}

function table(header, rows, widths) {
    const head = header
        ? [
              new TableRow({
                  tableHeader: true,
                  children: header.map((t, i) =>
                      cell(t, { bold: true, width: widths[i], shade: BAND }),
                  ),
              }),
          ]
        : [];
    return new Table({
        width: { size: W, type: WidthType.DXA },
        columnWidths: widths,
        rows: [
            ...head,
            ...rows.map(
                (r) => new TableRow({ children: r.map((t, i) => cell(t, { width: widths[i] })) }),
            ),
        ],
    });
}

const spacer = () => new Paragraph({ spacing: { after: 200 }, children: [] });
const rule = () =>
    new Paragraph({
        spacing: { before: 200, after: 200 },
        border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: "D4DBE3", space: 4 } },
        children: [],
    });
const pageBreak = () => new Paragraph({ children: [new PageBreak()] });

const body = [];

/* ---- cover ---- */
body.push(
    new Paragraph({ spacing: { before: 2300, after: 0 }, children: [] }),
    new Paragraph({
        spacing: { after: 100 },
        children: [new TextRun({ text: "Reading an AI Visibility Report", bold: true, size: 54, color: INK })],
    }),
    new Paragraph({
        spacing: { after: 380 },
        children: [new TextRun({ text: "A guide for analysts", size: 32, color: ACCENT })],
    }),
    p(
        "How AI answer engines behave, what the report measures, why every question is asked " +
            "more than once, and how to turn a row in the spreadsheet into advice a client can act on.",
        { size: 24, color: MUTED },
    ),
    spacer(),
    table(
        null,
        [
            ["Version", VERSION],
            ["Updated", UPDATED],
            ["For", "Analysts and account teams presenting AI visibility findings"],
            ["Worked example", "Manulife Canada - 100 prompts, 3 platforms"],
        ],
        [2300, 6700],
    ),
    pageBreak(),
);

/* ---- 1 ---- */
body.push(
    h1("1. What this report actually measures"),
    p(
        "Buyers increasingly ask a question in full sentences - of ChatGPT, of Google's AI " +
            "answers - and get one composed paragraph with a handful of sources. There is no page " +
            "two. Either the answer names your client and links to them, or they were not in the " +
            "conversation.",
    ),
    p(
        "This report is the measurement of that. We take real buying questions, put them to the " +
            "AI answer engines exactly as a buyer would ask them, and record what came back.",
    ),
    p([
        { text: "The single most important thing to understand: ", bold: true },
        {
            text: "we never put the client's name into the question. The engines are asked a " +
                "neutral buying question, and the brand is only looked for afterwards, in the " +
                "answer. So when the report says the client appeared, nothing in the question " +
                "invited it. That is what makes the finding defensible in front of a client.",
        },
    ]),
    rule(),
);

/* ---- 2 ---- */
body.push(
    h1("2. Mentioned and Cited are different things"),
    p("Almost every conversation about this report turns on the difference between these two."),
    spacer(),
    table(
        ["Term", "What it means", "What it is worth"],
        [
            [
                "Mentioned",
                "The answer says the client's name, with no link.",
                "Awareness. The engine knows they exist, but sends the reader nowhere.",
            ],
            [
                "Cited",
                "A client page is credited as a source, with a clickable link.",
                "The real prize. This is the traffic, and the authority.",
            ],
        ],
        [1500, 3600, 3900],
    ),
    spacer(),
    p([
        { text: "The gap between the two is the opportunity. ", bold: true },
        {
            text: "In the Manulife Canada run, one platform named the brand in roughly three " +
                "quarters of answers and linked it in about one in seven. That gap is not a " +
                "measurement problem - it is the finding. The engine already believes the brand " +
                "belongs in the answer; it just does not consider their pages the best source for it.",
        },
    ]),
    p(
        "That is usually the cheapest win available, and it is the first thing to look for in any " +
            "new market.",
    ),
    rule(),
);

/* ---- 3 - the samples section ---- */
body.push(
    h1("3. Why every question is asked more than once"),
    p([
        { text: "AI answer engines do not give the same answer twice. ", bold: true },
        {
            text: "Ask the identical question a minute apart and you can get a different " +
                "explanation, a different set of sources, and a different list of brands. This is " +
                "normal behaviour, not a fault, and it is the single biggest trap in this kind of work.",
        },
    ]),
    p(
        "So one answer tells you almost nothing. If an analyst asks a question once, sees the " +
            "client cited, and reports “we are cited for this question”, they may simply " +
            "have been lucky.",
    ),
    p([
        { text: "That is why we ask each question twice on each platform. ", bold: true },
        { text: "Each answer is called a sample. Two samples let us see whether a result repeats." },
    ]),
    spacer(),
    h2("Reading 1 of 2 and 2 of 2"),
    table(
        ["What you see", "What it means", "How much to trust it"],
        [
            [
                "2 of 2",
                "Appeared both times.",
                "Solid. Report it. These are the rows to build a story on.",
            ],
            [
                "0 of 2",
                "Appeared neither time.",
                "Solid. A genuine absence, and usually a content gap.",
            ],
            [
                "1 of 2",
                "Appeared once, not the other time.",
                "The weakest possible result. It tells you the answer is unsettled, not which way it leans. Never report this as “50%”.",
            ],
        ],
        [1500, 3200, 4300],
    ),
    spacer(),
    p([
        { text: "Why we do not simply average the two. ", bold: true },
        {
            text: "A single “1 of 2” is statistically almost meaningless - with only two " +
                "observations, the true rate could be almost anything. Presented as “50% " +
                "visibility” it sounds like a measurement. It is not. Every one of these rows " +
                "is flagged in the report so nobody quotes it by accident.",
        },
    ]),
    p([
        { text: "Across a hundred questions, though, the picture is reliable. ", bold: true },
        {
            text: "Individual rows are noisy; the platform-level rate over two hundred answers is " +
                "not. Use single rows as evidence and examples. Use the totals as the number you " +
                "put on a slide.",
        },
    ]),
    spacer(),
    p([
        { text: "A way to explain it to a client: ", italics: true },
        {
            text: "asking an AI engine a question is like asking two different staff members in " +
                "the same shop. If both recommend you, that is the shop's view. If one does and " +
                "one does not, you have learned the shop has no settled view - which is itself " +
                "worth knowing, and is a different problem from being unknown.",
            italics: true,
        },
    ]),
    rule(),
);

/* ---- 4 ---- */
body.push(
    h1("4. Agreement: how settled an engine is"),
    p(
        "Beyond whether the client appeared, we record how much the two answers agreed on their " +
            "sources. The report shows this as an agreement percentage per question, and lists the " +
            "sources that appeared in both answers separately from those that appeared in only one.",
    ),
    spacer(),
    table(
        ["Agreement", "What it means", "What to do"],
        [
            [
                "High (roughly 70%+)",
                "The engine has a settled view of who the authorities are.",
                "Getting onto that source list is a durable win. Worth real investment.",
            ],
            [
                "Medium (roughly 35-70%)",
                "A stable core of sources, with the rest rotating.",
                "Target the stable core. Treat the rotating names as noise.",
            ],
            [
                "Low (under roughly 35%)",
                "The engine returns substantially different sources each time.",
                "Do not chase individual sources here. The category is unsettled, which also means it is winnable.",
            ],
        ],
        [1700, 3500, 3800],
    ),
    spacer(),
    p([
        { text: "This is one of the most useful things in the report, and it surprises people. ", bold: true },
        {
            text: "In the Manulife Canada run, agreement ranged from about a fifth to about a half " +
                "depending on the platform. The least settled platform returned mostly different " +
                "sources every time it was asked. A competitor who appears once in that environment " +
                "has not “won” the question, and neither has anyone else.",
        },
    ]),
    p([
        { text: "The practical rule: ", bold: true },
        {
            text: "a source that appears in both answers is a real authority for that question. A " +
                "source that appears in only one is a coin toss. Build recommendations on the first " +
                "kind.",
        },
    ]),
    rule(),
);

/* ---- 5 ---- */
body.push(
    h1("5. Reading one row"),
    p(
        "Each row is one question on one platform. The two answers sit side by side so you can " +
            "always see what the engine actually said.",
    ),
    spacer(),
    table(
        ["Column group", "What to look at"],
        [
            ["Section and Prompt", "The question, and the topic family it belongs to."],
            ["Platform", "Which AI surface answered."],
            [
                "Brand cited / mentioned",
                "“2 of 2”, “1 of 2” or “0 of 2”, with the rate beside it. Read the count, not the percentage.",
            ],
            [
                "Citations - Sample 1 / Sample 2",
                "Every source each answer credited. Client links are highlighted in red, competitors in blue.",
            ],
            [
                "Citations in both",
                "The sources that appeared both times. The most reliable thing on the row.",
            ],
            ["Citation overlap", "How much the two answers agreed. See section 4."],
            ["Competitors", "Rivals named in the text or credited as a source."],
            [
                "Mention sentences",
                "Only the sentences naming the client or a rival. This is what you actually read.",
            ],
            [
                "Full response",
                "The complete answer, verbatim. Every claim in the report can be checked here.",
            ],
            ["Note", "Anything that should stop you taking the row at face value. See section 6."],
        ],
        [2600, 6400],
    ),
    spacer(),
    p([
        { text: "Use the mention sentences, not the full answers, for day-to-day work. ", bold: true },
        {
            text: "The full responses are there so that any figure can be traced back to the exact " +
                "words an engine used - useful when a client challenges a finding, and rarely " +
                "needed otherwise.",
        },
    ]),
    pageBreak(),
);

/* ---- 6 ---- */
body.push(
    h1("6. The Note column"),
    p(
        "This is the honesty column. It is filled automatically, and it exists so that nobody " +
            "quotes a number the data cannot support.",
    ),
    spacer(),
    table(
        ["If the Note says", "It means", "What to do"],
        [
            [
                "Named but never linked",
                "The engine talks about the client but sends readers elsewhere.",
                "Your strongest lead. Find which page the engine cites instead and beat it.",
            ],
            [
                "Samples disagree",
                "The two answers did not agree on this.",
                "Use as a signal, never as a statistic. Do not put it on a slide alone.",
            ],
            [
                "The engine is unstable on this prompt",
                "The two answers shared very few sources.",
                "Do not chase a single source. Look at the topic as a whole instead.",
            ],
            [
                "No AI answer was shown",
                "The engine returned no AI answer for this question.",
                "Not a failure and not an absence. The surface simply did not appear.",
            ],
            [
                "Sample failed",
                "One answer could not be collected.",
                "The rate is calculated on what succeeded. Nothing is counted as absence.",
            ],
            [
                "Destination unknown",
                "A source was credited through a link we could not resolve to a site.",
                "Affects the source list only. It never changes whether the client was cited.",
            ],
            [
                "Counted via <domain>",
                "A client property was found that was not on the original domain list.",
                "Good news - visibility was being undercounted. Check the domain list is complete.",
            ],
        ],
        [2300, 3100, 3600],
    ),
    rule(),
);

/* ---- 7 ---- */
body.push(
    h1("7. Turning the report into recommendations"),
    p("Work in this order. It runs from cheapest win to longest haul."),
    spacer(),
    bullet([
        { text: "1. Named but never linked. ", bold: true },
        {
            text: "The engine already accepts the client belongs in the answer. Find the page it " +
                "cites instead, and work out what that page answers which the client's does not.",
        },
    ]),
    bullet([
        { text: "2. Sources that appear in both answers. ", bold: true },
        {
            text: "These are the durable authorities for a question. Being cited by them, or " +
                "replacing them, is a lasting gain rather than a lucky one.",
        },
    ]),
    bullet([
        { text: "3. Questions with no client appearance at all. ", bold: true },
        {
            text: "A genuine content gap. Check whether a page exists and is simply not winning, " +
                "or whether nothing addresses the question.",
        },
    ]),
    bullet([
        { text: "4. Competitors cited where the client is absent. ", bold: true },
        {
            text: "The clearest competitive story, and the easiest to present. Quote the engine's " +
                "own words from the full response column.",
        },
    ]),
    bullet([
        { text: "5. Whole sections that underperform. ", bold: true },
        {
            text: "Group the rows by Section. A topic family that is weak across every platform is " +
                "a strategy problem, not a page problem.",
        },
    ]),
    spacer(),
    p([
        { text: "Pay attention to platform differences. ", bold: true },
        {
            text: "The same brand can be strong on one AI surface and nearly invisible on another, " +
                "because they draw on different sources. Treat each platform as its own channel " +
                "rather than averaging them into a single score.",
        },
    ]),
    rule(),
);

/* ---- 8 ---- */
body.push(
    h1("8. What this report cannot tell you"),
    p(
        "Knowing the limits is what keeps the findings credible. State these before a client " +
            "finds them.",
    ),
    spacer(),
    table(
        ["Limit", "What it means in a client conversation"],
        [
            [
                "It is a close proxy, not a recording of a user's screen",
                "We ask the engines directly and in a controlled, comparable way. It is the honest way to measure this, not a screenshot of someone's session.",
            ],
            [
                "One market per report",
                "Results are specific to the country they were captured for. Another market is another capture, and the numbers are not interchangeable.",
            ],
            [
                "A moment in time",
                "These engines change. A report is a dated reading, which is why trend over repeated captures matters more than any single number.",
            ],
            [
                "Two answers per question is a thin base for one row",
                "Strong at the platform level over a hundred questions; weak for any individual question. The Note column marks where this bites.",
            ],
            [
                "A share of sources cannot be traced to a site",
                "Some engines credit sources through links that do not resolve to a named site. It affects source lists, never whether the client was cited.",
            ],
        ],
        [2800, 6200],
    ),
    rule(),
);

/* ---- 9 ---- */
body.push(
    h1("9. Worked example: Manulife Canada"),
    p("100 questions, three platforms, two answers each - 300 rows."),
    spacer(),
    table(
        ["Platform", "Cited", "Mentioned", "Agreement"],
        [
            ["Google AI Overview", "36%", "63%", "41%"],
            ["Google AI Mode", "15%", "76%", "21%"],
            ["ChatGPT Search", "12%", "39%", "53%"],
        ],
        [3000, 2000, 2000, 2000],
    ),
    spacer(),
    p([{ text: "What an analyst should take from this:", bold: true }]),
    bullet(
        "The brand is widely known and poorly linked. One platform names it in three quarters of answers and links it in one in seven - the largest single opportunity in the dataset.",
    ),
    bullet(
        "Google's AI Overview is the strongest surface and the one worth defending first; ChatGPT is the weakest and barely knows the brand.",
    ),
    bullet(
        "Agreement is low everywhere. The category has no settled set of authorities, which means positions are winnable - and that no competitor's single appearance should be over-read.",
    ),
    bullet(
        "The main competitor is cited more often than the client in the client's own home market. That is the headline a client will react to.",
    ),
    spacer(),
    quiet(
        "Figures are from the capture dated in the report file. Always quote the report, not this guide - this example will age.",
    ),
    rule(),
);

/* ---- 10 ---- */
body.push(
    h1("10. Questions you will be asked"),
    spacer(),
    table(
        ["Question", "Answer"],
        [
            [
                "“Why is this different from what I see in ChatGPT?”",
                "Because the engines answer differently every time, and your location and history shape what you see. One personal check is a single sample; the report is two hundred, captured in one controlled market.",
            ],
            [
                "“We rank first on Google, why are we not in the AI answer?”",
                "They are different systems. The AI answer picks sources it judges best for the question, which is not the same as the ranked list below it. This report measures the first; a rank tracker measures the second.",
            ],
            [
                "“Is 36% good?”",
                "Only against yourself over time and against named competitors in the same capture. There is no industry benchmark, and anyone quoting one is guessing.",
            ],
            [
                "“Why only two answers per question?”",
                "Each answer costs money, so it is a trade between depth per question and breadth across questions. A hundred questions asked twice tells you more about a brand than ten asked twenty times.",
            ],
            [
                "“Can you guarantee we will be cited if we do this?”",
                "No. We can show which sources the engines currently trust for a question and what those pages do. Influence is real; control is not.",
            ],
        ],
        [3000, 6000],
    ),
);

const doc = new Document({
    creator: "RankUno",
    title: "Reading an AI Visibility Report - a guide for analysts",
    description: "How AI answer engines behave and how to turn the report into client advice.",
    numbering: {
        config: [
            {
                reference: "b",
                levels: [
                    {
                        level: 0,
                        format: LevelFormat.BULLET,
                        text: "•",
                        alignment: AlignmentType.LEFT,
                        style: { paragraph: { indent: { left: 420, hanging: 260 } } },
                    },
                ],
            },
        ],
    },
    sections: [
        {
            properties: { page: { margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } } },
            footers: {
                default: new Footer({
                    children: [
                        new Paragraph({
                            alignment: AlignmentType.RIGHT,
                            children: [
                                new TextRun({
                                    text: "Reading an AI Visibility Report · v" + VERSION + " · ",
                                    size: 16,
                                    color: MUTED,
                                }),
                                new TextRun({ children: [PageNumber.CURRENT], size: 16, color: MUTED }),
                            ],
                        }),
                    ],
                }),
            },
            children: body,
        },
    ],
});

const out = path.join(__dirname, "..", "reports", "AI-Visibility-Analyst-Guide.docx");
Packer.toBuffer(doc).then((buf) => {
    fs.writeFileSync(out, buf);
    console.log(`wrote ${out} (${buf.length} bytes)`);
});
