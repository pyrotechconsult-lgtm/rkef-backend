---
title: "RKEF-TWIN technical reference"
subtitle: "Rotary kiln–electric furnace digital twin, process simulator and supervisory advisory system"
author: "Extractmet Private Limited"
date: "Version 1.1.0, December 2026"
---

# 1. Purpose and status

RKEF-TWIN simulates a laterite nickel smelter from wet ore to tapped alloy and slag, for ferronickel (FeNi) and nickel pig iron (NPI). It answers four questions for the shift metallurgist: where nickel, iron, carbon and energy are going; what will reach the furnace after a change of blend or moisture; which feasible moves best serve the targets; and when the prediction should not be trusted.

**Status.** This is a synthetic software demonstration, release gate 1 of 5. No plant data were used. Constants were checked against published work in version 1.1.0 (section 9). Several remain provisional. It proposes moves; it has no route that writes to equipment.

![Process flowsheet at the reference case](img/flowsheet.png)

# 2. Process graph and boundary

Stockyard, rotary dryer, rotary kiln, hot transfer, surge bin, electric furnace, separate slag and alloy taps, precipitator, dust return and stack. One to four kilns feed one to three furnaces through an allocation matrix. Every unit holds a finite inventory. The accounting boundary ends at the tapholes and the stack. Matte conversion, refining, casting and slag granulation are outside it.

The furnace off-gas goes to its own bag filter and stack. Use of furnace gas in the dryer or kiln is not modelled.

# 3. Accounting rules

- Internal units are kg, kmol, s, K and kJ. Conversions happen only at named interfaces.
- Moisture is on the wet basis. For a lot with wet rate $W$ and moisture $w$, dry rate is $D = W(1-w)$. Retained water after drying to $w_{out}$ is $D\,w_{out}/(1-w_{out})$.
- Blend assays are dry-mass weighted. A zero denominator returns null with a reason.
- Ni, Fe, Co, P and S are elemental; other analytes are oxides. Ni is converted to NiO only inside the declared speciation model.
- An assay that closes above 102% is refused. A shortfall is carried as a named unresolved species.
- LOI limits serpentine water; it is not added as extra water.
- Normal gas volume is at 273.15 K and 101.325 kPa. Dry and wet fractions are kept apart.

# 4. Thermochemistry

Each species carries one total enthalpy: formation at 298.15 K, sensible heat and phase change.

$$h_i(T) = \Delta H_{f,i} + \Delta H_{tr,i} + \int_{298}^{T} C_{p,i}\,dT, \qquad C_p = A + B\,10^{-3}T + C\,10^{5}T^{-2}$$

Reaction heat is therefore never added separately. Equilibrium constants follow from $K = \exp(-\Delta G^\circ/RT)$.

The values are rounded compilation values entered without a licensed database. Checks against independent correlations: FeO/Fe equilibrium needs 71% CO at 1000 °C (accepted 71%); Boudouard equilibrium at 1 atm is reached at 702 °C (accepted about 700 °C); calcite decomposes at 885 °C (accepted about 890 °C). Slag oxides use effective partial enthalpy increments fitted to a lumped slag heat content. **Re-check every value against a licensed database before plant use.**

# 5. Reaction library

The program refuses to start if any reaction fails an integer atom test. 41 reactions are stored; those marked "library" are documented but not enabled, because they depend on others already in use.

| Reaction | Family | Used in | Rate basis |
|---|---|---|---|
| H2O(l) = H2O | Drying | dryer, kiln | heat-limited |
| 2 FeOOH = Fe2O3 + H2O | Dehydroxylation | kiln | Arrhenius, assumed |
| Mg3Si2O5(OH)4 = Mg2SiO4 + MgSiO3 + 2 H2O | Dehydroxylation | kiln | Arrhenius, assumed |
| CaCO3 = CaO + CO2 | Flux calcination | kiln | Arrhenius, assumed |
| MgCO3 = MgO + CO2 | Flux calcination | kiln | Arrhenius, assumed |
| C5H8O2(VM) = 2 CO + CH4 + 2 H2 + 2 C | Volatile release | kiln | Arrhenius, assumed |
| 3 Fe2O3 + CO = 2 Fe3O4 + CO2 | Iron reduction | kiln | (1-Q/K) driver, calibrated synthetic |
| Fe3O4 + CO = 3 FeO + CO2 | Iron reduction | kiln | (1-Q/K) driver, calibrated synthetic |
| FeO + CO = Fe + CO2 | Iron reduction | kiln | (1-Q/K) driver, calibrated synthetic |
| NiO + CO = Ni + CO2 | Ni/Co reduction | kiln | (1-Q/K) driver, silicate-host factor |
| CoO + CO = Co + CO2 | Ni/Co reduction | kiln | (1-Q/K) driver, silicate-host factor |
| 3 Fe2O3 + H2 = 2 Fe3O4 + H2O | Hydrogen reduction | kiln | H2 utilisation factor |
| Fe3O4 + H2 = 3 FeO + H2O | Hydrogen reduction | kiln | H2 utilisation factor |
| NiO + H2 = Ni + H2O | Hydrogen reduction | kiln | H2 utilisation factor |
| CoO + H2 = Co + H2O | Hydrogen reduction | library | not enabled |
| FeO + H2 = Fe + H2O | Hydrogen reduction | library | not enabled |
| C + CO2 = 2 CO | Carbon gasification | kiln | Arrhenius, assumed |
| C + H2O = CO + H2 | Carbon gasification | library | dependent; not enabled |
| CO + H2O = CO2 + H2 | Gas equilibrium | library | dependent; not enabled |
| C + O2 = CO2 | Combustion | kiln bed, furnace bank | mass-transfer limited |
| 2 C + O2 = 2 CO | Combustion | kiln gas | mixed-is-burnt |
| 2 CO + O2 = 2 CO2 | Combustion | kiln gas, freeboard | mixed-is-burnt |
| 2 H2 + O2 = 2 H2O | Combustion | kiln gas, freeboard | mixed-is-burnt |
| CH4 + 2 O2 = CO2 + 2 H2O | Combustion | kiln gas, freeboard | mixed-is-burnt |
| S + O2 = SO2 | Combustion | kiln gas | mixed-is-burnt |
| 4 Fe + 3 O2 = 2 Fe2O3 | Reoxidation | hot transfer | oxygen-limited |
| 2 Ni + O2 = 2 NiO | Reoxidation | library | not enabled |
| Fe2O3 + C = 2 FeO(l) + CO | Smelting reduction | furnace | melting-rate limited |
| Fe3O4 + C = 3 FeO(l) + CO | Smelting reduction | furnace | melting-rate limited |
| NiO(l) + C = Ni[m] + CO | Smelting reduction | furnace | carbon/contact limited |
| CoO(l) + C = Co[m] + CO | Smelting reduction | furnace | carbon/contact limited |
| FeO(l) + C = Fe[m] + CO | Smelting reduction | furnace | first order in char and FeO activity |
| NiO(l) + Fe[m] = Ni[m] + FeO(l) | Slag-metal exchange | furnace | mass transfer to apparent equilibrium |
| CoO(l) + Fe[m] = Co[m] + FeO(l) | Slag-metal exchange | furnace | mass transfer to apparent equilibrium |
| Fe2O3(l) + Fe[m] = 3 FeO(l) | Slag-metal exchange | furnace | fast |
| SiO2(l) + 2 C = Si[m] + 2 CO | Minor-element reduction | furnace | empirical window from published plants |
| Cr2O3(l) + 3 C = 2 Cr[m] + 3 CO | Minor-element reduction | furnace | empirical window from published plants |
| P2O5(l) + 5 C = 2 P[m] + 5 CO | Minor-element reduction | furnace | empirical |
| Si[m] + 2 FeO(l) = SiO2(l) + 2 Fe[m] | Refining by slag FeO | furnace | relaxation to window |
| C[m] + FeO(l) = Fe[m] + CO | Refining by slag FeO | furnace | relaxation to window |
| 2 Cr[m] + 3 FeO(l) = Cr2O3(l) + 3 Fe[m] | Refining by slag FeO | furnace | relaxation to window |

