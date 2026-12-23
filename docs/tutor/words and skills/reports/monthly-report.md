# Vendor Proposals Evaluation Report: Private Document Search Pilot

**Prepared by:** Procurement & Vendor Evaluation Team
**Evaluation Standard:** Vendor Proposal Evaluation Skill
**Candidate Proposals Analyzed:**
- BluePeak Analytics (`BPA-77`)
- Cedar Ridge Digital (`CRD-118`)
- Northstar Systems (`NS-2047`)

---

## 1. Executive Summary

This report evaluates three vendor proposals competing for an enterprise Private Document Search Pilot for up to 500 named employees and 100,000 documents across supported formats (PDF, DOCX, and Markdown) in a dedicated or logically isolated US cloud region [B-01, C-01, N-01].

All three vendors meet the baseline technical security criteria (TLS 1.2+ in transit, AES-256 at rest, zero training on customer content) [B-04, C-04, N-04]. However, significant commercial, architectural, operational, and performance differentiation exists:

- **Commercials & Duration:** Cedar Ridge Digital offers the lowest total pilot price at **$63,000** for a 10-week engagement [C-02, C-03]. Northstar Systems quotes **$67,500** for a 12-week engagement [N-02, N-03]. BluePeak Analytics is the most expensive at **$78,000** for an 8-week pilot, but includes a turnkey shared-drive connector in its fixed fee [B-01, B-02, B-03].
- **SLA & Incident Response:** BluePeak and Northstar target **99.9% monthly availability** with a 10% credit cap [B-05, N-05], whereas Cedar Ridge targets **99.5%** with a 5% credit cap [C-05]. However, operational alignment varies widely: BluePeak exhibits a material operational ambiguity by asserting a 24/7 Severity-One acknowledgement without documenting an after-hours on-call structure [B-06]. Cedar Ridge explicitly limits baseline coverage to Eastern Time business hours, relegating after-hours response to an unpriced add-on [C-06]. Northstar commits to 24/7 Severity-One coverage with a 1-hour acknowledgement target [N-06].
- **Relevance & Acceptance:** Only Cedar Ridge provides a measurable relevance acceptance target (≥80% of evaluation questions returning relevant results in the top 5) [C-07]. Neither BluePeak nor Northstar commits to any minimum search relevance benchmark [B-07, N-07].

---

## 2. Detailed Comparison Matrix

The table below compiles and compares all candidate proposals across required dimensions. Every cell contains verified clause citations.

| Evaluation Dimension | BluePeak Analytics (`BPA-77`) | Cedar Ridge Digital (`CRD-118`) | Northstar Systems (`NS-2047`) |
| :--- | :--- | :--- | :--- |
| **Scope** | Dedicated tenant in selected US cloud region; up to 500 named users, 100,000 docs (PDF, DOCX, Markdown); includes 1 standard shared-drive connector [B-01, B-08]. | Logically isolated tenant in selected US cloud region; up to 500 named users, 100,000 docs (PDF, DOCX, Markdown); customer provides test questions [C-01, C-08]. | Dedicated tenant in selected US cloud region; up to 500 named users, 100,000 docs (PDF, DOCX, Markdown); managed document-search service [N-01, N-08]. |
| **Price & Terms** | **$78,000** fixed total (50% at kickoff, 50% at handover); includes hosting and connector; excludes taxes, egress, and post-pilot subscription [B-02, B-08]. | **$63,000** total ($30,000 setup + $11,000/mo for 3 months); excludes taxes and direct customer cloud charges [C-02]. | **$67,500** total ($42,000 implementation + $8,500/mo for 12 weeks / 3 months); excludes taxes and direct customer cloud charges [N-02]. |
| **Schedule** | Estimated **8 weeks**: 1 wk discovery/access, 4 wks config/ingestion, 3 wks evaluation/handover [B-03]. | Estimated **10 weeks**: 1 wk discovery, 5 wks config/ingestion, 4 wks evaluation/training [C-03]. | Estimated **12 weeks**: 2 wks discovery/access, 6 wks ingestion/config, 4 wks UAT/handover [N-03]. |
| **Security & Data Handling** | TLS 1.2+ transit, AES-256 at rest; zero model training; 30-day post-termination data deletion; 12-month audit log retention [B-04]. | TLS 1.2+ transit, AES-256 at rest; zero model training; 14-day post-termination data deletion; 6-month audit log retention [C-04]. | TLS 1.2+ transit, AES-256 at rest; zero model training; 30-day post-termination data deletion; 12-month audit log retention [N-04]. |
| **Availability & Service Credits** | **99.9% monthly availability** target at search API; service credits capped at 10% of affected month's fee [B-05]. | **99.5% monthly availability target** at search API; service credits capped at 5% of affected month's subscription fee [C-05]. | **99.9% monthly availability target** at search API; service credits sole remedy, capped at 10% of affected month's subscription fee [N-05]. |
| **Support & Incident Response** | Service desk: Mon–Fri 09:00–17:00 PT; Sev-1 target: 30-min acknowledgement 24/7 (after-hours staffing unverified) [B-06]. | Mon–Fri 08:00–18:00 ET (excluding holidays); Sev-1 target: 2-hr acknowledgement during support hours; after-hours requires unpriced add-on [C-06]. | 24/7 Sev-1 support via web portal; Sev-1 target: 1-hr acknowledgement (no guaranteed resolution time); business hours unstated [N-06]. |
| **Acceptance Criteria** | 2 admin training sessions; demonstration of agreed queries; **no minimum relevance score** commitment [B-02, B-07]. | 2 admin training sessions; evaluation summary; target of **≥80% of evaluation questions returning relevant result in top 5** [C-07]. | Admin guide + one 90-minute training session; query review; **no minimum relevance score** promise [N-07]. |
| **Exclusions & Limitations** | Custom connectors (other than included shared-drive), document remediation, production migration, renewal pricing [B-02, B-07, B-08]. | Custom connectors, production migration, content remediation, after-hours incident response (unless add-on purchased) [C-06, C-07, C-08]. | Custom connector development, document remediation, production migration [N-07, N-08]. |

