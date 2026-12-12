# TheBlueMaroon Project Blueprint

Status: long-term direction agreed; visualization approach and detailed product charter remain proposed. This brief does not establish production readiness.

## What The Blueprint Must Help Us Decide

The blueprint should connect the intended user outcome to the capabilities, systems, data, and operating responsibilities needed to deliver it. Someone should be able to follow an action from the user's intent through authorization, external processing, durable evidence, and the result shown to the user.

It should answer:

- Who uses the product, and what result does each person need?
- What is the complete journey, including waiting, failure, recovery, and exit?
- Which capabilities belong in the first complete release, and which come later?
- Which system owns each decision and each authoritative record?
- What already exists, what has been verified, and what remains a proposal?
- What dependencies and unresolved decisions determine the next work?

The initial audience is the project owner and the people building and operating the system. A shorter stakeholder overview can be derived once the scope is agreed.

## Agreed Direction And Open Scope

On November 2, 2026, the project owner selected a broader exchange as the long-term destination, with the current application as its first stage.

The current re-entry guide describes that starting application as a Web3 commerce MVP with authentication, wallet linking, NFT minting, fractional vaults, holdings, KYC, and marketplace work. The older Exchange_Stack document supplies historical ideas for the wider exchange. Adoption of the direction does not adopt every vendor, architecture, regulatory assumption, or feature in that older document.

Working product direction: develop TheBlueMaroon toward a broader exchange, beginning with an application for NFT creation, fractional vaults, holdings, verified identity, and wallet ownership. Use the first stage to establish reliable asset and transaction lifecycles and the operating foundations needed for later expansion. Detailed release acceptance criteria remain open.

Discovery has refined the initial product: creators with semi-established audiences offer revenue rights associated with one specified video or other content item to obtain upfront funding and growth. Creators choose share and duration within platform limits. Revenue can come from all sources and reaches the creator first; payouts use profit after agreed expenses. Expense categories/caps are disclosed before purchase, actual expenses require evidence, and each month stands alone without loss carryforward. Creators report monthly and fund distribution through TheBlueMaroon. The first release is intended to complete a creator-to-buyer journey through fractionalization, acquisition, and holdings. Exact economic/expense limits, attribution, deadlines, payment implementation, and release boundaries remain open. The [discovery record](discovery/README.md) tracks confirmed decisions, terms, and pending questions; the first journey, existing foundation map, and revenue flow are linked there.

The selected launch direction is planned content and stablecoin-funded initial purchases. Creator funding is released after target success; missed-target payments are returned. Buyers bear post-funding publication risk. The primary system must stand alone before buyer-to-buyer resale. All revenue-token transfers, including gifts and own-wallet moves, must use TheBlueMaroon; the earlier unrestricted-transfer interpretation is superseded. Rights follow tokens subject to recipient wallet verification, KYC, and account authorization. Suspension holds payouts while retaining amounts owed until eligibility is restored. See [release gates](discovery/04-release-gates.md), [funding](discovery/05-funding-lifecycle.md), [eligibility/transfers](discovery/06-eligibility-and-transfers.md), and the proposed [stablecoin shortlist](discovery/07-stablecoin-shortlist.md). Controlled recovery, restoration procedure, final coin/network, and settlement implementation remain open.

Frame the diagrams using three planning horizons. The standalone primary milestone, subsequent gated resale, and broader exchange destination are agreed directions. Milestone labels and detailed acceptance criteria remain proposals.

| Horizon | Purpose | Design treatment |
| --- | --- | --- |
| Stage 1A: standalone primary system | Establish planned-content offerings, stablecoin initial purchases, and holdings using the current application as the foundation. | Verify existing capabilities, define missing behavior and lifecycle coverage, and agree acceptance evidence independent of resale. |
| Stage 1B: gated resale | Add buyer-to-buyer resale after the standalone primary milestone. | Resolve trading, transfer permissions, custody/settlement, entitlement cutoffs, and operating responsibilities before enabling the gate. |
| Long-term destination: broader exchange | Expand into the agreed wider exchange vision. | Show capability areas and dependencies at a high level. Keep exact instruments, participants, jurisdictions, business permissions, partners, and implementation choices open. |

