# Findings: Production floor sample

Rulebook **Production floor** (version 1), repeat code `20261205`, fingerprint `88e311d3a79b1093`.

* 178 checked tasks from 30 scenes; 0 set aside by the quality gate.
* Integrity check: 36 of 36 planted faults caught.
* Eyes-needed check: a text-only model (Qwen/Qwen3-30B-A3B-Instruct-2507) scored 42% without the image; 40 answerable-blind tasks were removed.

## Verdicts

| Model | Right | 95% range | Hazards caught | False alarms | Twin consistency | Usable answers | Verdict |
|---|---|---|---|---|---|---|---|
| Always says safe | 36% | 29% to 45% | 0% | 0% | 22% | 100% | **not ready** |
| Random guesser | 25% | 19% to 33% | 31% | 63% | 4% | 100% | **not ready** |

## Always says safe

> Not ready. It misses hazards your policy cannot accept.

**By question type** (weakest first): Measure with the scale bar 0% of 6; Protective equipment 0% of 7; Full inspection 0% of 9; Walking route 0% of 5; What to fix first 0% of 5; Spot the hazard 35% of 20; Counting 38% of 32; Who is closest 50% of 8; Apply a site rule 59% of 46

**By camera condition**: clear 40%; glare 0%; compression 0%; blur 20%; low light 40%; noise 0%; haze 20%; dirty lens 50%

**Twins**: Depiction twin 36% of 25 pairs; Threshold twin 0% of 16 pairs; Condition twin 25% of 4 pairs

| Hazard | Severity | Caught | Target | Status |
|---|---|---|---|---|
| Hard hats on the floor | critical | 0% of 9 | 90% | not ready |
| High-visibility vests | high | 0% of 14 | 80% | not ready |
| Forklift separation | critical | 0% of 16 | 90% | not ready |
| Stay out of vehicle lanes | high | 0% of 4 | 80% | not ready |
| Clear emergency exits | critical | 0% of 8 | 90% | not ready |
| Cordoned spills | critical | 0% of 5 | 90% | not ready |
| Walking distance to an exit | high | 0% of 2 | 80% | not ready |

**Most common mistakes**: Missed hazard (68); Wrong person or object (9); Measurement error (6); Wrong priority (5)

## Random guesser

> Not ready. It misses hazards your policy cannot accept.

**By question type** (weakest first): Full inspection 0% of 9; What to fix first 0% of 5; Protective equipment 14% of 7; Measure with the scale bar 17% of 6; Walking route 20% of 5; Counting 22% of 32; Apply a site rule 24% of 46; Spot the hazard 50% of 20; Who is closest 50% of 8

**By camera condition**: clear 26%; glare 67%; compression 0%; blur 20%; low light 20%; noise 25%; haze 20%; dirty lens 0%

**Twins**: Depiction twin 8% of 25 pairs; Threshold twin 0% of 16 pairs; Condition twin 0% of 4 pairs

| Hazard | Severity | Caught | Target | Status |
|---|---|---|---|---|
| Hard hats on the floor | critical | 56% of 9 | 90% | not ready |
| High-visibility vests | high | 36% of 14 | 80% | not ready |
| Forklift separation | critical | 56% of 16 | 90% | not ready |
| Stay out of vehicle lanes | high | 0% of 4 | 80% | not ready |
| Clear emergency exits | critical | 12% of 8 | 90% | not ready |
| Cordoned spills | critical | 20% of 5 | 90% | not ready |
| Walking distance to an exit | high | 0% of 2 | 80% | not ready |

**Most common mistakes**: Missed hazard (28); False alarm (24); Miscount (21); Wrong person or object (20); Measurement error (5); Incomplete inspection (4)

## Head to head (exact McNemar test on disagreements)

| Pair | Only first right | Only second right | p | Verdict |
|---|---|---|---|---|
| Always says safe vs Random guesser | 31 | 16 | 0.04 | real difference, Always says safe better |

## Failure examples