---

## 3. Operational SLA Reconciliation

In accordance with the evaluation standard, a cross-check of service-desk operating hours against round-the-clock incident response commitments reveals substantial operational differences and an unconfirmed staffing ambiguity:

### 1. BluePeak Analytics (`BPA-77`)
- **Stated Operating Hours:** Monday through Friday, 09:00–17:00 US Pacific Time [B-06].
- **Claimed 24/7 Target:** 30-minute acknowledgement target for Severity-One incidents, 24/7 [B-06].
- **Operational Reconciliation & Status:** **UNRESOLVED OPERATIONAL AMBIGUITY.** The proposal explicit text acknowledges that it *does not state* whether this round-the-clock acknowledgement target is supported by an active after-hours on-call rotation or if it is restricted to active desk hours [B-06]. Per review standards, we cannot infer the presence of an unstated after-hours team. Until BluePeak provides written confirmation of an active after-hours escalation procedure and on-call engineering roster, this commitment must be treated as unverified.

### 2. Cedar Ridge Digital (`CRD-118`)
- **Stated Operating Hours:** Monday through Friday, 08:00–18:00 US Eastern Time (excluding vendor holidays) [C-06].
- **Claimed 24/7 Target:** None. Severity-One acknowledgement target is 2 hours, strictly during support hours [C-06].
- **Operational Reconciliation & Status:** **OPERATIONALLY RECONCILED (RESTRICTIVE BASELINE).** There is no ambiguity: Cedar Ridge does not offer baseline 24/7 coverage. After-hours incident response is explicitly relegated to an unpriced add-on [C-06]. If the buyer requires round-the-clock incident triage, additional costs and SLA definitions must be negotiated.

### 3. Northstar Systems (`NS-2047`)
- **Stated Operating Hours:** General service-desk business hours for Severity-Two through Four are omitted/unstated [N-06].
- **Claimed 24/7 Target:** Web portal incident submission available 24/7 with a 1-hour acknowledgement target for Severity-One incidents [N-06].
- **Operational Reconciliation & Status:** **PARTIALLY RECONCILED.** Northstar commits to 24/7 intake and a 1-hour acknowledgement for critical Severity-One issues [N-06], but omits operational hours and SLA metrics for standard, non-critical incidents (Sev 2–4). Furthermore, Northstar explicitly clarifies that acknowledgement does not guarantee incident resolution time [N-06].

---

## 4. Conditional Recommendations

Because each vendor holds distinct commercial, operational, and performance advantages, no universal selection is made. Procurement recommendations are mapped strictly to organizational priorities:

