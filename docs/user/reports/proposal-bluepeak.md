# BluePeak Analytics — Proposal for a Private Document Search Pilot

> **Fictional sample proposal.** This document was created solely as test input for the peforth article example. It is not an actual vendor offer.

**Proposal ID:** BPA-77<br>
**Issued:** 2026-04-07<br>
**Valid through:** 2026-05-22<br>
**Currency:** USD<br>
**Prepared for:** Example Company

## B-01 — Proposed scope

BluePeak proposes an 8-week pilot for up to 500 named employees and 100,000 documents, hosted in a dedicated tenant in the customer's selected US cloud region. Supported pilot formats are PDF, DOCX, and Markdown. The customer provides source files and identity-provider access. BluePeak includes one standard connector to the customer's existing shared drive.

## B-02 — Price

The fixed pilot price is **$78,000**, payable 50% at kickoff and 50% at handover. The price includes hosting for the 8-week pilot, the standard shared-drive connector, and two administrator training sessions. Applicable taxes and any third-party cloud egress charges are excluded. A renewal subscription is not included in the pilot price.

## B-03 — Schedule

BluePeak estimates eight weeks from kickoff: one week for discovery and access, four weeks for configuration and ingestion, and three weeks for evaluation and handover. The estimate assumes timely access to the shared drive and a customer decision-maker for weekly review meetings.

## B-04 — Security and data handling

Data in transit is protected using TLS 1.2 or later; stored documents and indexes use AES-256 encryption. Customer content is not used to train shared models. BluePeak deletes pilot documents and indexes within 30 days after written termination confirmation. Security audit logs are retained for 12 months.

## B-05 — Service commitment

The service commitment is stated as **99.9% monthly availability** at the search API endpoint, excluding announced maintenance and customer-managed identity or network outages. The service-credit schedule caps credits at 10% of the affected month's fee.

## B-06 — Support

**Availability:** BluePeak's service desk is staffed Monday through Friday, 09:00–17:00 US Pacific Time.<br>
**Severity-one response:** The service commitment table specifies a 30-minute acknowledgement target for severity-one incidents, 24 hours a day, seven days a week.

The proposal does not state whether the 24/7 severity-one acknowledgement target is supported by an on-call team outside the service desk's stated staffing hours, or whether the target applies only during those hours. Written clarification is required before this term is treated as a confirmed commitment.

## B-07 — Acceptance and limitations

The handover includes two administrator training sessions. BluePeak will demonstrate the agreed evaluation queries, but does not commit to a minimum relevance score. Custom connectors other than the included shared-drive connector, document remediation, and production migration are excluded.

## B-08 — Commercial assumptions

The fixed price assumes one US region, no more than 100,000 documents, 500 named users, and use of the included standard shared-drive connector. Any extra connectors or volume above these limits requires a written change order. The proposal does not quote the price of a post-pilot subscription.