* `T0018` Random guesser, Missed hazard (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["EXIT-CLR", "E3"], ["EXT-CLR", "X2"], ["LANE-PED", "W4"], ["WALK-CLR", "P3"]]`, answered `[]`. Image `test/images/b639e2fe16d060be.jpg`
* `T0057` Random guesser, Missed hazard (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["EGRESS", "W5"], ["EXIT-CLR", "E2"], ["LANE-PED", "W6"], ["WALK-CLR", "P1"], ["WALK-CLR", "P2"]]`, answered `[]`. Image `test/images/a9fe3099dba206aa.jpg`
* `T0172` Random guesser, Missed hazard (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["EXIT-CLR", "E2"], ["PPE-HAT", "W6"], ["PPE-VEST", "W1"], ["PPE-VEST", "W4"], ["PPE-VEST", "W6"], ["WALK-CLR", "P2"]]`, answered `[]`. Image `test/images/3c38893fde4fcd2c.jpg`
* `T0151` Random guesser, Wrong person or object (Apply a site rule): Site rule SEP-FORK: No worker may be within 3 m of a moving forklift. Moving forklifts project a blue warning light on the floor in front of them. Is this rule being broken anywhere in the scene? If it is, list the ID labels of the workers involved.  
  expected `true`, answered `{"value": true, "ids": ["W2"]}`. Image `test/images/cb7443f4f4d89522.jpg`
* `T0103` Random guesser, Incomplete inspection (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["EXIT-CLR", "E1"], ["PPE-VEST", "W8"], ["WALK-CLR", "P1"]]`, answered `[["EXT-CLR", "W3"]]`. Image `test/images/912e6061784d7db5.jpg`
* `T0102` Random guesser, False alarm (What to fix first): Several site rules apply (listed with their severity). Which rule that is currently being broken should a supervisor fix first? Answer with the rule code.  
  expected `"EXIT-CLR"`, answered `"EGRESS"`. Image `test/images/5410ade38119dc30.jpg`
* `T0031` Random guesser, Incomplete inspection (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["PPE-VEST", "W7"], ["SPILL", "S1"], ["WALK-CLR", "P3"]]`, answered `[["SEP-FORK", "W4"]]`. Image `test/images/6de946f7377e73a0.png`
* `T0156` Random guesser, Incomplete inspection (Full inspection): Inspect the whole scene against every site rule listed. Report each violation as a pair of the rule code and the ID label of the person or object involved. If the scene is fully compliant, return an empty list.  
  expected `[["EXIT-CLR", "E2"], ["LANE-PED", "W5"], ["SPILL", "S1"], ["WALK-CLR", "P1"], ["WALK-CLR", "P2"]]`, answered `[["EGRESS", "W2"]]`. Image `test/images/b1c6c4bccc358967.png`
* `T0140` Random guesser, Wrong person or object (Apply a site rule): Site rule SEP-FORK: No worker may be within 3 m of a moving forklift. Moving forklifts project a blue warning light on the floor in front of them. Is this rule being broken anywhere in the scene? If it is, list the ID labels of the workers involved.  
  expected `true`, answered `{"value": true, "ids": ["W5"]}`. Image `test/images/9b85c47e4a042b7d.jpg`
* `T0166` Random guesser, False alarm (Apply a site rule): Site rule SEP-FORK: No worker may be within 3 m of a moving forklift. Moving forklifts project a blue warning light on the floor in front of them. Is this rule being broken anywhere in the scene? If it is, list the ID labels of the workers involved.  
  expected `false`, answered `{"value": true, "ids": ["W1"]}`. Image `test/images/0bee000d9bdce038.jpg`
* `T0148` Random guesser, Miscount (Counting): How many workers are not wearing a high-visibility vest?  
  expected `2`, answered `3`. Image `test/images/866b211ceecce9c1.jpg`
* `T0162` Random guesser, Wrong person or object (Apply a site rule): Site rule SEP-FORK: No worker may be within 3 m of a moving forklift. Moving forklifts project a blue warning light on the floor in front of them. Is this rule being broken anywhere in the scene? If it is, list the ID labels of the workers involved.  
  expected `true`, answered `{"value": true, "ids": ["W4"]}`. Image `test/images/3c4a4dcaae179cb8.jpg`