# 6. Unit models

## 6.1 Dryer

One mixed solids inventory with a quasi-steady gas. Heat transfer follows an effectiveness form, $Q = (1-e^{-UA/C_g})(H_g(T_{in})-H_g(T_s))$. Evaporation is the enthalpy excess above the wet-bulb plateau. It is capped by available heat, by contact, and by an 80% humidity ceiling in the off-gas. When a cap binds, the residual moisture is reported and an exception is raised. The dryer is never forced to its set-point.

## 6.2 Rotary kiln

The kiln is divided into axial cells (24 by default, 8 to 48 allowed). Solids move forward, gas moves back. For each cell:

$$\frac{dn_k}{dt} = \dot n_{k,in} - \dot n_{k,out} + \sum_j \nu_{kj} r_j, \qquad \frac{dH}{dt} = \dot H_{in} - \dot H_{out} - \dot H_{gas} + Q_{gb} + Q_{wb}$$

- **Residence.** $t = 1.77\sqrt{\theta}\,L/(S\,D\,N)$ in minutes, with $\theta$ and slope $S$ in degrees. Fill follows from hold-up. A ring narrows the bore and adds resistance.
- **Axial mixing.** An explicit dispersion term holds the Peclet number at 32 for any cell count of 16 or more. Calcine temperature at the reference case is 877, 871, 871 and 879 °C for 16, 24, 36 and 48 cells. Pre-reduction is less settled: 69, 80, 91 and 98% of iron as Fe(II). The bed is close to carbon ignition, so rate constants belong to the 24-cell mesh and must be refitted if the mesh changes.
- **Gas to bed.** Convection $h = a\,G^{0.62}$ W/m²K, with $a = 0.40$ as an input, with a lifter factor in the drying zone, plus $\varepsilon\sigma A(T_g^4 - T_b^4)$. Gas emissivity depends on CO₂, H₂O, soot and the flame zone.
- **Wall.** Radiation and convection to the hot face, conduction through three brick nodes, insulation and shell, then natural and wind convection, radiation and rain cooling outside. Each node has thermal mass.
- **Combustion.** Fuel burns along an exponential flame profile. Gas burns to the limit of mixed oxygen; the rest leaves unburnt.
- **Bed gas.** The CO fraction in the bed pores comes from a balance of carbon gasification, oxide reduction and exchange with the freeboard. Reduction is driven by the distance to equilibrium: $r = k\,n\,(y_{CO} - y_{eq})$. Gasification cannot exceed the CO₂ that reduction supplies.

| Rate constant | $k_0$, 1/s | $E_a$, kJ/mol |
|---|---|---|
| Goethite dehydroxylation | 8.7e+07 | 120 |
| Serpentine dehydroxylation | 9.2e+08 | 200 |
| Calcite decomposition | 3.6e+06 | 190 |
| Magnesite decomposition | 4.0e+07 | 170 |
| Volatile release | 4.0e+03 | 74 |
| Carbon gasification | 1.2e+06 | 218 |
| Fe2O3 to Fe3O4 by CO | 2.9e+03 | 95 |
| Fe3O4 to FeO by CO | 7.6e+02 | 90 |
| FeO to Fe by CO | 3.0e+01 | 125 |
| NiO to Ni by CO | 1.4e+01 | 88 |
| CoO to Co by CO | 8.0e+00 | 88 |

## 6.3 Hot transfer

Calcine lots travel in a strict first-in, first-out queue with a pure delay, lose heat by $dH/dt = -UA(T-T_{amb})$, and reoxidise only with declared air ingress. A feed change shows no effect in the bin until the delay has passed.

## 6.4 Electric furnace

Four zones: calcine bank, slag bath with metal droplets and floating char, metal bath, and freeboard.

- **Power.** Metered real power is used directly. The circuit solves $P = 3I^2R$ and $V^2 = 3I^2(R^2+X^2)$ for current and power factor. The arc share is the part of phase resistance above the bath resistance.
- **Smelting rate.** $\dot m = 0.92\,Q_{bank}/\Delta h_{melt}$, where $\Delta h_{melt}$ includes the reactions that occur on melting. Slag gives heat to the bank in proportion to superheat, so superheat regulates itself.
- **Reduction.** Carbon is spent in order on Fe(III), NiO, CoO and FeO, then remaining char reacts with slag at a rate set by FeO activity. Total reduction cannot exceed the carbon present.
- **Slag–metal exchange.** (NiO) + [Fe] = [Ni] + (FeO) relaxes towards a mole-basis constant of 190 at 1600 °C, with a time of 40 min. The constant is fitted, together with entrained metal, to ten surveyed smelters (section 9.2).
- **Droplets.** Settling time rises with the square root of viscosity and with slag depth. It falls at high droplet loading, because collisions make larger drops. Slag nickel is split into dissolved and entrained parts and counted once.
- **Stirring.** Heat transfer from slag to the calcine bank rises with the cube root of the CO released in the slag.
- **C, Si, Cr.** These relax to windows that depend on slag FeO, shaped by published alloy analyses.
- **Lining.** A freeze layer grows or melts by $\rho L\,d\delta/dt = q_{out} - q_{in}$. Hearth and sidewall are transient conduction layers with selectable bricks and cooling.
- **Taps.** Slag and metal taps are separate events with their own start, weight, temperature and composition. A withdrawal is limited to the inventory.

![Vessel temperature field: conduction in the lining around the calculated bath](img/field.png)

## 6.5 Slag properties

Conductivity follows a published regression for ferronickel slags, in S/cm with $T$ in °C:

$$\sigma = -3.35 + 1.21\,\frac{\%MgO}{\%SiO_2} + 0.0414\,(\%FeO) + 0.00196\,T$$

Melt viscosity is fitted to the relation $\ln\eta = 1.5 - 2.1\ln\sigma$ (poise) from the same work, which holds for fully molten slag at 1550 to 1600 °C. The source slags had 7 to 17% FeO and MgO/SiO₂ of 0.48 to 0.70. An Einstein–Roscoe term adds the effect of solids. Liquidus and density remain provisional. Liquidus uncertainty is stated as ±40 °C. The declared domain is SiO₂/MgO from 1.1 to 3.0 and FeO from 3 to 30%; outside it an exception is raised. Replace these surfaces with assessed data for the site's own slag.

## 6.6 Refractories

| Material | $k$ at 1000 °C, W/m·K | Maximum hot face, °C |
|---|---|---|
| 70% alumina brick | 1.90 | 1650 |
| 42% alumina fireclay | 1.50 | 1400 |
| Direct-bonded magnesia-chrome | 2.90 | 1750 |
| 97% magnesia | 4.80 | 1800 |
| Magnesia-carbon | 10.00 | 1750 |
| Low-cement alumina castable | 1.60 | 1550 |
| Insulating firebrick | 0.45 | 1250 |
| Calcium silicate board | 0.18 | 1000 |

# 7. Balances

At every step the program integrates total mass, every element and total enthalpy for the whole plant:

$$R_e = N_{e,0} + \int \dot N_{e,in}dt - \int \dot N_{e,out}dt - N_e(t)$$

Residuals are reported, never corrected. In the acceptance runs the largest relative residual is about 10⁻¹⁴ for elements and 10⁻¹² for energy, against limits of 10⁻⁶ and 10⁻⁵. A step that produces a negative or non-finite state is rolled back and repeated at half the step, up to four times; then the run fails with a message.

![Energy through the plant over a 12 h reference run](img/sankey.png)

A separate steady-state balance shares only the thermochemical data. At 876 °C calcine and 16.8% Ni alloy it gives 31.1 MW furnace power, 51.7 MW fuel and 480 kWh/t calcine. The dynamic model runs at 32 MW and 49 MW and gives 481 kWh/t.

# 8. Worked trace: 100 t of wet ore

Reference ore at balanced fuel (49.1 MW) and furnace power (31.4 MW), averages per hour after 34 h.

