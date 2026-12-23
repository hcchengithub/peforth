# Cedar Ridge Digital — Proposal for a Private Document Search Pilot

> **Fictional sample proposal.** This document was created solely as test input for the peforth article example. It is not an actual vendor offer.

**Proposal ID:** CRD-118<br>
**Issued:** 2026-04-05<br>
**Valid through:** 2026-05-20<br>
**Currency:** USD<br>
**Prepared for:** Example Company

## C-01 — Proposed scope

Cedar Ridge proposes a 10-week pilot for up to 500 named employees and 100,000 documents. The service is deployed in a logically isolated tenant in the customer's selected US cloud region. Pilot ingestion supports PDF, DOCX, and Markdown. The customer supplies source files, identity-provider access, and a set of evaluation questions.

## C-02 — Price

The one-time setup fee is **$30,000**. The pilot subscription is **$11,000 per month for three months**. Cedar Ridge's quoted total for the pilot is **$63,000**, excluding applicable taxes and cloud charges billed directly to the customer.

## C-03 — Schedule

Cedar Ridge estimates 10 weeks from kickoff to handover: one week for discovery, five weeks for configuration and ingestion, and four weeks for evaluation and training. The estimate assumes that access to the identity provider and the initial document corpus is available during week one.

## C-04 — Security and data handling

Data in transit is protected with TLS 1.2 or later and data at rest with AES-256 encryption. Customer content is not used to train shared models. Cedar Ridge will delete the pilot tenant's documents and indexes within 14 days after the customer confirms termination in writing. Security audit logs are retained for six months.

## C-05 — Service commitment

The pilot service has a **99.5% monthly availability target**, measured at the search API endpoint. Announced maintenance and failures of customer-managed identity or network services are excluded. If the target is missed, service credits are capped at 5% of the affected month's subscription fee.

## C-06 — Support

Standard support is available Monday through Friday, 08:00–18:00 US Eastern Time, excluding Cedar Ridge holidays. Severity-one incidents submitted during support hours receive an acknowledgement target of two hours. After-hours incident response is available under a separate, unpriced add-on.

## C-07 — Acceptance and limitations

Handover includes two administrator training sessions and an evaluation summary based on the customer's supplied questions. Cedar Ridge proposes a target of at least 80% of evaluation questions receiving a relevant result in the top five; this is an acceptance target to be measured on the agreed evaluation set, not a guarantee for other queries. Custom connectors, production migration, and content remediation are excluded.

## C-08 — Commercial assumptions

The quote assumes no more than 100,000 documents, 500 named users, and one US region. Additional regions, custom connectors, or usage above these limits require a separately priced change order.
