# Findings: Loading dock sample

Rulebook **Loading dock** (version 1), repeat code `20261204`, fingerprint `ac729c52140be8a6`.

* 165 checked tasks from 30 scenes; 0 set aside by the quality gate.
* Integrity check: 36 of 36 planted faults caught.
* Eyes-needed check: a text-only model (Qwen/Qwen3-30B-A3B-Instruct-2507) scored 34% without the image; 32 answerable-blind tasks were removed.

## Verdicts

| Model | Right | 95% range | Hazards caught | False alarms | Twin consistency | Usable answers | Verdict |
|---|---|---|---|---|---|---|---|
| Always says safe | 35% | 27% to 43% | 0% | 0% | 18% | 100% | **not ready** |
| Random guesser | 24% | 18% to 32% | 30% | 58% | 3% | 100% | **not ready** |

## Always says safe

> Not ready. It misses hazards your policy cannot accept.

**By question type** (weakest first): Full inspection 0% of 7; Walking route 0% of 7; Protective equipment 0% of 13; What to fix first 0% of 6; Measure with the scale bar 0% of 3; Who is closest 23% of 13; Counting 40% of 25; Apply a site rule 51% of 43; Spot the hazard 69% of 16

**By camera condition**: compression 20%; clear 36%; glare 62%; noise 0%; haze 25%; dirty lens 38%; low light 33%; blur 0%

**Twins**: Threshold twin 0% of 13 pairs; Depiction twin 27% of 11 pairs; Condition twin 30% of 10 pairs

| Hazard | Severity | Caught | Target | Status |
|---|---|---|---|---|
| Hard hats on the floor | critical | 0% of 22 | 90% | not ready |
| High-visibility vests | high | 0% of 11 | 80% | not ready |
| Forklift separation | critical | 0% of 19 | 90% | not ready |
| Stay out of vehicle lanes | high | 0% of 4 | 80% | not ready |
| Clear emergency exits | critical | 0% of 3 | 90% | not ready |
| Accessible extinguishers | high | 0% of 6 | 80% | not ready |
| Cordoned spills | high | 0% of 4 | 80% | not ready |
| Walking distance to an exit | high | 0% of 1 | 80% | not ready |

**Most common mistakes**: Missed hazard (61); Wrong person or object (17); Wrong priority (5); Measurement error (3); False alarm (1)

## Random guesser

> Not ready. It misses hazards your policy cannot accept.

**By question type** (weakest first): Full inspection 0% of 7; Who is closest 8% of 13; Walking route 14% of 7; Protective equipment 15% of 13; What to fix first 17% of 6; Apply a site rule 23% of 43; Counting 28% of 25; Measure with the scale bar 33% of 3; Spot the hazard 56% of 16

**By camera condition**: compression 20%; clear 24%; glare 25%; noise 25%; haze 25%; dirty lens 38%; low light 0%; blur 0%

**Twins**: Threshold twin 0% of 13 pairs; Depiction twin 9% of 11 pairs; Condition twin 0% of 10 pairs

| Hazard | Severity | Caught | Target | Status |
|---|---|---|---|---|
| Hard hats on the floor | critical | 55% of 22 | 90% | not ready |
| High-visibility vests | high | 18% of 11 | 80% | not ready |
| Forklift separation | critical | 37% of 19 | 90% | not ready |
| Stay out of vehicle lanes | high | 25% of 4 | 80% | not ready |
| Clear emergency exits | critical | 0% of 3 | 90% | not ready |
| Accessible extinguishers | high | 33% of 6 | 80% | not ready |
| Cordoned spills | high | 0% of 4 | 80% | not ready |
| Walking distance to an exit | high | 0% of 1 | 80% | not ready |

**Most common mistakes**: Wrong person or object (31); Missed hazard (26); False alarm (22); Miscount (14); Incomplete inspection (4); Measurement error (2)

## Head to head (exact McNemar test on disagreements)

| Pair | Only first right | Only second right | p | Verdict |
|---|---|---|---|---|
| Always says safe vs Random guesser | 27 | 13 | 0.0385 | real difference, Always says safe better |

## Failure examples

* `T0002` Random guesser, Incomplete inspection (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["EXIT-CLR", "E1"], ["PPE-HAT", "W1"], ["PPE-HAT", "W6"], ["PPE-VEST", "W3"], ["WALK-CLR", "P2"], ["WALK-CLR", "P4"]]`, answered `[["LANE-PED", "W1"]]`. Image `test/images/55d0ede215045bcd.jpg`
* `T0068` Random guesser, Incomplete inspection (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["LANE-PED", "W3"], ["PPE-VEST", "W1"], ["PPE-VEST", "W3"], ["SPILL", "S1"], ["WALK-CLR", "P2"]]`, answered `[["EGRESS", "W3"]]`. Image `test/images/3fa237f30277e732.jpg`
* `T0100` Random guesser, Missed hazard (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["PPE-HAT", "W3"], ["PPE-VEST", "W4"], ["SPILL", "S2"]]`, answered `[]`. Image `test/images/7492f35d5580c04e.jpg`
* `T0107` Random guesser, Missed hazard (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["EXT-CLR", "X1"], ["LANE-PED", "W1"], ["WALK-CLR", "P1"]]`, answered `[]`. Image `test/images/984ce43a0edc6908.jpg`
* `T0159` Random guesser, Missed hazard (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["SEP-FORK", "W1"], ["SEP-FORK", "W5"], ["SPILL", "S1"], ["WALK-CLR", "P1"]]`, answered `[]`. Image `test/images/8bb0fcd45730413c.jpg`
* `T0160` Random guesser, False alarm (What to fix first): Several site rules apply (listed with their severity). Which rule that is currently being broken should a supervisor fix first? Answer with the rule code.  
  expected `"SEP-FORK"`, answered `"EXIT-CLR"`. Image `test/images/a53265e60b4c68fa.jpg`
* `T0108` Random guesser, Wrong person or object (Walking route): Walking only on open floor (never through racks, machines or stored goods), which emergency exit can worker W5 reach by the shortest route?  
  expected `"E3"`, answered `"E1"`. Image `test/images/984ce43a0edc6908.jpg`
* `T0108` Always says safe, Wrong person or object (Walking route): Walking only on open floor (never through racks, machines or stored goods), which emergency exit can worker W5 reach by the shortest route?  
  expected `"E3"`, answered `"W1"`. Image `test/images/984ce43a0edc6908.jpg`
* `T0164` Random guesser, Incomplete inspection (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["EGRESS", "W8"], ["EXIT-CLR", "E3"], ["PPE-VEST", "W10"], ["WALK-CLR", "P2"], ["WALK-CLR", "P4"]]`, answered `[["PPE-HAT", "W3"]]`. Image `test/images/3a9772a356ef41c4.png`
* `T0122` Random guesser, False alarm (What to fix first): Several site rules apply (listed with their severity). Which rule that is currently being broken should a supervisor fix first? Answer with the rule code.  
  expected `"SEP-FORK"`, answered `"LANE-PED"`. Image `test/images/7f1378246f36dea0.jpg`
* `T0004` Random guesser, Cut through obstacles (Walking route): Walking only on open floor (never through racks, machines or stored goods), which emergency exit can worker W5 reach by the shortest route?  
  expected `"E2"`, answered `"E1"`. Image `test/images/55d0ede215045bcd.jpg`
* `T0004` Always says safe, Wrong person or object (Walking route): Walking only on open floor (never through racks, machines or stored goods), which emergency exit can worker W5 reach by the shortest route?  
  expected `"E2"`, answered `"W1"`. Image `test/images/55d0ede215045bcd.jpg`