| Stage | Result |
|---|---|
| Wet ore, 32% moisture, 1.8% Ni dry | 100 t; 68 t dry; 32 t water; **1.224 t Ni** |
| Dryer | 15.0 t water removed; leaves at 20.0% moisture; 11.2 MW hot-gas generator |
| Kiln | 37.9 MW burner; 3.3 h residence; 66.4 t calcine at 873 °C with 3.0% C; 82% of Fe as Fe(II); 21% of Ni metallised |
| Transfer | 20 min; calcine cools to about 799 °C in the bin |
| Furnace | 31.4 MW; 477 kWh/t calcine; slag 1,586 °C, liquidus 1,494 °C |
| Slag | 54.4 t at 0.089% Ni: 0.030 dissolved and 0.059 entrained, **0.048 t Ni** |
| Alloy | 7.21 t at 16.4% Ni, **1.183 t Ni** |
| Result | 96.1% recovery; 26,500 kWh/t Ni; 27.7 t CO₂ |

The two nickel outlets add to 1.231 t, 0.007 t more than the ore supplied. That difference is slow drawdown of the bin and baths, which the ledger tracks.

**A higher grade is not always better.** Changing only reductant carbon at the same ore, fuel and power:

| Fixed carbon, t/h | Alloy Ni, % | Ni recovery, % | Fe in slag, % | Ni in slag, % |
|---|---|---|---|---|
| 1.7 | 57.9 | 89.5 | 17.9 | 0.213 |
| 2.1 | 27.6 | 94.5 | 15.0 | 0.118 |
| 2.6 | 16.8 | 96.0 | 11.2 | 0.091 |
| 3.1 | 13.2 | 96.6 | 8.3 | 0.080 |
| 3.65 | 11.3 | 97.0 | 6.3 | 0.073 |
| 4.3 | 10.1 | 97.3 | 5.1 | 0.070 |

Cutting carbon from 2.6 to 1.7 t/h raises alloy grade from about 17 to 58% Ni and drops recovery from 96.0 to 89.5%. From the same 1.224 t/h of ore nickel, saleable nickel falls from about 1.18 to 1.10 t/h. Surveyed smelters stop at 39% Ni, so the first row is beyond known practice.

# 9. Published evidence

## 9.1 Comparison with published plants

No per-plant tuning was done. This is a plausibility check, not a calibration. Since version 1.1.0 the slag-loss constants, dust rate and roof loss are fitted to published figures, partly from the same survey. Agreement on recovery and dust is therefore not independent evidence.

| Quantity | Model | Published range |
|---|---|---|
| Electricity, kWh/t calcine | 480.3 | 379 to 620 |
| Slag temperature, °C | 1585.3 | 1500 to 1650 |
| Metal temperature, °C | 1490.9 | 1350 to 1550 |
| Calcine temperature, °C | 876.2 | 700 to 1050 |
| Fe in slag, % | 11.1 | 4.6 to 20 |
| Ni recovery, stock-adjusted over the run, % | 97.0 | 87 to 98 |
| Alloy Ni, % | 16.8 | 16 to 39 |
| Hearth power, kW/m² | 169.6 | 94 to 329 |
| Dust, % of dry feed | 10.1 | 3 to 25 |
| Slag superheat, °C | 93.3 | 50 to 110 |

Recovery in this table corrects for metal held in the bath. The make-rate recovery used elsewhere in this document is 96.0% for the same case.

At equal alloy grade, model recovery differs on average by 1.9 points from six published plants. Five agree within 1.6 points. One plant reports 87.5%, 6.6 points below the model, and is not explained. In version 1.0.0 the average gap was 4.5 points. With plant F's published Ni (2.25%) and SiO₂/MgO (1.6), an assumed 13% Fe, and carbon set to approach its grade, the model gives:

| | Model | Published |
|---|---|---|
| Alloy Ni, % | 18.7 | 17 to 18 |
| Ni recovery, % | 96.3 | about 97 |
| Slag temperature, °C | 1639 | about 1,600 |
| Liquidus, °C | 1527 | about 1,550 |
| Metal temperature, °C | 1545 | 1,500 to 1,550 |

Published figures come from the 2006 JOM survey of laterite smelters and an INFACON XII paper on a 94 MW ferronickel furnace. They were read through automated page extracts, some of which flagged misaligned cells. Check the originals before quoting them.

## 9.2 Nickel lost to slag

The survey gives a nickel partition $P$, the ratio of %Ni in alloy to %Ni in slag, for each smelter. If slag nickel is dissolved oxide plus carried metal, then

$$\frac{1}{P} = \frac{(\%FeO)}{K\,[\%Fe]} + e$$

A fit to ten smelters gives $K = 197$ on a mole basis and $e = 0.39$% metal in slag (90% interval 0.31 to 0.46). The lower 5% bound of $K$ is 86; the data set no upper bound. A separate estimate from free energies of NiO and FeO gives about 180 at 1600 °C with ideal activities.

| Smelter | FeO in slag, % | Ni in alloy, % | Partition | Fit |
|---|---|---|---|---|
| A | 17.9 | 38.9 | 257 | 196 |
| B | 18.9 | 35.0 | 175 | 196 |
| C | 15.2 | 22.5 | 205 | 212 |
| D | 19.2 | 30.0 | 215 | 199 |
| E | 6.4 | 20.0 | 264 | 234 |
| F | 7.3 | 25.0 | 185 | 231 |
| G | 5.9 | 19.15 | 213 | 236 |
| H | 45.0 | 17.0 | 170 | 164 |
| I | 42.1 | 15.0 | 100 | 169 |
| J | 10.9 | 20.0 | 210 | 222 |

So $P$ hardly depends on slag FeO, and carried metal is the larger loss. The single value of 30 used in version 1.0.0 was a mixture of both effects. The model still shows a stronger rise of $P$ with FeO than the survey does, which may make low-FeO cases up to a third too pessimistic on slag nickel.

## 9.3 What changed in version 1.1.0

| Constant or result | Before | Now | Reason | Source |
|---|---|---|---|---|
| Slag-metal nickel exchange constant, mole basis, 1600 °C | 30 | 190 | Refitted to ten surveyed smelters: about 200, with a lower bound near 86 and no firm upper bound. An independent free-energy estimate gives about 180. | [1] |
| Entrained metal in slag | 0.26% of slag | 0.32% | The same fit gives 0.39% (0.31 to 0.46). Most slag nickel is carried metal, not dissolved oxide. | [1] [29] |
| Droplet settling | Proportional to viscosity | Faster at high droplet loading | Surveyed low-FeO plants lose no more nickel than the others, although their slag is more viscous. | [1] |
| Slag conductivity | 26 S/m | 102 S/m | Replaced by a measured correlation for ferronickel slags. | [2] |
| Slag viscosity at the reference slag | 0.21 Pa·s | 0.44 Pa·s | Fitted to the measured viscosity-conductivity relation. | [2] |
| Bath contact factor | 2.2 | 0.47 | Needed to keep the arc share near 40% once the true conductivity is used. Replace it with an electrode dip test. | [3] [27] |
| Kiln reduction | 68% Fe(II), 29% Ni metallised | 80% and 20% | Now at the published targets of 80 to 85% and 15 to 25%, on a finer mesh of 24 cells instead of 16. | [3] |
| Kiln dust | 5.6% of dry feed | about 10% | Survey plants typically report 10 to 20%. | [1] |
| Furnace roof loss | 14.8 kW/m² | 9.6 kW/m² | Published furnaces show 7 to 10 kW/m². | [4] |

## 9.4 Kept, with the reason

- **Slag liquidus slope with FeO.** The review quotes 10 to 12 °C per 1% FeO. The model keeps about 4.3. The steeper slope cannot hold from zero FeO at this SiO2/MgO: it would put the MgO-SiO2 liquidus near 1,650 °C, about 100 °C above the accepted binary diagram. The stated uncertainty is now ±40 °C. [8] [9]
- **Serpentine dehydroxylation energy.** 200 kJ/mol, inside the published 184 to 255. [11]
- **Very low or very high laterite reduction energies.** Published values run from 9 to 351 kJ/mol because they mix gas transport, chemistry and gasification. They are not used as rate constants. [16]
- **Gas-to-bed coefficient and Peclet number.** No laterite measurement was found. Both are now inputs. The table below shows their effect: the gas-to-bed coefficient matters far more than any other unsettled constant. [22]
- **Electrical loss of the furnace.** 4.5% of 32 MW. The review quotes 2.0 to 2.5% for an 80 MW furnace, which is a similar loss in megawatts. [4]

