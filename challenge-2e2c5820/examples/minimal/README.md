# Minimal invocation example

**Everything in this directory is an illustrative example, not a platform case
and not a formal case result.** The scientific scenario, the prices, the stock
levels, the lead times, the booking capacity and the approval states were all
constructed by the author to exercise the interface. They must not be cited as
real quotations or as the real state of any laboratory.

The example also includes a compact excerpt: `result.illustrative.json` shows
the top-level schema and representative entries produced by the commands below
(trimmed under 10 KB to avoid bloating the Skill package). Run the commands to
generate the full `result.json`, `review.md`, `inventory.tsv`, and
`repro_manifest.json`.

## Files

| file | role |
|-|-|
| `case.json` | the input. Three candidate plan versions, a resource/price/booking contract, two hard constraints, three finite parameter domains. |
| `review.json` | the step-2 product: the reviewer's judgement, seven categories per version, each claim anchored to a verbatim quote. |
| `result.illustrative.json` | the deliverable produced from those two. |

## Run it

```bash
cd <this package>

python3 scripts/review_plan.py scan \
    --input examples/minimal/case.json \
    --work /tmp/demo/work --output /tmp/demo/out

python3 scripts/review_plan.py audit \
    --input examples/minimal/case.json \
    --review examples/minimal/review.json \
    --work /tmp/demo/work --output /tmp/demo/out
```

`/tmp/demo/out/result.json` will match `result.illustrative.json` apart from
the timestamps and the `preflight` paths. `/tmp/demo/out/review.md` is the same
review as a readable table.

## What the example is built to show

The three versions were written so that each takes a different path through the
checks:

| version | outcome | why |
|-|-|-|
| `P1@v2` | `conditionally_feasible` | nothing blocks it. Cost 15588 is within the 30000 budget, 66 days within the 75 available, all three parameters in domain, both instruments available, step order sound. Its conditions are real ones: animal-ethics approval is unsubmitted, and the mice must be ordered (stock 0, lead time 28 d — which is 28 of those 66 days). |
| `P2@v1` | `not_feasible_as_written` | five blocks. The confocal microscope is `available: false` with no outsourcing, recomputed cost 36250 exceeds the 30000 budget by 6250, 40 person-days exceed the 30 available, and two parameters sit outside their declared domains (72 °C against [58, 62]; 3.0 µg against [0.5, 2.0]). Its declared total of 32000 also disagrees with the recomputation by 4250 — both numbers are kept, neither overwrites the other. |
| `P3@v1` | `not_feasible_as_written` | two blocks plus three honest refusals. It uses a reagent kit absent from the contract, and lists 取材与冻存 before its prerequisite 造模与饲养. Because two unit prices and one lead time are missing, **no total cost and no total duration are emitted at all** — both are `NOT_REPORTED`, with the missing operands named. The plan claims to be the cheap option; that claim is not checkable, and the result says so instead of estimating. |

`P3@v1` is the case worth reading closely. A reviewer who sums the four prices
that *are* present would report a cost for it and rank it cheapest. That number
would be wrong in a way nobody downstream could detect.

## Illustrative, in both directions

The `_note` field at the top of each file says the same thing in Chinese and
the heading of this file says it in English: these are examples. The package
contains no pre-written answer for any organizer case, and the Skill has no
path that returns a stored result instead of running.
