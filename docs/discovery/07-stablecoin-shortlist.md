# Stablecoin And Network Shortlist

Status: researched candidates on November 2, 2026. The owner authorized a shortlist of standard stablecoins. No coin/network, deployment, payment address, or contract configuration has been selected or changed.

D-028 explicitly leaves the coin/network pair open while requirements are completed. The recommendation below remains a proposal; it does not authorize a default network change or imply approval of several payment assets.

## Candidates

| Asset and network | Verified support | Proposed role and practical consideration |
| --- | --- | --- |
| Native USDC on Base | Circle lists native USDC on Base. | First candidate to evaluate for recurring purchases/distributions on an EVM network. Base is not yet supported by the app's frontend/backend chain maps; finality, fees, wallet support, and deployment require verification. |
| Native USDC on Ethereum | Circle lists native USDC on Ethereum. | Alternative with fewer network-configuration changes because the app already supports Ethereum/Sepolia. Actual purchase settlement still needs implementation and fee benchmarking. |
| USDT on Ethereum | Tether lists an Ethereum USDt contract and documents nonstandard transfer return behavior. | Additional standard-asset candidate if users need it. Requires token-specific integration tests; do not assume identical ERC-20 return/approval behavior. |
| DAI on Ethereum | Sky documents DAI's ERC-20 interface and 18-decimal denomination. | Alternative to evaluate for later support. Adds a separate token/precision test surface; it is not required to deliver the first single-asset flow. |

Support facts: [Circle contract directory](https://developers.circle.com/stablecoins/usdc-contract-addresses), [Tether integration guidance](https://tether.to/en/supported-protocols/), [Sky DAI documentation](https://developers.skyeco.com/protocol/tokens/dai/).

Sky also documents USDS and conversion between DAI and USDS. They are distinct assets and should not be treated as interchangeable contract addresses. USDS can be evaluated later if needed. [Sky USDS documentation](https://developers.skyeco.com/protocol/tokens/usds/).

## Recommendation To Discuss

Start with one native USDC/network pair and one denomination per offering. Evaluate Base first for the intended recurring payment flow, with Ethereum as the alternative requiring fewer current application-network changes. This is a recommendation based on the product's EVM foundation and repeated payment needs, not a claim that Base is already integrated or that its current fees are lowest. No live fee quote, liquidity comparison, or user on-ramp test was performed.

Base documents variable execution and L1 security fees and distinct stages of finality. Benchmark the actual purchase, refund, and distribution flow before confirming the network; a quick sequencer receipt must not silently replace the project's finalized-proof policy. [Base fees](https://docs.base.org/specifications/transactions/network-fees), [Base finality](https://docs.base.org/specifications/transactions/transaction-finality).

## Repository Fit And Findings

- [Frontend wallet configuration](../../frontend/src/providers/WalletProvider.tsx) and [backend chain catalog](../../backend/app/core/chains.py) currently cover Ethereum mainnet and Sepolia.
- [Hardhat configuration](../../hardhat.config.ts) has Base and Polygon network entries too. Their presence does not establish frontend/backend support or a verified deployment.
- The backend's current Sepolia address labeled USDC differs from Circle's current Ethereum Sepolia listing. Determine whether it is an intentional test asset before relying on it; no address was changed during discovery. This comparison was against the official directory, not an RPC or token-security audit.
- Existing NFT/vault receipt proof does not establish stablecoin purchase or refund proof.

## Proposed Initial Integration Boundary

Choose the exact network, issuer-native token contract, precision, and test equivalent explicitly. Keep target accounting, payment verification, creator release, refunds, and holdings reconciliation in that denomination. Do not select tokens by symbol alone or silently add bridged variants, swaps, or multi-chain settlement.

Tether specifically calls out its Ethereum transfer-return convention and recommends compatible safe-transfer handling. OpenZeppelin documents support for tokens returning no value, but that utility is only one part of proving the intended payment and does not replace settlement verification. [Tether guidance](https://tether.to/en/supported-protocols/), [SafeERC20 documentation](https://docs.openzeppelin.com/contracts/5.x/api/token/erc20).

The owner's stablecoin choice applies to initial purchases. The currency/rail for monthly creator-funded payouts remains separate. Suspension retains amounts owed and holds payouts under D-025; restoration and payment mechanics remain open, along with exact fees, gas responsibility, refund recipients, custody, and funding deadlines.