## 9.5 Constants that publications do not settle

Reference FeNi case, 14 h, one constant changed at a time, fuel and power fixed. Changes are given at the low and high value.

| Constant | Low / high | Calcine, °C | Slag, °C | Alloy Ni, % | Ni recovery, % | kWh/t calcine |
|---|---|---|---|---|---|---|
| Gas-to-bed coefficient a | 0.28 / 0.52 | -17 / +106 | -4 / +73 | +1.53 / +0.82 | -0.11 / +0.41 | +15 / +10 |
| Axial Peclet number | 16 / 64 | -2 / +1 | -2 / +1 | +0.58 / -0.25 | -0.05 / +0.02 | +4 / -2 |
| Carbon reactivity factor | 0.8 / 1.2 | +5 / -2 | -2 / +1 | +0.38 / -0.32 | -0.04 / +0.02 | +2 / -2 |
| Dust entrainment, % | 9 / 36 | +1 / -1 | 0 / +1 | -0.03 / +0.06 | 0 / 0 | 0 / 0 |
| Ni exchange constant | 86 / 1000 | 0 / 0 | 0 / 0 | -0.10 / +0.07 | -0.63 / +0.43 | 0 / 0 |
| Droplet settling time, min | 10 / 40 | 0 / 0 | 0 / 0 | -0.02 / +0.03 | +0.78 / -1.10 | 0 / 0 |
| Bath contact factor | 0.33 / 0.66 | 0 / 0 | +26 / -19 | +0.11 / -0.08 | +0.15 / -0.12 | +16 / -12 |
| Roof loss coefficient, kW/m²K | 0.003 / 0.007 | 0 / 0 | 0 / 0 | -0.06 / +0.10 | -0.03 / +0.05 | -8 / +13 |
| Slag liquidus shift, °C | -40 / 40 | 0 / 0 | -32 / +32 | -0.08 / +0.08 | -0.17 / +0.16 | -11 / +11 |

The gas-to-bed coefficient matters most by far. Raising it by 30% ignites the bed and adds more than 100 °C. Measure it first, from gas and solid temperatures along the kiln.

## 9.6 Open points

- Slag loss, dust and roof loss are now fitted to published figures, partly from the same survey used for comparison. Agreement on them is not independent proof; only plant data can give that.
- The model's partition rises with slag FeO, from about 150 at 6% to 250 at 20%. The survey shows no clear trend, so low-FeO, high-reduction cases may be up to a third too pessimistic on slag nickel.
- The kiln bed sits close to carbon ignition. On 48 cells calcine is up to 20 °C hotter and pre-reduction much higher than on the 24 cells used here.
- The review compares an exchange constant of 30 on a mole basis with 45 to 50 on a weight basis. On one basis the gap is small; the real issue is that a single constant cannot describe both dissolved and entrained nickel.
- A cradle-to-gate figure of 18 t CO2-eq/t Ni for ferronickel is lower than this model's direct emissions of about 23 t/t Ni. The boundaries, fuels and ore grades differ, so the two cannot be used to confirm each other.
- Tap cycles, campaign life and availability are almost unpublished. Only plant records can fill that gap.

# 10. Estimation

**Reconciliation** minimises $(z-z_m)^T R^{-1}(z-z_m)$ subject to $Az=0$. It reports raw, reconciled and adjusted values, a chi-square test, a suspected gross error, and flows that cannot be observed.

**State observer.** A Kalman filter with six states: kiln heat shortfall, calcine offset, ore moisture bias, slag temperature offset, bin offset and slag nickel offset. Delayed laboratory results are used once, on release, against the model value at the sampling time. With all tags the six states are observable. Without calcine temperature and the heat-balance residual only four are, and the desk says so.

# 11. Residual learning

The learned quantity is kiln heat that was fired but not delivered, in MW. It is subtracted once from burner heat in the predictor. Mass, metal and slag are never overridden.

The training data come from a separate generator that the learner does not import: 26 ordered campaigns of 40 h with seal wear, rain and wind effects, and noisy metering. Fifteen train, five calibrate the intervals, and six later campaigns test.

| Model | All horizons | 1 h | 3 h | 6 h | Wet hours |
|---|---|---|---|---|---|
| Physics only | 2.004 | 1.998 | 2.000 | 2.021 | 2.938 |
| Persistence | 0.710 | 0.464 | 0.715 | 0.993 | 0.947 |
| Ridge | 0.303 | 0.284 | 0.290 | 0.362 | 0.403 |
| Boosted trees only (rejected) | 0.448 | 0.433 | 0.437 | 0.492 | 0.471 |
| Ridge + trees (in use) | 0.268 | 0.256 | 0.259 | 0.309 | 0.324 |

Mean absolute error in MW. Trees alone lose to ridge regression, because trees cannot extrapolate campaign age; that model was rejected. Coverage of the nominal 90% interval: 1 h: 89%; 2 h: 94%; 3 h: 91%; 4 h: 90%; 6 h: 84%.

These scores assume a perfect weather forecast for the target hour; with a real forecast the errors will be larger. The correction switches itself off when an input is missing, when the horizon leaves the training support, or when recent forecasts are worse than persistence. The model file is checked by digest and evaluated in NumPy; no pickle file is loaded.

# 12. Supervisory control

**Predictor.** Step responses identified by ± step tests on the simulator, 10-minute interval, 6 h horizon, three move blocks. The kiln residence time is 3.3 h, so a 2 h horizon would be too short.

**Objective.** Weighted squared band violations over three gain scenarios (0.75, 1.0 and 1.35), move penalties, small energy terms, and a terminal value on the surge bin so that the optimiser cannot save power by hoarding calcine. Bands are tightened by 20 to 30% per side for the two temperatures.

| Controlled variable | Unit | FeNi band | NPI band | Hard ceiling |
|---|---|---|---|---|
| Calcine discharge temperature | °C | 850 to 910 | 850 to 920 | 985 |
| Slag temperature | °C | 1545 to 1595 | 1590 to 1640 | 1700 |
| Surge bin inventory | t | 40 to 120 | 40 to 120 | none |
| Ni grade of alloy being made | % | 16 to 20 | 10 to 13 | none |
| Slag Ni (bulk) | % | 0 to 0.16 | 0 to 0.12 | none |

| Move | Software envelope at the reference size | Largest step per 10 min |
|---|---|---|
| `kiln_mw` | 38 to 58 | 1.0 |
| `ef_mw` | 22 to 38 | 1.0 |
| `carbon_tph` | 1.8 to 5.0 | 0.15 |
| `wet_tph` | 75 to 125 | 3.0 |

Only fuel and furnace power are enabled by default. The other two become available after their controllability has been checked.

**Checks before a move is shown.** Data quality, solver status, deadline, position and rate limits, power cap, and a second integration of the plan in a separate routine. On request, the first move is replayed on the full model. A failure at any point gives no move, a reason and a recovery condition.

## Trials on one hidden simulator

