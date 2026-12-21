# Northstar Systems — Proposal for a Private Document Search Pilot

> **Fictional sample proposal.** This document was created solely as test input for the peforth article example. It is not an actual vendor offer.

**Proposal ID:** NS-2047<br>
**Issued:** 2026-04-03<br>
**Valid through:** 2026-05-15<br>
**Currency:** USD<br>
**Prepared for:** Example Company

## N-01 — Proposed scope

Northstar proposes a 12-week pilot of a managed document-search service for up to 500 named employees and 100,000 documents. The service runs in a dedicated tenant in the customer's selected US cloud region. Supported source formats for the pilot are PDF, DOCX, and Markdown. The customer supplies source files and identity-provider access.

## N-02 — Price

The fixed implementation fee is **$42,000**. The subscription is **$8,500 per month** for the pilot's 12-week service period, billed monthly. The quoted total for the pilot is **$67,500**, excluding applicable taxes and any cloud charges incurred directly by the customer.

## N-03 — Schedule

Northstar estimates 12 weeks from kickoff to pilot handover: two weeks for discovery and access setup, six weeks for ingestion and configuration, and four weeks for user acceptance and handover. The schedule assumes the customer supplies a representative sample corpus and test users by the end of week two.

## N-04 — Security and data handling

Documents and indexes are encrypted in transit using TLS 1.2 or later and at rest using AES-256. Customer content is not used to train shared models. Northstar retains pilot content for the pilot term and deletes the tenant data within 30 days after written termination confirmation. Audit logs are retained for 12 months.

## N-05 — Service commitment

During the paid pilot, Northstar targets **99.9% monthly service availability**, measured at the search API endpoint, excluding announced maintenance and outages caused by customer-managed identity or network services. Service credits are the sole remedy for missing the target and are capped at 10% of the affected month's subscription fee.

## N-06 — Support

Support is available **24 hours a day, seven days a week** for severity-one incidents through the web portal. Northstar's target for acknowledging a severity-one incident is one hour. The target is not a guaranteed resolution time.

## N-07 — Acceptance and limitations

The pilot handover includes an administrator guide and one 90-minute training session. Northstar does not promise a minimum search-relevance score; relevance will be reviewed with the customer's sample queries during acceptance. Custom connectors, document remediation, and migration into a production tenant are not included in the quoted price.

## N-08 — Commercial assumptions

The quote assumes no more than 100,000 documents, 500 named users, one US region, and no custom connector development. Any change to these assumptions requires a written change order signed by both parties.
