# Research notes

Collected on 2026-12-22 (UTC). Everything below was checked from this
environment with plain HTTPS requests and the public Bittensor RPC; nothing
was paid for, no account was created, and no wallet holding TAO was used.

## 1. The hackathon

Source: https://www.hackquest.io/hackathons/2026-Bittensor-Global-Hackathon
(Overview, Prizes & Judging, Schedule and Resource tabs; the page is server
rendered, so the schedule JSON embedded in it was read as well).

* Host: Federation. Online. Dates 27 Nov 2026 to 19 Jan 2027, all times UTC+8.
* Prize pool $17,000: Build a Subnet $11,000; Developer Tools & Infrastructure
  $3,000 (1st $1,500, 2nd $1,000, five $100 community prizes); Build with
  Bittensor Subnets $3,000 (same split).
* Track 2 (this entry) explicitly lists "Performance evaluation: Benchmark
  latency, accuracy, throughput, and cost across miners and subnets" and
  "Monitoring and analytics: ... subnet health, emissions, rankings".
* Track 2 judging: problem relevance 10%, practical utility 25%, technical
  execution and reliability 25% (including testing, security, error
  handling), originality 10%, developer experience 15%, interoperability and
  extensibility 15%.
* Track 3 bonus for distinct subnets integrated: 2 = +3, 3 = +6, 4 = +8,
  5 or more = +10. "Each integration must be functional, demonstrable, and
  contribute meaningfully ... Superficial, redundant, or purely decorative
  integrations will not qualify. Multiple models or API endpoints from the
  same subnet count as a single integration."
* Submission requirements (all tracks): project name, description and
  track; open source GitHub repo with setup instructions and technical
  documentation; working prototype or PoC; demo video; short pitch deck or
  written go-to-market summary. Testnet NetUID is required for Track 1 only.
* Rules: teams of 1 to 5, one project per participant, rosters lock at the
  deadline. Pre-existing projects must be disclosed; only new work is judged.
  Payouts in USDC on chain within 30 days, subject to KYC and sanctions checks.
* Final deadline: Jan 19 2027 23:59 UTC+8 (schedule JSON close time
  `2027-01-19T15:59:00Z`). Winners announced Jan 23 2027.

### Checkpoints: do they look mandatory?

From the schedule JSON embedded in the page:

| Checkpoint | Window (UTC+8) | What it asks for | Form |
| --- | --- | --- | --- |
| #1 Project Proposal | Dec 1 00:00 to Dec 9 23:59 2026 | name, description, track, proposed solution, technical architecture, Bittensor integration plan, initial roadmap | https://xsxo494365r.typeform.com/to/xCL8Loac |
| #2 Working Prototype | Dec 14 00:00 to Dec 25 23:59 2026 | functional prototype or PoC, initial Bittensor integration, core functionality, repository, documentation | https://xsxo494365r.typeform.com/to/tUCKuQgw |

Both descriptions end with: "Note: All hackathon checkpoints must be
submitted via Typeform before their respective deadlines."

Assessment:

* The wording is "must", so the organisers expect them.
* Nothing on the page attaches a consequence. The "Submission Requirements"
  list and every judging rubric omit the checkpoints, and no rule says that
  missing one disqualifies a project. The Holiday Break entry (Dec 23 to
  Jan 3) says "No mandatory sessions or deliverables are required during
  this period", which implies that some deliverables outside it are
  mandatory.
* Conclusion: **they look mandatory in intent but not enforced by any stated
  rule.** Checkpoint #1 (Dec 9) has been missed. **Checkpoint #2 is still
  open until Dec 25 2026 23:59 UTC+8** at the time of writing, so the owner
  should submit it now. Ask the organisers how the missed #1 is treated
  (question drafted in OWNER-TODO.md).

## 2. How a non-TAO holder can query subnets

Official docs: https://docs.learnbittensor.org/ now redirects to
https://bittensor.com/docs (SDK 11 and `btcli`). Pages used:

* https://bittensor.com/docs/query : "Reads are free, unsigned, and safe to
  call at any time." The metagraph needs no wallet.
* https://bittensor.com/docs/concepts/network : endpoints. Mainnet `finney`
  is `wss://entrypoint-finney.opentensor.ai:443`, public lite
  `wss://lite.chain.opentensor.ai:443`, public archive
  `wss://archive.chain.opentensor.ai:443`.
* https://bittensor.com/docs/guides/running-a-node : "Public endpoints are
  rate-limited (roughly 1 request per second per IP) and shared with
  everyone else." Lite nodes keep roughly the last 300 blocks.
* https://bittensor.com/docs/guides/signed-requests : miners and validators
  talk over plain HTTP, the chain only stores the endpoint. Requests are
  signed with a hotkey (btauth/1, `bt.http_auth.sign`). "Authentication says
  *who*; whether they may call you is your policy." The example allowlist
  requires a validator permit and 1000 TAO of stake, which is the usual
  miner policy. **Calling miners directly is therefore not a realistic path
  for a non-validator**, and doing so unasked would also be impolite to
  miners. This harness does not do it.