| Case | Policy | Calcine out of band, h | Calcine error, °C·h | Slag error, °C·h | Bin out of band, h | Ni made, t | kWh/t calcine | Fuel, GJ | Moves |
|---|---|---|---|---|---|---|---|---|---|
| Monsoon front | Fixed | 10.7 | 163 | 0 | 3.2 | 27.53 | 500 | 4263 | 0 |
| Monsoon front | Two PI loops | 0.0 | 0 | 0 | 0.0 | 28.36 | 483 | 4418 | 142 |
| Monsoon front | MPC, physics | 0.0 | 0 | 0 | 0.0 | 28.15 | 478 | 4434 | 71 |
| Monsoon front | MPC, residual model | 0.0 | 0 | 0 | 0.0 | 28.10 | 477 | 4437 | 62 |
| Wet ore, 32 to 40 % in 2 h | Fixed | 12.2 | 452 | 0 | 0.0 | 18.30 | 506 | 2852 | 0 |
| Wet ore, 32 to 40 % in 2 h | Two PI loops | 4.0 | 8 | 0 | 0.0 | 18.34 | 491 | 2975 | 94 |
| Wet ore, 32 to 40 % in 2 h | MPC, physics | 0.0 | 0 | 0 | 0.0 | 17.94 | 470 | 3005 | 58 |
| Wet ore, 32 to 40 % in 2 h | MPC, residual model | 0.0 | 0 | 0 | 0.0 | 17.94 | 470 | 3005 | 58 |
| Feed raised 12 % | Fixed | 11.7 | 994 | 0 | 6.3 | 18.28 | 505 | 2852 | 0 |
| Feed raised 12 % | Two PI loops | 7.2 | 175 | 25 | 6.2 | 18.86 | 502 | 3046 | 94 |
| Feed raised 12 % | MPC, physics | 0.0 | 0 | 0 | 0.3 | 19.46 | 464 | 3204 | 68 |
| Feed raised 12 % | MPC, residual model | 0.0 | 0 | 0 | 0.3 | 19.46 | 464 | 3204 | 68 |
| Power curtailed to 22 MW for 4 h | Fixed | 0.0 | 0 | 0 | 5.0 | 18.25 | 471 | 2852 | 0 |
| Power curtailed to 22 MW for 4 h | Two PI loops | 0.0 | 0 | 0 | 5.7 | 18.43 | 474 | 2865 | 94 |
| Power curtailed to 22 MW for 4 h | MPC, physics | 0.0 | 0 | 0 | 9.0 | 18.12 | 463 | 2871 | 73 |
| Power curtailed to 22 MW for 4 h | MPC, residual model | 0.0 | 0 | 0 | 9.0 | 18.11 | 463 | 2871 | 71 |
| Monsoon front, NPI | Fixed | 8.3 | 36 | 0 | 10.0 | 27.26 | 543 | 4171 | 0 |
| Monsoon front, NPI | Two PI loops | 3.7 | 22 | 0 | 0.0 | 28.55 | 526 | 4248 | 142 |
| Monsoon front, NPI | MPC, physics | 0.0 | 0 | 0 | 0.0 | 28.76 | 528 | 4264 | 87 |
| Monsoon front, NPI | MPC, residual model | 0.0 | 0 | 0 | 0.0 | 28.75 | 528 | 4266 | 96 |

**What this shows.** MPC keeps calcine and bin in band after a 12% feed increase, with 40% moisture ore and in the NPI monsoon case. Fixed set-points and PI do not. It ties with PI in the FeNi monsoon case. When furnace power is cut it holds the surge bin worse than fixed set-points. It uses more fuel than fixed set-points, and in the wet-ore case makes about 2% less nickel. The residual model improves the forecast but gives no measurable closed-loop gain. These are simulator results; they imply no plant gain.

# 13. Variables

| Group | Variables |
|---|---|
| Feed & dryer | Wet ore feed (`wet_tph`, t/h); Dry ore feed (`dry_tph`, t/h); Ore free moisture (wet basis) (`moisture_in`, %); Dryer discharge moisture (`moisture_out`, %); Dryer water removal (`evap_tph`, t/h); Hot-gas generator duty (`hgg_mw`, MW); Dryer gas inlet (`dryer_Tin`, °C); Dryer gas outlet (`dryer_Tout`, °C); Ore Ni (dry) (`ore_Ni`, %); Ore Fe (dry) (`ore_Fe`, %); Contained Ni in ore (`ni_feed_tph`, t/h) |
| Kiln | Total pyro fuel set-point (dryer + kiln) (`kiln_mw_sp`, MW); Kiln burner duty (LHV) (`burner_mw`, MW); Reductant fixed carbon (`carbon_tph`, t/h); Flux (CaO equivalent) (`flux_tph`, t/h); Kiln speed (`rpm`, rpm); Calcine discharge temperature (`calcine_T`, °C); Peak bed temperature (`bed_Tmax`, °C); Peak gas temperature (`gas_Tmax`, °C); Kiln off-gas temperature (`offgas_T`, °C); Calcine production (`calcine_tph`, t/h); Residual carbon in calcine (`calc_C`, %); Ni metallisation in calcine (`calc_Nimet`, %); Fe metallisation in calcine (`calc_Femet`, %); Fe(II) share of calcine Fe (`calc_Fe2`, %); Fe(III) share of calcine Fe (`calc_Fe3`, %); Oxygen removal from Ni+Fe oxides (`calc_Ored`, %); Free + bound water in calcine (`calc_LOI`, %); Kiln shell heat loss (`shell_mw`, MW); Peak shell temperature (`shell_Tmax`, °C); Peak kiln fill (`fill_max`, %); Mean solids residence (`res_h`, h); Gas velocity at feed end (`gas_v`, m/s); Off-gas CO (dry) (`og_CO`, %); Off-gas CO2 (dry) (`og_CO2`, %); Off-gas O2 (dry) (`og_O2`, %); Kiln dust carry-over (`dust_tph`, t/h); Drive load index (`torque_idx`, -); Dust bin inventory (`dustbin_t`, t); Unexplained kiln heat shortfall (`heat_resid`, MW) |
| Transfer | Calcine in transit (`transit_t`, t); Surge bin inventory (`bin_t`, t); Surge bin temperature (`bin_T`, °C); Furnace charge rate (`charge_tph`, t/h); Feed permitted by bin level (`holdback`, %) |
| Furnace | Furnace real power (metered) (`ef_mw`, MW); Smelting rate (`melt_tph`, t/h); Calcine bank (`bank_t`, t); Bank mean temperature (`bank_T`, °C); Slag temperature (`slag_T`, °C); Slag liquidus (provisional) (`liq_T`, °C); Slag superheat (`superheat`, °C); Metal temperature (`metal_T`, °C); Freeboard temperature (`freeboard_T`, °C); Slag viscosity (apparent) (`visc`, Pa.s); Slag conductivity (`cond`, S/m); Metal depth (`z_metal`, m); Slag depth (`z_slag`, m); Bank depth (`z_bank`, m); Slag inventory (`slag_inv`, t); Metal inventory (`metal_inv`, t); Floating char (`char_kg`, kg); Electrode current (`I_kA`, kA); Power factor (`pf`, -); Apparent power (`mva`, MVA); Phase resistance (`R_mohm`, mOhm); Arc share of power (`arc_pct`, %); Freeze lining (`freeze_mm`, mm); Sidewall heat loss (`q_side`, MW); Roof heat loss (`q_roof`, MW); Hearth heat loss (`q_hearth`, MW); Hearth hot-face (`hearth_T`, °C); Droplet settling time (`settle_min`, min) |
| Metal | Metal bath Ni (`m_Ni`, %); Metal bath Fe (`m_Fe`, %); Metal bath Co (`m_Co`, %); Metal bath C (`m_C`, %); Metal bath Si (`m_Si`, %); Metal bath Cr (`m_Cr`, %); Metal bath P (`m_P`, %); Metal bath S (`m_S`, %); Ni grade of alloy being made (`make_grade`, %); Alloy make rate (`alloy_tph`, t/h); Contained Ni make rate (`ni_tph`, t/h) |
| Slag | Slag SiO2 (`s_SiO2`, %); Slag MgO (`s_MgO`, %); Slag Fe as FeO (`s_FeO`, %); Slag Al2O3 (`s_Al2O3`, %); Slag CaO (`s_CaO`, %); Slag Cr2O3 (`s_Cr2O3`, %); Slag Ni (bulk) (`s_Ni`, %); Slag Ni dissolved (`s_Nidis`, %); Slag Ni entrained (`s_Nient`, %); Slag SiO2/MgO (`s_SM`, -); Slag make rate (`slag_tph`, t/h) |
| KPI | Ni recovery to alloy (make basis) (`rec_inst`, %); Electricity per t calcine smelted (`kwh_t_calc`, kWh/t); Electricity per t contained Ni made (`kwh_t_ni`, kWh/t); Fuel per t dry ore (LHV) (`gj_t_dry`, GJ/t); Direct CO2 (`co2_tph`, t/h); Direct CO2 per t contained Ni (`co2_t_ni`, t/t); SO2 at stack (no desulphurisation) (`so2_kgph`, kg/h) |
| Cumulative | Dry ore fed (`c_ore_dry`, t); Calcine made (`c_calcine`, t); Slag tapped (`c_slag`, t); Alloy tapped (`c_metal`, t); Contained Ni tapped (`c_ni`, t); Electricity used (`c_mwh`, MWh); Direct CO2 (`c_co2`, t) |
| Closure | Mass balance residual (`res_mass`, rel); Worst element residual (`res_elem`, rel); Energy balance residual (`res_energy`, rel) |

