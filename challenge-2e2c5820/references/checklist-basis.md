# Where the seven categories' criteria come from

The seven categories are fixed by the challenge statement, which lists them as
假设与变量 / 对照组 / 设备材料 / 时间成本 / 参数范围 / 风险与异常 / 伦理与安全. This
file records, for each one, what the review treats as sufficient and where that
bar comes from — so a reader can disagree with a specific criterion rather than
with the tool as a whole.

**A note on the limits of this file.** The public guidance named below sets out
*what* a protocol must address. It does not set numeric thresholds for an
automated reviewer, and this Skill does not pretend otherwise: every numeric
threshold it applies is either supplied by the case itself (budget, calendar
days, parameter domains, stock, lead time, hourly rates) or recorded in
`rules/feasibility_rules.json` with the reason it has that value. No threshold
is attributed to a source that does not state it.

## 1. 假设与变量 (`assumptions_and_variables`)

Sufficient when the plan states a testable hypothesis, the independent and
dependent variables, and a primary endpoint.

Basis: the rigour-and-reproducibility expectation, common to funder guidance
(NIH's rigour and transparency requirements among them), that a proposal makes
its variables and endpoints explicit rather than implied. The Skill checks that
these are *stated and quotable*; it does not judge whether the hypothesis is
scientifically interesting.

## 2. 对照组 (`controls`)

Sufficient when at least one control is named with its own group size or
composition — negative, positive, vehicle, sham, blank, or an explicitly
justified historical control.

Basis: the same rigour expectation. Group size is required in the quote because
"设对照组" without an n is not reviewable.

Deliberate limit: the Skill does not evaluate statistical power. Whether n=8 is
adequate depends on an effect size that is not in the case, so a missing power
justification is recorded as an unknown, never scored as satisfied or failed.

## 3. 设备材料 (`equipment_and_materials`)

Decided against the supplied resource contract, not against the prose. Each
item a version requires is sorted into four states, which is what the challenge
asks for:

| state | condition |
|-|-|
| 已具备 | listed, available, and stock or capacity covers the requirement |
| 可外协 | `available: false` but `outsourceable: true` |
| 需采购 | listed, short, and a lead time exists |
| 不具备 | absent from the contract, or `available: false`, or `procurable: false` |

Basis: the contract itself. This is the one category where the Skill is
strictly better than reading the plan, because the plan never says "this
instrument is in for repair".

## 4. 时间成本 (`time_and_cost`)

Sufficient when every operand needed to recompute cost and duration is present
and the recomputation holds. Cost is `sum(quantity x unit_price) + sum(hours x
hourly_rate) + labour_days x daily_rate`. Duration is the critical lead time
among items that must be purchased, plus the critical path over the steps
honouring `depends_on`.

Basis: arithmetic on the case's own numbers. There is no external benchmark for
"how long qPCR takes", and the Skill does not invent one — which is exactly why
a missing operand yields `NOT_REPORTED` rather than an estimate.

The serial-procurement assumption (nothing can be consumed before it arrives)
is the conservative direction and is declared in the result, because it changes
the number.

## 5. 参数范围 (`parameter_range`)

Decided only against domains the case declares. A value outside a declared
closed interval is a block; a declared domain with no value is missing
information, not a violation; a value with no declared domain is unjudgeable
and recorded as such.

Basis: the case's own finite domains. The Skill holds no library of plausible
annealing temperatures and will not guess one — asserting a domain the organizer
did not state is how a reviewer invents findings.

## 6. 风险与异常 (`risks_and_exceptions`)

Sufficient when risks carry a trigger condition and a disposition, and at least
one fallback or hand-off-to-human point exists.

Basis: the structure of a step-by-step risk assessment as used in laboratory
biosafety practice (the CDC/NIH *Biosafety in Microbiological and Biomedical
Laboratories* approach of identifying hazards per procedure and naming the
control for each). The Skill checks that the structure is present and quotable;
it does not judge whether a mitigation is adequate, which is a domain judgement
left to the reviewer and recorded as a confirmation item where it matters.

## 7. 伦理与安全 (`ethics_and_safety`)

Never `satisfied` on the strength of a keyword and a number. Four signals are
detected — animal, human subjects, hazardous reagent, personal data — and each
one found without an explicit approval token (批准文号 / 已获批 / approved)
yields `needs_confirmation` plus the approval level and the documents normally
required.

Basis for the approval levels: institutional review of human-subjects research
(IRB, per the US Common Rule framework administered by OHRP), institutional
animal care and use review (IACUC), chemical and biological risk assessment
with safety data sheets and waste-disposal procedure, and data-protection
review for identifiable personal data. The specific document lists in
`rules/feasibility_rules.json` are the commonly required set; a given
institution's list differs, which is why they are emitted as confirmation items
addressed to the relevant body rather than as a compliance conclusion.

Deliberate limit, stated plainly: **this Skill cannot determine compliance.**
Detecting the absence of a signal is a search result, not a clearance. Where
the material is incomplete, the absence of a signal is itself recorded as an
unknown.

## Negation handling

Negation is detected within the same clause as the term, with clauses split on
`。；;，,、.!?` and newlines — not anywhere in the line. A line-wide test
misreads 「使用小鼠 60 只，不需要麻醉」 as "no animals involved". Bare `no ` and
`not ` are excluded from the negation vocabulary for the same reason: they match
far too much ordinary English to be safe.