* https://bittensor.com/docs/guides/services : subnet owners and validators
  publish a *services document* on chain (`btcli service list`). Each
  operation is marked open (`security: []`, "needs no wallet"), optional, or
  hotkey. Paid operations are billed in *gamma*, spent from a hotkey
  (`btcli gamma spend`). Gamma is subnet-denominated value, so every paid
  call ultimately costs TAO.

The HTTP JSON-RPC interface of the public nodes also works without a
websocket: `POST https://entrypoint-finney.opentensor.ai` with
`{"method":"system_chain"}` returns `"Bittensor"`, and `rpc_methods` lists
`subnetInfo_getMetagraph`, `subnetInfo_getAllDynamicInfo` and similar
runtime APIs.

## 3. Which subnets are reachable without paying

`btcli service list --all --json` (SDK 11.3.16, block about 9,778,700)
returned 33 published services, 27 of them usable by `btcli`. For every
usable one, `btcli service show --netuid N --json` was read and the
operations marked `open` or `optional` were listed. Summary:

| NetUID | Service | Real work available without paying? | Open operations (examples) |
| --- | --- | --- | --- |
| 19 | blockmachine (RPC) | **Yes.** "Unsigned POST / calls without an API key are served on the free tier": JSON-RPC for Bittensor, Ethereum, Base and more, limited to the most recent 10,000 blocks, 10,000 request units per month, 1,000 per minute | `json-rpc-request` (optional auth) |
| 64 | Chutes (LLM inference) | No: chat needs btauth with gamma, or an API key (`401 Missing or invalid auth header`) | model catalog with USD prices (`/v1/models`, `/gamma/models`), miner stats, utilisation |
| 23 | Trishool (TEE inference) | No: chat needs btauth with gamma | `list-models` with prices |
| 28 | SayGM (inference gateway) | No: chat needs btauth | `list-models`, `retrieve-model` |
| 53 | engy (inference) | No: btauth or an `sk-engy-` key from the engy console | `list-models` with prices |
| 91 | Ephemeris (time-series forecasting) | No | `list-models` with health, skill metrics and prices |
| 22 | Desearch (search) | No | `network/stats` |
| 4 | Targon | No; `api.targon.com/v1` answers `410 Gone` | (service document needs a signed fetch) |
| 51, 24, 75, 85, 117, 116, ... | compute, sandboxes, storage, video | No | pricing, catalogs, health checks |

Other APIs checked: Taostats retired its old public API (`410`, new API
needs a key); Gradients (`api.gradients.io`) and Ridges answer "Service
Suspended"; `api.nineteen.ai` is blocked (403).

**Result: only one subnet (SN19) does real work for free. No subnet offers
free inference.** That is fewer than three, so per the brief the harness
falls back to a metagraph-based mode, and the README says so at the top.

What the harness still measures live, without paying:

1. **`bittensor-rpc` suite:** the same JSON-RPC task set sent to SN19's three
   gateways (dynamic, EU, US East) and to the three public Opentensor nodes
   (entrypoint, lite, archive) as a non-subnet baseline. Ground truth is
   fixed (genesis hash, block 5,000,000 hash agreed by all three Opentensor
   nodes, chain id `0x3c4`) or by majority consensus (runtime spec version).
2. **`service-catalog` suite:** availability, latency and contract
   conformance of the open catalog endpoints of SN64, SN23, SN28, SN53,
   SN91 and SN22, plus the USD prices they publish.
3. **Metagraph:** emissions, validator and miner counts and the incentive
   distribution, read from the chain for any netuid.

The `chat` suite (same prompts to SN64, SN23, SN28 and SN53) is implemented
and runs as soon as the owner supplies an API key or a gamma-funded hotkey.
It was **not** run for the committed sample report.

## 4. Build with Bittensor Subnets eligibility

Seven distinct subnets are queried live (19, 22, 23, 28, 53, 64, 91), but
only SN19 is used for its actual commodity. Catalog reads are the kind of
"purely decorative" integration the Track 3 rubric excludes, so this entry
should **not** claim the 5-subnet bonus on the free data alone. With
credentials, the chat suite plus SN19 gives five functional integrations
(19, 23, 28, 53, 64); see the README section on Track 3.

## 5. Links

* Hackathon: https://www.hackquest.io/hackathons/2026-Bittensor-Global-Hackathon
* Docs home: https://bittensor.com/docs
* Reads: https://bittensor.com/docs/query
* Networks: https://bittensor.com/docs/concepts/network
* Rate limits: https://bittensor.com/docs/guides/running-a-node
* Signed requests: https://bittensor.com/docs/guides/signed-requests
* Services and gamma: https://bittensor.com/docs/guides/services
* SN19 agent reference: https://blockmachine.io/llms.txt , pricing https://blockmachine.io/pricing.json
* Chutes services document: https://api.chutes.ai/gamma/services.json
* Trishool services document: https://api.trishool.ai/gamma/services.json
* engy OpenAPI: https://api.engy.ai/openapi.json
* Desearch OpenAPI: https://api.desearch.ai/openapi.json
* Ephemeris services document: https://api.cascade.industries/services.json