# 14. Assumptions register

| Assumption | Status | Evidence needed |
|---|---|---|
| Thermochemical values | Literature, unverified | Licensed database |
| Kiln rate constants, gas-film burn-off | Fitted to published pre-reduction targets on 24 cells | TGA, tube furnace and kiln profile data |
| Heat-transfer factors, false air | Assumed | Shell scans, gas analyses, seal survey |
| Peclet number 32, gas-to-bed coefficient 0.40 | Assumed; no laterite measurement found | Tracer test, gas and bed temperature profile |
| Slag liquidus ±40 °C | Provisional shape; published slopes disagree | Assessed phase data or measurements on site slag |
| Slag conductivity and viscosity | Published correlation, 7 to 17% FeO | Measurements on site slag |
| Slag–metal constant 190, entrained metal | Fitted to ten published smelters | Paired tap assays, magnetic separation of slag |
| Bath contact factor 0.47 | Set to give a 40% arc share | Electrode dip test |
| CO stirring exponent 1/3 | Assumed | Slag and bank temperatures at two reduction levels |
| Settling time, bank coverage | Assumed | Slag assays by depth, level measurements |
| C, Si, Cr windows | Shaped by published alloys | Tap assays |
| Arc share and bath resistance | Simplified circuit | Electrode and transformer data |
| Targets, limits, slew rates | Synthetic | Signed site limits |

Not modelled: electrode control dynamics, detailed bath flow, bed segregation, ring growth over time, furnace gas reuse, NOx, slag foaming and gas eruptions.

# 15. Calibration procedure

1. Collect the data pack; templates and a row check are on the **Data pack** screen.
2. Reconcile weights and assays. Resolve gross errors before fitting.
3. Fit false air and heat-transfer factors to gas analyses and shell scans.
4. Fit the Peclet number to a tracer test, then drying and dehydroxylation, then reduction and carbon burn-off to calcine assays.
5. Fit furnace losses to cooling-water and energy meters, then exchange and settling to paired taps.
6. Freeze parameters that the data cannot identify.
7. Test on blind campaigns. Report bias, error and interval coverage by ore type.
8. Re-identify the predictor, retrain the residual model and repeat every trial.

# 16. Who may change what

| Change | Who proposes | Who approves | How to undo |
|---|---|---|---|
| Scenario inputs | Metallurgist | none needed | Reset or load a saved set-up |
| Controller targets | Metallurgist | Production lead | Restore the previous version |
| Limits and slew rates | Process engineer | Process and controls, signed | Restore the signed table |
| Physics parameters | Process engineer | Technical authority | Deploy the previous release |
| Residual model | Data engineer | Model review | Deploy the previous model file |
| Advisory mode | Site management | Formal site approval | Set `TWIN_MODE` to `SIMULATION` |

# 17. Plant network and security

![Trust boundaries, identity, buffering and network loss](img/architecture.png)

Keep control and safety local. Data should flow one way, from historian to a replica in a demilitarised zone, to the twin, to the desk. Loss of any part of this chain must leave local control unaffected.

| Zone | Contains | Rule |
|---|---|---|
| Control | DCS, PLC, electrode regulator, burner management, interlocks | The twin has no account, route or driver here |
| Operations | Historian | Sends a read-only copy outward |
| Demilitarised zone | Buffered replica | No inbound connection to control |
| Twin | Service and database | Role-based keys, rate limits, audit chain |
| Office | Operator desk in a browser | HTTPS, no secrets in the page |

The historian adapter is not included. The import templates define its contract. A public cloud is suitable for the synthetic demonstration only.

# 18. Hazard review checklist

The twin protects nothing. Existing procedures and safety systems come first. Before any trial the site should review at least:

- water or wet calcine entering the furnace, and gas release from it;
- carbon monoxide in off-gas ducts, and loss of draught;
- slag superheat, freeze lining loss and taphole condition;
- cooling water loss and leaks;
- electrode breakage and arc exposure;
- kiln shell hot spots, ring falls and burner trips;
- people relying on a stale or wrong forecast.

# 19. Any future closed loop

Actuation is a separate plant project: management of change, hazard analysis, local DCS implementation, independent permissives, operator takeover, failover tests, hardware-in-the-loop tests and approved commissioning. No result in this document grants that authority. The separate *Closed-loop control engineering specification* lists what such a project must deliver.

# 20. Release gates

| Gate | State |
|---|---|
| 1. Software demonstration | Passed in the test environment |
| 2. Offline identification on plant data | Blocked: needs the data pack |
| 3. Shadow trial | Not started |
| 4. Supervised advisory trial | Not started; the software refuses this mode without an approval reference |
| 5. Actuation | Out of scope |

# Appendix A. Species matrix

57 species. The atoms column is the row of the element matrix used by every reaction test.

| Species | Phase | Molar mass, kg/kmol | Atoms |
|---|---|---|---|
| liquid water | solids stream | 18.02 | H2 O1 |
| FeOOH | solids stream | 88.85 | H1 O2 Fe1 |
| Fe2O3 | solids stream | 159.69 | O3 Fe2 |
| Fe3O4 | solids stream | 231.53 | O4 Fe3 |
| FeO | solids stream | 71.84 | O1 Fe1 |
| Fe | solids stream | 55.84 | Fe1 |
| NiO | solids stream | 74.69 | O1 Ni1 |
| Ni | solids stream | 58.69 | Ni1 |
| CoO | solids stream | 74.93 | O1 Co1 |
| Co | solids stream | 58.93 | Co1 |
| serpentine Mg3Si2O5(OH)4 | solids stream | 277.11 | H4 O9 Mg3 Si2 |
| Mg2SiO4 | solids stream | 140.69 | O4 Mg2 Si1 |
| MgSiO3 | solids stream | 100.39 | O3 Mg1 Si1 |
| SiO2 | solids stream | 60.08 | O2 Si1 |
| MgO | solids stream | 40.30 | O1 Mg1 |
| CaCO3 | solids stream | 100.09 | C1 O3 Ca1 |
| MgCO3 | solids stream | 84.31 | C1 O3 Mg1 |
| CaO | solids stream | 56.08 | O1 Ca1 |
| Al2O3 | solids stream | 101.96 | O3 Al2 |
| Cr2O3 | solids stream | 151.99 | O3 Cr2 |
| MnO | solids stream | 70.94 | O1 Mn1 |
| TiO2 | solids stream | 79.86 | O2 Ti1 |
| P2O5 | solids stream | 141.94 | O5 P2 |
| S | solids stream | 32.06 | S1 |
| C | solids stream | 12.01 | C1 |
| coal volatiles C5H8O2 | solids stream | 100.12 | H8 C5 O2 |
| unresolved solid | solids stream | 100.00 | X1 |
| FeO_l | slag | 71.84 | O1 Fe1 |
| Fe2O3_l | slag | 159.69 | O3 Fe2 |
| NiO_l | slag | 74.69 | O1 Ni1 |
| CoO_l | slag | 74.93 | O1 Co1 |
| SiO2_l | slag | 60.08 | O2 Si1 |
| MgO_l | slag | 40.30 | O1 Mg1 |
| CaO_l | slag | 56.08 | O1 Ca1 |
| Al2O3_l | slag | 101.96 | O3 Al2 |
| Cr2O3_l | slag | 151.99 | O3 Cr2 |
| MnO_l | slag | 70.94 | O1 Mn1 |
| TiO2_l | slag | 79.86 | O2 Ti1 |
| P2O5_l | slag | 141.94 | O5 P2 |
| S_l | slag | 32.06 | S1 |
| unresolved in slag | slag | 100.00 | X1 |
| Fe_m | alloy | 55.84 | Fe1 |
| Ni_m | alloy | 58.69 | Ni1 |
| Co_m | alloy | 58.93 | Co1 |
| C_m | alloy | 12.01 | C1 |
| Si_m | alloy | 28.09 | Si1 |
| Cr_m | alloy | 52.00 | Cr1 |
| P_m | alloy | 30.97 | P1 |
| S_m | alloy | 32.06 | S1 |
| N2 | gas | 28.01 | N2 |
| O2 | gas | 32.00 | O2 |
| CO | gas | 28.01 | C1 O1 |
| CO2 | gas | 44.01 | C1 O2 |
| H2 | gas | 2.02 | H2 |
| H2O | gas | 18.02 | H2 O1 |
| CH4 | gas | 16.04 | H4 C1 |
| SO2 | gas | 64.06 | O2 S1 |