### Priority A: If the priority is Search Quality Verification & Objective Acceptance Benchmarks
- **Recommended Vendor:** **Cedar Ridge Digital (`CRD-118`)**
- **Justification:** Cedar Ridge is the **only vendor** committing to an objective, measurable relevance target (≥80% of evaluation queries returning relevant results in the top 5) [C-07]. Both BluePeak and Northstar explicitly decline to commit to any minimum relevance score [B-07, N-07].
- **Trade-off:** Lower availability SLA (99.5% target, 5% credit cap) [C-05] and no baseline after-hours support [C-06].

### Priority B: If the priority is Lowest Upfront Pilot Cost
- **Recommended Vendor:** **Cedar Ridge Digital (`CRD-118`)**
- **Justification:** Cedar Ridge quotes the lowest total pilot cost at **$63,000** ($30,000 setup + $11,000/mo) [C-02], saving $4,500 compared to Northstar ($67,500) [N-02] and $15,000 compared to BluePeak ($78,000) [B-02].
- **Trade-off:** Setup requires direct payment of customer cloud infrastructure costs [C-02] and tenant isolation is logical rather than dedicated [C-01].

### Priority C: If the priority is Turnkey Ingestion & Shortest Pilot Timeline
- **Recommended Vendor:** **BluePeak Analytics (`BPA-77`)**
- **Justification:** BluePeak commits to the fastest turnaround (**8 weeks**) [B-03] and bundles a standard shared-drive connector directly into the fixed pilot scope and price [B-01, B-02]. Cedar Ridge and Northstar exclude connector development [C-07, N-07], requiring customer-built pipelines or change orders [C-08, N-08].
- **Trade-off:** Highest pilot price ($78,000) [B-02] and unverified after-hours support staffing [B-06].

### Priority D: If the priority is Verified 24/7 Incident Coverage with Dedicated Tenancy
- **Recommended Vendor:** **Northstar Systems (`NS-2047`)**
- **Justification:** Northstar provides contractually defined 24/7 portal intake and a 1-hour acknowledgement SLA for Severity-One incidents [N-06], hosted within a dedicated tenant in the customer's chosen US region [N-01], at a higher availability target (99.9%) [N-05] than Cedar Ridge [C-05].
- **Trade-off:** Longest implementation timeline (12 weeks) [N-03], no search relevance benchmark [N-07], and less training (one 90-minute session) [N-07].

---

## 5. Clarification Questions

Before contract award, the procurement team must issue the following targeted clarification questions:

### To BluePeak Analytics (`BPA-77`)
1. **After-Hours Staffing [B-06]:** Does BluePeak maintain an active, on-call engineering rotation outside Monday–Friday 09:00–17:00 PT to support the stated 30-minute Severity-One acknowledgement target, or is the acknowledgement automated/restricted to business hours?
2. **Post-Pilot Commercials [B-02, B-08]:** What is the annual recurring subscription pricing model post-pilot, and will the shared-drive connector incur separate licensing or maintenance fees?
3. **Data Ingress/Egress [B-02]:** What estimated third-party cloud egress charges should the customer anticipate during initial ingestion and evaluation?

### To Cedar Ridge Digital (`CRD-118`)
1. **After-Hours Support Pricing [C-06]:** What is the exact cost and SLA terms (acknowledgement and response targets) for the separate after-hours incident response add-on?
2. **Tenant Isolation Architecture [C-01]:** Can Cedar Ridge provide technical documentation detailing the data isolation, compute boundary, and cryptographic separation mechanisms used for the "logically isolated" tenant model?
3. **Audit Log Retention Extension [C-04]:** Can the security audit log retention period be increased from 6 months to 12 months to match corporate governance standards, and does this incur an additional fee?

### To Northstar Systems (`NS-2047`)
1. **Standard Support Operating Hours [N-06]:** What are the active service-desk operating hours, contact channels, and acknowledgement targets for non-critical incidents (Severity-Two through Severity-Four)?
2. **Schedule Compression [N-03]:** Can the 12-week schedule (specifically the 6-week configuration and ingestion phase) be compressed if the customer pre-stages all source files and IdP credentials before kickoff?
3. **Relevance Validation [N-07]:** If sample queries demonstrate unsatisfactory relevance during acceptance testing, what remediation or tuning obligations does Northstar provide prior to final sign-off?
