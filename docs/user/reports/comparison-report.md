# Fictional sample analysis

## Executive summary

The proposals differ in duration, price structure, support, and acceptance terms. **Northstar (NS-2047)** quotes a 12-week pilot at $67,500, targets 99.9% availability, and offers 24/7 Severity-One support with a one-hour acknowledgement target; it sets no minimum relevance score. (N-02) (N-05) (N-06) (N-07) **Cedar Ridge (CRD-118)** quotes a 10-week pilot at $63,000, targets 99.5% availability, and proposes an 80% top-five relevance acceptance target on the agreed evaluation set—not a general guarantee. (C-02) (C-05) (C-06) (C-07) **BluePeak (BPA-77)** quotes an eight-week pilot at $78,000, includes a standard shared-drive connector, and states a 30-minute 24/7 Severity-One acknowledgement target—but its weekday-only desk hours leave after-hours coverage unresolved. (B-01) (B-02) (B-06)

## Comparison

| Dimension | Northstar — NS-2047 | Cedar Ridge — CRD-118 | BluePeak — BPA-77 |
|---|---|---|---|
| Scope and duration | 12-week pilot; up to 500 users and 100,000 documents; dedicated tenant in a selected US region. (N-01) | 10-week pilot; up to 500 users and 100,000 documents; logically isolated tenant in a selected US region. (C-01) | 8-week pilot; up to 500 users and 100,000 documents; dedicated tenant in a selected US region; includes one standard shared-drive connector. (B-01) |
| Price | $67,500 quoted total, including $42,000 implementation and $8,500/month subscription; taxes and customer-incurred cloud charges excluded. (N-02) | $63,000 quoted total, including $30,000 setup and three months at $11,000/month; taxes and directly billed cloud charges excluded. (C-02) | $78,000 fixed pilot price, paid 50% at kickoff and 50% at handover; hosting and two training sessions included; taxes and third-party cloud egress excluded; no renewal subscription included. (B-02) |
| Schedule | 12-week estimate; assumes sample corpus and test users by end of week two. (N-03) | 10-week estimate; assumes identity-provider access and initial corpus during week one. (C-03) | 8-week estimate; assumes timely shared-drive access and weekly customer decision-maker reviews. (B-03) |
| Data handling | TLS 1.2+ in transit, AES-256 at rest; no shared-model training; deletion within 30 days after written termination confirmation; logs retained 12 months. (N-04) | TLS 1.2+ in transit, AES-256 at rest; no shared-model training; deletion within 14 days after written termination confirmation; logs retained six months. (C-04) | TLS 1.2+ in transit, AES-256 at rest; no shared-model training; deletion within 30 days after written termination confirmation; logs retained 12 months. (B-04) |
| Availability | 99.9% monthly target at search API; stated exclusions apply; credits capped at 10% of affected month’s subscription fee. (N-05) | 99.5% monthly target at search API; stated exclusions apply; credits capped at 5% of affected month’s subscription fee. (C-05) | 99.9% monthly commitment at search API; stated exclusions apply; credits capped at 10% of affected month’s fee. (B-05) |
| Support | 24/7 Severity-One support through web portal; one-hour acknowledgement target, not a resolution-time guarantee. (N-06) | Weekday support, 08:00–18:00 US Eastern, excluding holidays; two-hour Severity-One acknowledgement target during support hours; after-hours response is a separate, unpriced add-on. (C-06) | Desk staffed weekdays, 09:00–17:00 US Pacific; proposal also states a 30-minute Severity-One acknowledgement target 24/7, but does not explain after-hours coverage or whether the target applies then. (B-06) |
| Acceptance and exclusions | Administrator guide and one 90-minute training; no minimum relevance score; custom connectors, remediation, and production migration excluded. (N-07) | Two training sessions and evaluation summary; proposed 80% top-five relevance target applies to the agreed evaluation set, not other queries; custom connectors, migration, and remediation excluded. (C-07) | Two training sessions and demonstration of agreed queries; no minimum relevance score; other custom connectors, remediation, and production migration excluded. (B-07) |

## Conditional recommendations

- **If lowest quoted pilot total is the priority**, Cedar Ridge has the lowest quoted total at $63,000; compare its 99.5% availability target and weekday support terms against requirements. (C-02) (C-05) (C-06)
- **If a shorter estimated pilot is the priority**, BluePeak estimates eight weeks, but treat its Severity-One after-hours terms as unresolved until clarified in writing. (B-03) (B-06)
- **If 24/7 Severity-One support is important**, Northstar explicitly offers 24/7 support with a one-hour acknowledgement target. BluePeak states a 24/7 30-minute target, but its relationship to weekday desk hours needs clarification before relying on it. (N-06) (B-06)
- **If a stated relevance acceptance target is important**, Cedar Ridge proposes an 80% top-five target on an agreed evaluation set; confirm the evaluation-set definition and acceptance process. (C-07)

## Clarification questions

1. **BluePeak:** Does the 30-minute Severity-One acknowledgement target apply outside the service desk’s Monday–Friday, 09:00–17:00 Pacific staffing hours? Who handles after-hours incidents, if anyone, and can BluePeak confirm the applicable coverage and target in writing? The proposal leaves this unresolved; no on-call coverage is assumed here. (B-06)
2. **Cedar Ridge:** What is the price and service commitment for the separate after-hours incident-response add-on? (C-06)
3. **Cedar Ridge:** How will the agreed evaluation set, “relevant result” scoring, and the proposed 80% top-five acceptance target be defined and measured? (C-07)
4. **All vendors:** Please confirm the quoted total and schedule against the stated volume, user, region, access, and customer-input assumptions, and identify any expected charges excluded from the quote. (N-02) (N-03) (N-08) (C-02) (C-03) (C-08) (B-02) (B-03) (B-08)