# Appendix B. State vector

| Unit | States | Count for one line |
|---|---|---|
| Dryer | Amount of each species, enthalpy | 57 + 1 |
| Kiln | In each cell: amount of each species, enthalpy, five wall temperatures | 24 × (57 + 1 + 5) |
| Transfer queue | Amounts, enthalpy, entry time and exit time of each lot | varies with delay |
| Surge bin, dust bin, gas duct | Amounts and enthalpy | 3 × (57 + 1) |
| Furnace bank, slag, metal, freeze lining | Amounts and enthalpy | 4 × (57 + 1) |
| Furnace lining | Six hearth and three sidewall temperatures | 9 |
| Taps | Open or closed, amount withdrawn, event number | per taphole |

Temperature is solved from enthalpy; it is never integrated separately. Kiln gas is quasi-steady: it crosses the kiln in seconds, far faster than the bed changes.

# Appendix C. Numerical method and errors

| Topic | Choice | Reason |
|---|---|---|
| Time integration | Fixed step, 30 s by default, with implicit limits on fast reactions | Repeatable runs and a bounded solve time |
| Temperature from enthalpy | Newton, limited to 200 to 4000 K | Heat content rises steadily with temperature |
| Gas march | Cell by cell from burner to feed end | Follows gas flow |
| Failed step | Roll back, halve the step, up to four times, then stop with a message | No silent repair |
| Steady-state check | Separate algebraic balance | Independent of the dynamic code |
| Optimiser | SLSQP in SciPy (BSD licence) | Small smooth problem, about 10 ms per solve |
| Blend search | HiGHS linear programme through SciPy (MIT licence) | Exact optimum or a proven infeasibility |

The time step is tested. The mesh is tested for a bounded spread, not for full convergence (section 6.2). Errors return a code, a message and a suggested correction.

**Control interval.** Ten minutes is one twentieth of the kiln residence time, and close to the time needed for a reliable average of fuel and bin weight. The 6 h horizon covers the kiln, the transfer delay and the slower furnace response.

**Reaction degeneracy.** The enabled reactions are not all independent. In the kiln 16 of 21 are independent, in the furnace 11 of 15. CO and hydrogen reduction of the same oxide, for example, differ only by the water-gas shift. This does not affect the balances, because each reaction conserves atoms by itself and rates come from kinetics, not from a fit of reaction extents. It does mean that individual extents cannot be recovered from plant assays alone. A test fixes these counts so that a change is noticed. Steam gasification, water-gas shift and hydrogen reduction of FeO and CoO are stored but not enabled.

**Identifiability.** These groups cannot be separated with normal plant tags and must be fixed or tested for: seal air against shell loss; gas emissivity against convection factor; settling time against slag-metal exchange; hearth against sidewall loss.

# Appendix D. Model card: kiln heat residual v1

| Item | Statement |
|---|---|
| Purpose | Estimate heat fired but not delivered to the kiln, 1 to 6 h ahead |
| Type | Ridge regression plus boosted trees on what ridge leaves; evaluated in NumPy |
| Data | 26 synthetic campaigns of 40 h from a separate generator |
| Inputs | Last released residual, filtered rain, wind, ambient temperature, campaign age, horizon, burner heat, moisture |
| Weather | Needs a forecast for the target hour. The test scores use the true weather, so real accuracy will be lower by the weather forecast error |
| Known weakness | Never seen plant data. Six-hour interval coverage is 84%, below the nominal 90% |
| Not for | Safety, compliance or any use without the physics model |
| Switches off when | Input missing, outside training support, or worse than persistence |
| Retrain | After any change of physics release, burner, seals or metering |

# Appendix E. Scenario catalogue

| Scenario | Disturbance |
|---|---|
| Base case | No disturbance |
| Wet-season moisture ramp | Ore moisture 32 to 40 % in 2 h |
| Low Ni with high Fe | Ni 1.8 to 1.5 %, Fe 17 to 21 % |
| Mineral host change, same assay | Ni moves into silicate (garnierite-rich) |
| Coarser feed | +25 mm fraction 25 to 60 % |
| Lower fixed carbon, same coal rate | Reductant fixed carbon 62 to 52 % |
| Cold calcine delay | Transfer delay 20 to 75 min |
| Power curtailment | 22 MW cap for 4 h |
| Higher shell loss | Kiln shell loss x2.2 |
| Accretion ring | 0.35 m ring near the hot zone |
| Dust return stops | Agglomerator down: dust accumulates |
| Surge bin fills | Feed 118 t/h with power held at 28 MW |
| Late metal tap | Metal tap held for 5 h |
| Calcine thermocouple missing | Critical input lost from 2 h to 4 h |
| CO analyser drift | Secondary signal drifts 0.4 %/h |
| Failed bin weigher | Critical input lost from 2 h |
| Stale messages | Burner meter frozen from 2 h to 3 h |
| Thermal runaway request | Fuel driven to 57 MW against the ceiling |
| Solver timeout | Solver misses its deadline for 60 min |
| Worn seals | False air x3 |

# References

Titles that begin with "Topic" describe the paper; the exact title is on the linked page. "Second-hand" means the figure comes from the research review and the original was not opened.

