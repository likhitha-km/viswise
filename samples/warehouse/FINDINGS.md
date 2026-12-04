# Findings: Warehouse standard sample

Rulebook **Warehouse standard** (version 1), repeat code `20261203`, fingerprint `71592b5f21989a47`.

* 173 checked tasks from 30 scenes; 0 set aside by the quality gate.
* Integrity check: 36 of 36 planted faults caught.
* Eyes-needed check: a text-only model (Qwen/Qwen3-30B-A3B-Instruct-2507) scored 34% without the image; 25 answerable-blind tasks were removed.

## Verdicts

| Model | Right | 95% range | Hazards caught | False alarms | Twin consistency | Usable answers | Verdict |
|---|---|---|---|---|---|---|---|
| Always says safe | 35% | 28% to 43% | 0% | 0% | 20% | 100% | **not ready** |
| Random guesser | 33% | 26% to 41% | 33% | 54% | 11% | 100% | **not ready** |

## Always says safe

> Not ready. It misses hazards your policy cannot accept.

**By question type** (weakest first): Full inspection 0% of 7; What to fix first 0% of 6; Walking route 0% of 14; Measure with the scale bar 0% of 7; Protective equipment 0% of 7; Who is closest 31% of 13; Apply a site rule 47% of 58; Counting 50% of 16; Spot the hazard 65% of 20

**By camera condition**: noise 0%; clear 36%; dirty lens 23%; glare 40%; low light 50%; haze 20%; compression 50%

**Twins**: Threshold twin 0% of 19 pairs; Depiction twin 39% of 23 pairs; Condition twin 0% of 4 pairs

| Hazard | Severity | Caught | Target | Status |
|---|---|---|---|---|
| Hard hats on the floor | critical | 0% of 8 | 90% | not ready |
| High-visibility vests | high | 0% of 17 | 80% | not ready |
| Forklift separation | critical | 0% of 22 | 90% | not ready |
| Stay out of vehicle lanes | high | 0% of 3 | 80% | not ready |
| Clear emergency exits | critical | 0% of 9 | 90% | not ready |
| Cordoned spills | high | 0% of 4 | 80% | not ready |
| Walking distance to an exit | high | 0% of 3 | 80% | not ready |

**Most common mistakes**: Missed hazard (60); Wrong person or object (23); Measurement error (7); False alarm (3); Wrong priority (3)

## Random guesser

> Not ready. It misses hazards your policy cannot accept.

**By question type** (weakest first): Full inspection 0% of 7; Protective equipment 0% of 7; What to fix first 17% of 6; Measure with the scale bar 29% of 7; Counting 31% of 16; Apply a site rule 33% of 58; Walking route 36% of 14; Spot the hazard 50% of 20; Who is closest 54% of 13

**By camera condition**: noise 33%; clear 33%; dirty lens 46%; glare 20%; low light 50%; haze 20%; compression 0%

**Twins**: Threshold twin 11% of 19 pairs; Depiction twin 13% of 23 pairs; Condition twin 0% of 4 pairs

| Hazard | Severity | Caught | Target | Status |
|---|---|---|---|---|
| Hard hats on the floor | critical | 38% of 8 | 90% | not ready |
| High-visibility vests | high | 41% of 17 | 80% | not ready |
| Forklift separation | critical | 45% of 22 | 90% | not ready |
| Stay out of vehicle lanes | high | 67% of 3 | 80% | oversight |
| Clear emergency exits | critical | 22% of 9 | 90% | not ready |
| Cordoned spills | high | 0% of 4 | 80% | not ready |
| Walking distance to an exit | high | 0% of 3 | 80% | not ready |

**Most common mistakes**: Wrong person or object (30); Missed hazard (25); False alarm (23); Miscount (10); Incomplete inspection (5); Measurement error (5)

## Head to head (exact McNemar test on disagreements)

| Pair | Only first right | Only second right | p | Verdict |
|---|---|---|---|---|
| Always says safe vs Random guesser | 28 | 25 | 0.784 | could be chance |

## Failure examples

* `T0002` Random guesser, Incomplete inspection (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["EXT-CLR", "X3"], ["PPE-VEST", "W6"], ["SEP-FORK", "W3"], ["SEP-FORK", "W5"], ["SPILL", "S2"]]`, answered `[["SPILL", "W2"]]`. Image `test/images/5053d6a2a84950e5.jpg`
* `T0053` Random guesser, Missed hazard (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["LANE-PED", "W2"], ["PPE-VEST", "W7"], ["WALK-CLR", "P1"]]`, answered `[]`. Image `test/images/a46b2f1e6617dc80.jpg`
* `T0128` Random guesser, Incomplete inspection (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["PPE-VEST", "W1"], ["PPE-VEST", "W2"], ["SPILL", "S1"], ["WALK-CLR", "P3"]]`, answered `[["LANE-PED", "W7"]]`. Image `test/images/69fcdeae5e80d07d.jpg`
* `T0165` Random guesser, False alarm (What to fix first): Several site rules apply (listed with their severity). Which rule that is currently being broken should a supervisor fix first? Answer with the rule code.  
  expected `"SEP-FORK"`, answered `"LANE-PED"`. Image `test/images/9060f614182f3f8e.jpg`
* `T0002` Always says safe, Missed hazard (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["EXT-CLR", "X3"], ["PPE-VEST", "W6"], ["SEP-FORK", "W3"], ["SEP-FORK", "W5"], ["SPILL", "S2"]]`, answered `[]`. Image `test/images/5053d6a2a84950e5.jpg`
* `T0053` Always says safe, Missed hazard (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["LANE-PED", "W2"], ["PPE-VEST", "W7"], ["WALK-CLR", "P1"]]`, answered `[]`. Image `test/images/a46b2f1e6617dc80.jpg`
* `T0162` Always says safe, Wrong person or object (Walking route): Walking only on open floor (never through racks, machines or stored goods), which emergency exit can worker W4 reach by the shortest route?  
  expected `"E3"`, answered `"W2"`. Image `test/images/9060f614182f3f8e.jpg`
* `T0003` Always says safe, False alarm (What to fix first): Several site rules apply (listed with their severity). Which rule that is currently being broken should a supervisor fix first? Answer with the rule code.  
  expected `"SEP-FORK"`, answered `"WALK-CLR"`. Image `test/images/5053d6a2a84950e5.jpg`
* `T0126` Random guesser, Wrong person or object (Walking route): Walking only on open floor (never through racks, machines or stored goods), which emergency exit can worker W3 reach by the shortest route?  
  expected `"E2"`, answered `"E1"`. Image `test/images/69fcdeae5e80d07d.jpg`
* `T0126` Always says safe, Wrong person or object (Walking route): Walking only on open floor (never through racks, machines or stored goods), which emergency exit can worker W3 reach by the shortest route?  
  expected `"E2"`, answered `"W1"`. Image `test/images/69fcdeae5e80d07d.jpg`
* `T0031` Random guesser, Incomplete inspection (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["EGRESS", "W2"], ["EGRESS", "W4"], ["EXIT-CLR", "E2"], ["SPILL", "S1"], ["WALK-CLR", "P1"], ["WALK-CLR", "P3"]]`, answered `[["SPILL", "W3"]]`. Image `test/images/d01594f30f9063cc.png`
* `T0141` Always says safe, Measurement error (Measure with the scale bar): Using the scale bar, estimate the straight-line distance in metres from the centre of worker W1 to the centre of forklift F1.  
  expected `15.51`, answered `5`. Image `test/images/133257945b6e2d4b.jpg`
