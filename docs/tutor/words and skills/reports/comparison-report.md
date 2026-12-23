# Vendor Proposal Evaluation Report: Private Document Search Pilot

**Date:** 2026-04-18
**Evaluation Standard:** `skills/vendor-proposal-evaluation-standard.md`
**Inputs Evaluated:**
- **BluePeak Analytics** — Proposal ID: `BPA-77` (`proposals/proposal-bluepeak.md`)
- **Cedar Ridge Digital** — Proposal ID: `CRD-118` (`proposals/proposal-cedar.md`)
- **Northstar Systems** — Proposal ID: `NS-2047` (`proposals/proposal-northstar.md`)

---

## 1. Executive Summary

This evaluation compares three competitive proposals for an enterprise Private Document Search Pilot targeting up to 500 named employees and 100,000 documents across standard office document formats (PDF, DOCX, Markdown).

- **Northstar Systems (`NS-2047`)** offers a 12-week pilot with a quoted total of $67,500 ($42,000 implementation + $8,500/month) (N-01, N-02, N-03). It commits to a 99.9% monthly availability target (N-05) and provides true 24/7 Severity-One incident support via web portal with a 1-hour acknowledgement target (N-06). However, it sets no minimum search relevance score guarantee at acceptance (N-07).
- **Cedar Ridge Digital (`CRD-118`)** presents the lowest quoted pilot total at $63,000 ($30,000 setup + $11,000/month for 3 months) over a 10-week schedule (C-01, C-02, C-03). It is the only vendor proposing a concrete relevance acceptance target (at least 80% of evaluation queries returning relevant results in the top five) (C-07). However, availability is lower at 99.5% (C-05), support is strictly business hours (M–F 08:00–18:00 ET) with a 2-hour acknowledgement target, and after-hours coverage requires an unpriced add-on (C-06).
- **BluePeak Analytics (`BPA-77`)** quotes the fastest timeline (8 weeks) and includes a pre-built standard shared-drive connector, but carries the highest pilot price of $78,000 fixed (B-01, B-02, B-03). While targeting 99.9% availability (B-05), it introduces a material operational SLA ambiguity: it asserts a 24/7 Severity-One 30-minute acknowledgement target while staffing its service desk only Monday–Friday 09:00–17:00 PT, leaving after-hours coverage unconfirmed (B-06). It explicitly declines any minimum relevance score commitment (B-07).

---

## 2. Vendor Comparison Matrix

Every cell contains verified factual statements and exact source clause citations from the respective proposal documents.

| Evaluation Dimension | BluePeak Analytics (`BPA-77`) | Cedar Ridge Digital (`CRD-118`) | Northstar Systems (`NS-2047`) |
| :--- | :--- | :--- | :--- |
| **Scope & Capacity** | 8-week pilot for 500 named users and 100,000 documents in customer US cloud region; PDF, DOCX, Markdown; includes 1 shared-drive connector (B-01). | 10-week pilot for 500 named users and 100,000 documents in logically isolated tenant in customer US cloud region; PDF, DOCX, Markdown (C-01). | 12-week pilot for 500 named users and 100,000 documents in dedicated tenant in customer US cloud region; PDF, DOCX, Markdown (N-01). |
| **Pricing & Terms** | Fixed **$78,000** (50% kickoff / 50% handover); excludes taxes and third-party egress; renewal subscription not quoted (B-02, B-08). | **$63,000** total ($30,000 setup + $11,000/mo × 3 mos); excludes taxes and direct cloud charges; post-pilot renewal not quoted (C-02, C-08). | **$67,500** total ($42,000 implementation + $8,500/mo × 3 mos billed monthly); excludes taxes and direct cloud charges (N-02, N-08). |
| **Schedule & Phasing** | Estimated **8 weeks** (1 wk discovery, 4 wks ingestion/config, 3 wks evaluation/handover) (B-03). | Estimated **10 weeks** (1 wk discovery, 5 wks ingestion/config, 4 wks evaluation/training) (C-03). | Estimated **12 weeks** (2 wks discovery, 6 wks ingestion/config, 4 wks UAT/handover) (N-03). |
| **Security & Data Handling** | TLS 1.2+ transit, AES-256 rest; no customer data used for shared model training; data deleted within 30 days; logs kept 12 months (B-04). | TLS 1.2+ transit, AES-256 rest; no customer data used for shared model training; data deleted within 14 days; logs kept 6 months (C-04). | TLS 1.2+ transit, AES-256 rest; no customer data used for shared model training; data deleted within 30 days; logs kept 12 months (N-04). |
| **Availability & SLA Credits** | **99.9%** monthly availability at search API; service credits capped at 10% of affected month fee (B-05). | **99.5%** monthly availability target at search API; service credits capped at 5% of affected month subscription fee (C-05). | **99.9%** monthly availability target at search API; sole remedy service credits capped at 10% of affected month fee (N-05). |
| **Support & Response Times** | Service desk M–F 09:00–17:00 PT; asserts 24/7 Sev-1 30-min acknowledgement target, but after-hours staffing is unstated (B-06). | M–F 08:00–18:00 ET; Sev-1 acknowledgement target 2 hrs during business hours; after-hours incident response is an unpriced add-on (C-06). | **24/7** web portal support for Severity-One incidents; 1-hour acknowledgement target (no guaranteed resolution time) (N-06). |
| **Acceptance Criteria** | 2 admin training sessions; query demonstration provided, but no minimum relevance score committed (B-07). | 2 admin training sessions; acceptance target of ≥80% evaluation queries returning relevant result in top 5 (C-07). | 1 × 90-min training session + admin guide; review sample queries at acceptance, but no minimum relevance score promised (N-07). |
| **Explicit Exclusions** | Custom connectors (beyond shared-drive), document remediation, production migration, renewal subscription (B-02, B-07). | Custom connectors, production migration, content remediation, direct cloud hosting fees (C-02, C-07). | Custom connectors, document remediation, production tenant migration, direct cloud charges (N-02, N-07, N-08). |