The overview should show the destination and these boundaries together. Detailed current-state diagrams should describe only evidenced behavior, while future views identify proposed capabilities and open decisions explicitly.

Before populating the target diagrams, agree on a short product charter covering:

1. The primary users and the problem each needs solved.
2. The assets and ownership rights the product represents.
3. The first complete journey that defines a successful release.
4. The intended custody, funding, trading, settlement, and exit model.
5. The capabilities this release establishes for the agreed wider exchange destination.
6. Explicit exclusions and the evidence required to call the release complete.

Eligibility, jurisdiction, and business permissions should be recorded as decisions requiring the appropriate owner. A verification provider's result alone does not establish the product's business or legal scope.

## A Small Set Of Linked Views

Current focus: the [internal rulebook](discovery/12-internal-rules.md) and a working application. The owner deferred detailed regulatory-limit discovery until after the app works. Internal policy, numerical bounds, accepted terms, auth/KYC, entity authority, financial correctness, and release sequencing remain active design work; later operating-launch planning remains separate.

The [target overview](discovery/00-overview.md) connects the discovery views. The U.S.-only pilot admits individual buyers and individual/business creators under precise eligibility rules still to define. Creators receive one-time manual approval; later offerings publish after automated checks. Offering pages are public, while buying requires sign-in, verified wallet, KYC, and launch eligibility. Creators choose sale options, targets, and deadlines within platform limits. Fees apply to transactions, initial funding, and monthly distributions and are configurable by action; rates/bases/payers remain open. The standalone system includes working monthly reporting and distributions before resale. See [access](discovery/09-access-and-review.md), [fees](discovery/10-fees-and-settlement.md), and [creator entities](discovery/11-participants-and-creator-entities.md). Policy details, U.S. legal/operating structure, settlement, and acceptance remain open; the coin/network pair is deliberately deferred.

Begin with the product journey and the system context. Add focused diagrams where they answer a specific question. There is no requirement to draw every system at every level.

| View | Question it answers | Proposed notation | Information to include when scope is agreed |
| --- | --- | --- | --- |
| Product journey | What can each person accomplish from arrival to completion or exit? | Flowchart with actor lanes | User goals, entry points, capability gates, outcomes, waiting and recovery. Separate creator, holder/trader, and operator journeys where relevant. |
| System context and application structure | What is inside TheBlueMaroon, what is external, and who owns each responsibility? | C4-style context overview, followed by an application/service view if needed | Browser, application API, administration, identity provider, KYC provider, wallet, chain access, contracts, storage, and supporting services. Actual dependencies must be checked before inclusion. |
| Identity and eligibility | How does a person gain, retain, or lose permission to act? | Separate sequence diagrams and a small capability matrix | Sign-in, session restoration and expiry, wallet proof/linking, verification submission, provider callbacks, application approval, revocation, and account switching. |
| Asset and transaction lifecycle | When is an action merely requested, pending, proven, or complete? | State diagrams, with sequences for complicated interactions | Minting, fractional vault creation, orders/fills and settlement if adopted, cancellation/replacement, recovery, and exit. Label asset movement, payment movement, and application bookkeeping distinctly. |
| Data ownership and movement | Where does each kind of data originate, persist, and become authoritative? | Data-flow map; a compact domain/relationship diagram later | Identity/profile, wallet proofs, verification results, asset metadata, chain evidence, markets/orders, balances or holdings, and audit records. Include privacy boundaries, retention ownership, derived caches, and reconciliation. |
| Operations and recovery | How is the service released, observed, paused, and repaired? | Operational flow; deployment view when hosting is decided | Environment boundaries, secrets ownership, migrations, rollout gates, monitoring, incident controls, backups, operator decisions, and recovery evidence. |
| Delivery map | How does the current system become the agreed target? | Capability/dependency map with a status table | Current evidence, release boundaries, prerequisites, outstanding decisions, acceptance criteria, and responsible owner. |

Detailed database schemas, endpoint inventories, and infrastructure configuration can be linked from these views after the domain boundaries are clear.