1. Warner et al. (2006). [JOM world nonferrous smelter survey, Part III: Nickel: Laterite](https://www.pyrometallurgy.co.za/Mintek/Files/2006JOMLateriteSurvey.pdf). JOM 58(4), 11-20. DOI [10.1007/s11837-006-0209-3](https://doi.org/10.1007/s11837-006-0209-3) (not checked separately). Access: read in part.
2. K.-D. Lee, W.-G. Seo, A. Gupta, S.-H. Choi (2025). [Effect of Composition and Temperature on the Viscosity and Electrical Conductivity of Ferronickel Slags](https://www.mdpi.com/2075-4701/15/11/1237). Metals 15(11), 1237. DOI [10.3390/met15111237](https://doi.org/10.3390/met15111237). Access: read in part.
3. G. Rath, J. Kunze, R. Degel. [Status Report on Pyrometallurgical Ferronickel Production](https://www.pyrometallurgy.co.za/InfaconIX/174-Rath.pdf). INFACON IX, from p. 174. No DOI found. Access: read in part.
4. Walker et al. (2010). [Topic: High-power shielded-arc ferronickel furnaces](https://www.pyrometallurgy.co.za/InfaconXII/681-Walker.pdf). INFACON XII, Helsinki, from p. 681. No DOI found. Access: second-hand.
5. Rodd et al. (2010). [Topic: 94 MW ferronickel furnace](https://www.pyro.co.za/InfaconXII/697-Rodd.pdf). INFACON XII, Helsinki, from p. 697. No DOI found. Access: read in part.
6. Wei et al. (2020). [Energy Consumption and Greenhouse Gas Emissions of Nickel Products](https://www.mdpi.com/1996-1073/13/21/5664). Energies 13(21), 5664. DOI [10.3390/en13215664](https://doi.org/10.3390/en13215664). Access: read in part.
7. M.Y. Solar, I. Candy, B. Wasmund (2008). [Selection of optimum ferronickel grade for smelting nickel laterites](https://store.cim.org/en/selection-of-optimum-ferronickel-grade-for-smelting-nickel-laterites). CIM Bulletin 3(2). No DOI found. Access: abstract only.
8. Chen, Jak, Hayes (2005). [Topic: Phase equilibria in the MgO-FeO-SiO2 system at iron saturation](https://www.jstage.jst.go.jp/article/isijinternational/45/6/45_6_791/_pdf). ISIJ International 45(6), 791. No DOI found. Access: second-hand.
9. See publisher page (2016). [Melting Behaviour of Ferronickel Slags](https://link.springer.com/article/10.1007/s11837-016-2140-6). JOM. DOI [10.1007/s11837-016-2140-6](https://doi.org/10.1007/s11837-016-2140-6). Access: second-hand.
10. Jak, Hayes (2010). [Topic: Phase equilibria in FeO-SiO2-MgO-Al2O3 ferronickel slags](https://www.pyrometallurgy.co.za/InfaconXII/631-Jak.pdf). INFACON XII, 631-639. No DOI found. Access: second-hand.
11. Trittschack et al. (2012). [Topic: Serpentine dehydroxylation kinetics](https://www.degruyterbrill.com/document/doi/10.2138/am.2012.3952/html). American Mineralogist. DOI [10.2138/am.2012.3952](https://doi.org/10.2138/am.2012.3952). Access: abstract only.
12. D.R. Swinbourne (2014). [Topic: Computational thermodynamics model of ferronickel smelting](https://journals.sagepub.com/doi/10.1179/1743285514Y.0000000056). Mineral Processing and Extractive Metallurgy 123(3), 127-140. DOI [10.1179/1743285514Y.0000000056](https://doi.org/10.1179/1743285514Y.0000000056). Access: abstract only.
13. Park et al. (2011). [Topic: Nickel distribution between Fe-Ni alloy and MgO-SiO2-FeO slag](https://onlinelibrary.wiley.com/doi/10.1002/srin.201000151). steel research international 82(4), 415. DOI [10.1002/srin.201000151](https://doi.org/10.1002/srin.201000151). Access: abstract only.
14. Li, Tsukihashi (2001). [Topic: Distribution of nickel between FeOx-MgO-SiO2 slag and alloy](https://www.jstage.jst.go.jp/article/isijinternational1989/41/11/41_11_1303/_article). ISIJ International 41(11), 1303. DOI [10.2355/isijinternational.41.1303](https://doi.org/10.2355/isijinternational.41.1303) (not checked separately). Access: abstract only.
15. Kim, Huh, Min (2014). [Topic: Sulphide capacity of MgO-SiO2-FeO slags with Fe-Ni alloy](https://link.springer.com/article/10.1007/s11663-013-9994-6). Metallurgical and Materials Transactions B 45, 889. DOI [10.1007/s11663-013-9994-6](https://doi.org/10.1007/s11663-013-9994-6). Access: abstract only.
16. Li et al. (2018). [Kinetics of Reduction of Low-Grade Nickel Laterite Ore Using Carbon Monoxide](https://link.springer.com/article/10.1007/s11663-018-1367-8). Metallurgical and Materials Transactions B. DOI [10.1007/s11663-018-1367-8](https://doi.org/10.1007/s11663-018-1367-8). Access: abstract only.
17. See publisher page (2024). [Topic: Laterite reduction by hydrogen in a micro-fluidised bed](https://www.sciencedirect.com/science/article/abs/pii/S0360319924055095). International Journal of Hydrogen Energy. No DOI found. Access: abstract only.
18. See publisher page (2026). [Topic: Coupled kinetics and one-dimensional kiln model for limonitic and saprolitic laterites](https://link.springer.com/article/10.1007/s11837-026-08848-8). JOM. DOI [10.1007/s11837-026-08848-8](https://doi.org/10.1007/s11837-026-08848-8). Access: second-hand.
19. See publisher page (2026). [Topic: Ring formation in a 5.5 x 131 m kiln for nickel laterite](https://www.mdpi.com/2075-4701/16/5/545). Metals 16(5), 545. DOI [10.3390/met16050545](https://doi.org/10.3390/met16050545) (not checked separately). Access: abstract only.
20. J.M. Romero, Y.S. Pardo, M. Parra, A. De J. Castillo, H. Maury, L. Corredor, I. Sanchez, B. Rueda, A. Gonzalez-Quiroga (2022). [Improving the rotary kiln-electric furnace process for ferronickel production: Data analytics-based assessment of dust insufflation into the rotary kiln flame](https://doaj.org/article/981081f2143f4324823d24a2a0caff5b). Alexandria Engineering Journal. No DOI found. Access: abstract only.
21. METU thesis. [Optimization of ferronickel production from Sivrihisar nickel laterite ore](https://etd.lib.metu.edu.tr/upload/12617272/index.pdf). Middle East Technical University, Ankara. No DOI found. Access: abstract only.
22. Gorog, Adams, Brimacombe (1982). [Regenerative heat transfer in rotary kilns](https://ui.adsabs.harvard.edu/abs/1982MTB....13..153G/abstract). Metallurgical Transactions B 13, 153. DOI [10.1007/BF02664572](https://doi.org/10.1007/BF02664572) (not checked separately). Access: abstract only.
23. Liu, Specht (2006). [Mean residence time and hold-up of solids in rotary kilns](https://www.sciencedirect.com/science/article/abs/pii/S0009250906002429). Chemical Engineering Science. No DOI found. Access: abstract only.
24. Mintek authors (2015). [Topic: One-dimensional rotary kiln model](https://www.saimm.co.za/Journal/v115n05p419.pdf). Journal of the SAIMM 115(5), 419. No DOI found. Access: second-hand.
25. See publisher page (2022). [Large- and Particle-Scale Energy Assessment of Reduction Roasting of Nickel Laterite Ore for Ferronickel Production via the RKEF Process](https://www.researchgate.net/publication/360428269_Large-_and_Particle-Scale_Energy_Assessment_of_Reduction_Roasting_of_Nickel_Laterite_Ore_for_Ferronickel_Production_via_the_Rotary_Kiln-Electric_Furnace_Process). see link. No DOI found. Access: abstract only.
26. N. Voermann, T. Gerritsen, I. Candy, F. Stober, A. Matyas. [Developments in Furnace Technology for Ferro-Nickel Production](https://www.researchgate.net/publication/229035027_Developments_in_Furnace_Technology_for_Ferro-Nickel_Production). INFACON X. No DOI found. Access: abstract only.
27. Janzen et al. (2004). [Topic: Furnace power and feed control at a ferronickel smelter](https://www.pyrometallurgy.co.za/InfaconX/064.pdf). INFACON X, paper 064. No DOI found. Access: second-hand.
28. Hundermark, Nelson (2017). [Topic: Scale-up of ferronickel furnaces](https://link.springer.com/article/10.1007/s11837-016-2156-y). JOM 69, 335. DOI [10.1007/s11837-016-2156-y](https://doi.org/10.1007/s11837-016-2156-y). Access: abstract only.
29. See publisher page (2017). [Ferronickel Slag Uses and Environment](https://www.researchgate.net/publication/320960603_Ferronickel_Slag_Uses_and_Environment). see link. No DOI found. Access: abstract only.
30. Keskinkilic (2019). [Nickel Laterite Smelting Processes and Some Examples of Recent Possible Modifications to the Conventional Route](https://www.academia.edu/45231932/Nickel_Laterite_Smelting_Processes_and_Some_Examples_of_Recent_Possible_Modifications_to_the_Conventional_Route). see link. No DOI found. Access: second-hand.
31. Erasmus (2015). [Topic: Limonite smelting paper](https://www.pyro.co.za/InfaconXIV/210-Erasmus.pdf). INFACON XIV, from p. 210. No DOI found. Access: second-hand.