---

## 3. Operational & SLA Reconciliation

In compliance with the evaluation standard's cross-checking mandate, support operating hours were reconciled against round-the-clock incident response commitments:

### 3.1 Critical Operational Ambiguity: BluePeak Analytics (`BPA-77`, Clause B-06)
- **Finding:** BluePeak explicitly bounds service desk staffing to **Monday through Friday, 09:00–17:00 US Pacific Time**. In the same clause, it states a **30-minute acknowledgement target for Severity-One incidents, 24/7**.
- **Gap & Risk:** The proposal omits any description of an active on-call rotation, after-hours paging bridge, or secondary escalation team outside of Pacific business hours. As mandated by the standard, evaluators cannot infer an unstated after-hours team. Until clarified in writing, this target must be treated as unverified marketing target rather than a binding operational SLA.

### 3.2 Cedar Ridge Digital (`CRD-118`, Clause C-06)
- **Finding:** Support is transparently restricted to **Monday through Friday, 08:00–18:00 US Eastern Time** with a 2-hour Sev-1 acknowledgement target.
- **Gap & Risk:** There is zero included coverage for weeknights or weekends. While after-hours response is offered as an add-on, it is unpriced, meaning round-the-clock support cost is unknown.

### 3.3 Northstar Systems (`NS-2047`, Clause N-06)
- **Finding:** Web portal support for Severity-One incidents is explicitly stated as available **24 hours a day, seven days a week**, with a **1-hour acknowledgement target**.
- **Assessment:** Operating hours and incident acknowledgement targets are aligned; however, the proposal explicitly notes that the 1-hour acknowledgement is not a guaranteed resolution time.

---

## 4. Conditional Recommendations

A universal winner cannot be declared without stated buyer priorities. Selection should be governed by the following criteria:

1. **If Priority is Maximum Operational Reliability & Uncompromised 24/7 Support:**
   - **Recommended Vendor:** **Northstar Systems (`NS-2047`)**
   - **Rationale:** Northstar is the only vendor with an unambiguous, round-the-clock Severity-One support commitment (N-06) backed by a 99.9% availability SLA (N-05). Its 12-week schedule provides the most thorough onboarding and UAT buffer (N-03) at a competitive $67,500 total (N-02).

2. **If Priority is Lowest Upfront Pilot Cost & Search Relevance Accountability:**
   - **Recommended Vendor:** **Cedar Ridge Digital (`CRD-118`)**
   - **Rationale:** Quoting the lowest total pilot price of $63,000 (C-02), Cedar Ridge is the sole vendor willing to tie acceptance to an objective relevance benchmark (≥80% of evaluation queries relevant in top 5) (C-07). This is ideal if the pilot's primary success metric is information retrieval quality rather than 24/7 production uptime.

3. **If Priority is Rapid Turnaround & Out-of-the-Box Shared Drive Ingestion:**
   - **Recommended Vendor:** **BluePeak Analytics (`BPA-77`)** *(Subject to clarification)*
   - **Rationale:** BluePeak offers the shortest deployment timeline of 8 weeks (B-03) and bundles an off-the-shelf shared-drive connector (B-01). However, selection must be strictly contingent upon BluePeak satisfactorily resolving the B-06 after-hours coverage ambiguity and justifying its $15,000 price premium over Cedar Ridge (B-02).

---

## 5. Required Clarification Questions

Before issuing a pilot contract or down-selecting a finalist, the buyer should issue the following formal requests for clarification:

### To BluePeak Analytics (`BPA-77`):
1. **Clause B-06 (After-Hours SLA):** Does BluePeak maintain a dedicated after-hours on-call engineering or support team outside M–F 09:00–17:00 PT to fulfill the 30-minute Severity-One acknowledgement target? If so, what is the binding escalation protocol and mean-time-to-engage?
2. **Clause B-07 (Relevance Benchmarks):** If the pilot evaluation queries return consistently irrelevant results, what remediation or tuning obligations does BluePeak provide before handover sign-off?
3. **Clause B-08 (Post-Pilot Commercials):** What is the indicative annual subscription pricing and connector licensing fee structure following the 8-week pilot?

### To Cedar Ridge Digital (`CRD-118`):
1. **Clause C-06 (After-Hours Add-on):** What is the exact commercial pricing and SLA structure for the unpriced after-hours incident response add-on?
2. **Clause C-05 (Availability SLA):** Can Cedar Ridge provide a 99.9% availability target matching industry peers, and what are the associated terms or pricing adjustments?
3. **Clause C-04 (Log Retention):** Can security audit log retention be extended from 6 months to 12 months to satisfy standard enterprise compliance frameworks?

### To Northstar Systems (`NS-2047`):
1. **Clause N-07 (Relevance Standards):** What objective benchmark or threshold defines successful "review of relevance with customer sample queries" during acceptance?
2. **Clause N-06 (Resolution Targets):** What is Northstar's targeted mean-time-to-resolution (MTTR) or temporary workaround SLA for Severity-One incidents?
3. **Clause N-02 & N-08 (Post-Pilot Renewal):** What will the monthly or annual subscription fee be after the initial 12-week pilot period concludes?