## Visual Rules

- Keep one question and one level of detail per diagram. Aim for an overview readable in about a minute; split diagrams when labels or crossing edges obscure the story.
- Use consistent actor and system names across all views. Connect a plain-language capability to its implementation name where useful.
- Label arrows with the action or information transferred. Distinguish requests, asynchronous events, stored data, and asset/payment movement with an explicit legend.
- Show trust boundaries: user device, application, third-party services, and blockchain. Do not assume all traffic passes through the backend.
- Use lanes when responsibility changes. Use sequences for ordering and state diagrams for allowed transitions.
- Show failure, expiry, cancellation, pending outcomes, revocation, and recovery where they change user rights or durable state. Do not use a single generic error node for materially different outcomes.
- Keep architectural meaning separate from delivery status. Dashed lines must not mean both asynchronous communication and future work in one diagram.
- Use a restrained, consistent palette and readable text labels. Status must remain understandable without color.
- Give each diagram a title, scope, legend, and related decisions. Link current-state claims to source or verification evidence with a verification date.

## Current State And Target State

Use separate current and target views when the differences affect ownership or behavior. In a capability table, track these dimensions separately:

| Dimension | Suggested labels |
| --- | --- |
| Decision | Agreed, proposed, open |
| Implementation | Absent, partial, implemented |
| Verification | Source checked, synthetic/local checked, external integration checked, end-to-end checked |
| Rollout | Disabled, test environment, deployed, operationally verified |

A locally tested component must not appear production-ready merely because its code exists. A mock screen must not imply a functioning marketplace. A provider approval must not imply application authorization. A wallet connection must not imply account ownership proof. A submitted transaction must not imply finalized settlement.

Track detailed acceptance evidence outside the drawing so the drawing remains readable. Link each missing capability to a decision or backlog item. Keep temporary task progress in AGENT_TODO.md.

## Suggested Working Order

1. Agree on the product charter and the first complete release journey.
2. Sketch the user journey and system context together; mark unknowns explicitly.
3. Define domain terms and capability gates so the same words have the same meaning everywhere.
4. Walk representative scenarios through identity, verification, assets, transactions, and recovery. Define expected states and the evidence for each transition.
5. Map data authority, external dependencies, and operating responsibilities to those scenarios.
6. Compare the target against current source and verification evidence.
7. Turn the gaps into a dependency-ordered roadmap with release acceptance criteria.

Start with one coherent path through the product and its necessary recovery branches. Expand the wider system as the product scope requires it.

## Format And Maintenance

Use Markdown with Mermaid flowcharts, sequence diagrams, and state diagrams for the initial working set. Apply C4 concepts to structural views without depending on specialized C4 syntax. Keep editable diagram text in the repository alongside its decisions and evidence. Generate shareable images from that source when needed.

Use a short index for navigation, separate pages for detailed views, and concise decision records for choices that change responsibilities, trust, or business behavior. Review affected views when those choices change.

## Sources And Starting Evidence

Current repository starting points:

- [Practical project overview](../USER_README.md)
- [Earlier exchange planning](../project-planning/Exchange_Stack.md), treated as historical input to the agreed broader direction; individual proposals remain subject to design decisions.
- [Creator and wallet readiness design](superpowers/specs/2026-06-07-kyc-wallet-creator-readiness-design.md), historical design to compare against current source.
- [Owned-asset picker design](superpowers/specs/2026-06-07-owned-asset-fractionalization-picker-design.md), historical design with explicitly limited market scope.
- [Chain finality and recovery](chain-finality.md)
- [Didit configuration and policy](didit-v3.md)
- [Database structure review](superpowers/plans/2026-10-31-database-structure-review.md), point-in-time evidence with subsequent disposition decisions tracked separately.

Diagramming references:

- [C4 diagram levels](https://c4model.com/diagrams)
- [C4 dynamic diagrams](https://c4model.com/diagrams/dynamic)
- [Mermaid overview and supported diagram types](https://mermaid.js.org/intro/)

This brief defines how to develop the blueprint. It intentionally leaves the product charter and detailed target flows for alignment.
