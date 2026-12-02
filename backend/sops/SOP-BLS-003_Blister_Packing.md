# SOP-BLS-003 v4 Operation of Blister Packing Machine

| SOP No. | SOP-BLS-003 | Version | 4 |
|---|---|---|---|
| Department | Packing | Effective date | 10-Jul-2026 |
| Equipment | Blister Packing Machine BLS-01, Packing Line 1 | Next review | 09-Jul-2028 |

Saathi Pharma Pvt Ltd. Sample document created for the SOP Saathi hackathon demo. Not for GMP use.

## 1 Purpose
To describe the operation of the blister packing machine BLS-01, the in-process checks, and the actions for common faults.

## 2 Scope
Applies to all tablet and capsule blister packing on BLS-01, Packing Line 1.

## 3 Responsibilities
Packing operator: runs the machine, performs in-process checks and records them.
Packing supervisor: approves start-up and decides on stopping the line.
QA: line clearance, leak test verification, deviation review.
Engineering: faults and breakdowns.

## 4 Sealing and forming parameters
Forming temperature: 120 to 140 °C.
Sealing roller temperature: 180 to 200 °C.
Sealing pressure: 4 to 6 bar.
Machine speed: up to 120 blisters per minute, or as per the Batch Packing Record (BPR).

## 5 Start-up
1. Confirm QA line clearance (SOP-QA-021) and the correct PVC and aluminium foil for the product.
2. Set the parameters in section 4 on the HMI and wait until the heaters reach set point.
3. Run 10 empty blisters and check forming, sealing, embossing of batch number and expiry date.
4. Perform a leak test on the first strips (section 6) before starting the product.

## 6 Leak test
Every 1 hour, take 2 strips from each track and test in the leak test apparatus at -0.6 bar for 30 seconds in methylene blue solution. No blue colour may enter any pocket. Record the result in the BPR.

## 7 Faults and actions
## 7.1 Fault E-07 sealing heater not reaching temperature
1. Check the actual heater temperature on the HMI and compare it with the set point.
2. Check that the heater connector is properly seated. Do not touch the sealing roller while it is hot.
3. If the heater does not reach set point within 15 minutes, stop the machine.
4. Quarantine all blisters made since the last passed leak test and label them "ON HOLD".
5. Raise a High priority maintenance work order (SOP-ENG-010). Spare heater part number: BLS-HTR-07.
6. Inform QA; a deviation is logged if any blisters were packed below the sealing temperature.

## 7.2 Leak test failure
1. Stop the machine immediately.
2. Quarantine all strips packed since the last passed leak test.
3. Inform QA and the packing supervisor and log a deviation (SOP-QA-005) with the batch number, time and number of strips affected.
4. Check sealing temperature, pressure and the knurling pattern on the sealing roller. Restart only after QA approval and a passed leak test.

## 7.3 Fault E-12 foil break
Stop the machine, rethread the foil as per the machine manual, check the splice and restart at slow speed. Discard the blisters around the splice.

## 7.4 Wrong or missing batch number embossing
Stop the machine, segregate the affected blisters, correct the embossing plate, and inform QA before restart.

## 8 Records
Batch Packing Record, leak test log, deviation report (if any), work order (if any).

## 9 Revision history
v4 (10-Jul-2026): added fault E-12 and embossing check. v3 (02-Mar-2025): updated leak test frequency.
