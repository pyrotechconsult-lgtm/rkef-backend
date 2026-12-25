---
title: "Closed-loop control engineering specification"
subtitle: "Requirements for a possible later plant project. Not part of RKEF-TWIN 1.1.0"
author: "Extractmet Private Limited"
date: "Draft A, December 2026"
---

# 1. Status of this document

RKEF-TWIN cannot write to equipment, and nothing in its test results permits that. This document lists what a separate plant project would have to deliver before any set-point is written automatically. The plant owner decides whether to start it.

# 2. Entry conditions

All of these must be signed before design starts:

1. Offline identification on plant data is accepted (gate 2).
2. The shadow trial is complete, with agreed data uptime, forecast error and abstention rate (gate 3).
3. The supervised advisory trial is complete, with a review of every rejected move and near miss (gate 4).
4. Management of change is opened, with owners from process, controls, production, safety and cybersecurity.

# 3. Scope

| In scope for design | Permanently out of scope |
|---|---|
| Bounded bias to kiln fuel set-point | Burner management and flame safety |
| Bounded bias to furnace power set-point | Electrode regulator and slip control |
| Later: bias to ore feed and reductant ratio | Interlocks, trips and safety instrumented functions |
| | Taphole, cooling water and draught protection |

# 4. Architecture

- The optimiser runs on plant premises, inside the approved network zone. No cloud service is in the loop.
- It writes only to a request register in the DCS. DCS logic, owned by the controls team, decides whether to accept the request.
- The DCS holds its own copy of every limit, step size and rate. It does not trust limits sent by the optimiser.
- The operator can take over with one action that needs no network.

# 5. Independent permissives in the DCS

A request is accepted only while every item is true:

- operator has enabled supervisory mode for that loop;
- heartbeat received within the agreed time;
- critical measurements are good and fresh;
- request is within local position, step and rate limits;
- no trip, tapping restriction, cooling alarm or gas alarm is active;
- the software, model and limit versions match the approved set.

# 6. Behaviour on failure

| Failure | Required response |
|---|---|
| Heartbeat lost | Hold the last accepted set-point, then return to operator control without a bump |
| Bad or old measurement | Stop new requests, tell the operator which signal |
| Solver late or infeasible | No request |
| Limit version mismatch | Reject and raise an engineering alarm |
| Network loss | Local control continues unchanged |
| Repeated rejected requests | Disable supervisory mode until reviewed |

# 7. Verification before commissioning

1. Hazard analysis covering at least the items in the technical reference, section 18.
2. Factory test against a simulator, with every failure in section 6 injected.
3. Hardware-in-the-loop test with the real DCS logic.
4. Failover and restart tests, and restoration from backup.
5. Site test with outputs disconnected, then with one loop at reduced limits and an engineer present.
6. Cybersecurity assessment and access review.

# 8. Change and rollback

Every change to code, model or limits needs a new version, a test record and approval. The previous approved set stays installed and can be restored by the controls engineer on shift.

# 9. Values the site must supply

Heartbeat time, data age limits, position and rate limits, enable authority, alarm priorities, acceptance criteria and trial length. They are left blank here on purpose. The synthetic limits in RKEF-TWIN must not be copied.

| Sign-off | Name | Date |
|---|---|---|
| Process | | |
| Controls | | |
| Production | | |
| Safety | | |
| Cybersecurity | | |
