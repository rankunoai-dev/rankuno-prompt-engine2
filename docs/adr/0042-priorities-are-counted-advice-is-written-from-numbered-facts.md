# ADR 0042 — Priorities are counted; advice is written from numbered facts and checked in code

**Date**: 2026-12-30
**Status**: Accepted (cycle 0039; the operator approved the build order of the
brand performance investigation, whose sixth step is "priorities and advice".
The rule that advice stays internal until an analyst approves each card is the
investigation's recommended default; the operator has not yet ruled on it)
**Builds on**: ADR 0020 (pooled counts and 95% ranges), ADR 0032 (rival
sentiment stays out of a client's report), ADR 0033 (a model's finding is a
candidate until an analyst rules), ADR 0034 (no composite score; a paid pass is
an owner command), ADR 0038 (downloads), ADR 0039 (one record per answer),
ADR 0041 (themes)

## Context

The Brand performance tab prints tables: who is named, on which platform, for
which questions, from which sites, and in what words. A reader then asks two
things. Which of these gaps is the largest? And what should be done about it?

The first question can be counted. The second needs sentences, so it needs a
language model. Five things can go wrong when a model writes advice from
figures:

- It states a number that is in no table.
- It states one platform's figure as if it were the figure for every platform.
- A question or a site name it is shown holds an instruction, and it follows it.
- Its wording reads as a finding someone checked.
- New answers arrive and the advice still quotes the old figures.

## Decision

1. **A priority is found by code and counted on every read.** Each finder
   reads the page's own tables and returns a gap, or nothing. Nothing about a
   priority is stored, and no model takes part.
2. **A comparison is a priority only when it is settled.** Where a finder
   compares two rates, the gap is listed only if their 95% ranges do not
   overlap. A gap of one or two answers, or sentences, is never listed,
   whatever the finder: the tables still show it, and it is too small to
   rank or to pay for advice about.
3. **A priority is ranked inside its section by a count.** The four sections
   are brand performance, what drives it, how the brand is described, and what
   people ask. Inside a section the largest gap, in answers or in sentences,
   comes first. Nothing is ranked across sections and there is no score.
4. **Every priority carries its facts.** A fact is one sentence written by
   code from a figure the page prints, with the brand, the platform and the
   counts it rests on. A fact that says how a rival is described is marked, so
   a client's report can leave it out (ADR 0032).
5. **The model writes one card for one priority, from numbered lines.** It is
   shown the brand's name, one line that states the scope, the finding, and
   the finding's facts, each on one numbered line. It is shown no answer text,
   no quoted sentence and no cited page. Its reply is a title, a body, one to
   five steps, and the numbers of the facts it used. The reply schema accepts
   only the numbers it was shown.
6. **Code checks the card before it is stored.**
   - Every figure in the card must be in a fact the card cites, in the scope
     line, or in the brand's name. `0` is always allowed.
   - A figure that only a platform's fact holds must stand in a sentence that
     names that platform.
   - A quantity in words ("half", "twice", "dozens", "forty") is refused: it
     is a number worked out by the model. The one exception is a word that a
     cited fact itself holds, such as a product name inside a question.
   - A web address or markup is refused.
   - The card must cite at least one fact of its finding, and keep to the
     length limits.
   A refused card is paid for, counted with its reason, and not stored.
7. **A card is "not reviewed" until an owner rules.** An owner approves or
   dismisses it, on the page or from the command line. A ruling is free, calls
   no model, and outlives every later pass. The text of a card cannot be
   edited.
8. **A card keeps the facts it was written from and a fingerprint of its
   scope.** The fingerprint covers the period, the runs, the number of answers,
   the platforms and the tracked brands. On every read today's facts are set
   beside the stored ones, and the card says whether the answers are the same,
   which facts read differently, and whether its gap is still listed.
9. **Advice is written for a whole period.** While a platform, topic or
   question filter is on, the priorities follow the filter and the cards are
   left out, because a card's figures are the unfiltered ones.
10. **The pass is an owner command with caps.**
    `scripts/research.py advice --project <id>` lists the gaps, the number of
    calls and the worst-case price, and spends nothing. With `--approve-spend`
    it runs, and stops before the call that could pass `ADVICE_BUDGET_USD`,
    after `ADVICE_MAX_CARDS_PER_RUN` cards, after `ADVICE_CARDS_PER_SECTION`
    gaps of one section, or after three vendor failures in a row. A gap that
    has a card for the same scope is not asked again, whatever its ruling.
11. **Reading is free and open like the page.**
    `GET /api/projects/{id}/brand-performance/advice` calls no vendor and sits
    outside the owner guard. `PUT .../advice/{advice_id}` is owner only.

## Alternatives rejected

- **Let the model read the tables and choose the priorities.** Its ranking
  cannot be checked and can change between two runs on the same data.
- **One call that writes all the advice.** One wrong figure would refuse every
  card, and it would not be clear which fact supports which sentence.
- **A second model that checks the first.** It costs another call and can be
  wrong in the same way. A figure either is in a cited fact or is not, and code
  can tell.
- **Allow any figure that is somewhere on the page.** That is how one
  platform's rate comes to be presented as the total.
- **One score that ranks every gap.** Answers and sentences are different
  units, and ADR 0034 rules out a composite score.
- **Store the priorities.** They would be stale after the next run. Counting
  them takes about as long as reading the page.
- **Let an analyst edit a card's text.** An edited card would hold figures no
  check has read. Recorded as a gap; an edit that runs the same checks is
  possible later.
- **Show advice to a client as soon as it is written.** A model's wording would
  reach a report unread.

## Consequences

- Honest wording can be refused: "about a third", or a platform's figure in the
  sentence after the one that names the platform. The reason is printed, the
  call is paid for, and the next pass asks again.
- A number written as a word below eleven ("three answers") is not checked.
- There is advice only about what the tables count. A gap the page cannot see
  has no card.
- After a new run every card of the period is marked as written before the
  latest answers, and a new pass writes cards for the new scope. Older cards
  stay stored; the page shows the newest card of each gap.
- The advice pass uses the report model, which costs more per call than the
  judge model. The dry run prints the price before anything is spent.
- Two more tables, `brand_advice` and `brand_advice_facts`, keyed by project.
  The price of each card is kept on its row and in the usage ledger; a refused
  card is in the usage ledger only.
- A read of the priorities counts the page's tables again, so it costs about
  one page read.
