"""Build config/literature.json: published ranges, what changed because of them, and the reference list with access and DOI status."""
import json
# access: F full text read, P part read through an extract, A abstract or search extract, S quoted from the research review only
# doi_check: page = DOI seen on or in the address of the publisher page; review = DOI as given in the research review, not resolved separately
R=[
("warner2006","Warner et al.","2006","JOM world nonferrous smelter survey, Part III: Nickel: Laterite","JOM 58(4), 11-20","10.1007/s11837-006-0209-3","https://www.pyrometallurgy.co.za/Mintek/Files/2006JOMLateriteSurvey.pdf","P","review"),
("lee2025","K.-D. Lee, W.-G. Seo, A. Gupta, S.-H. Choi","2025","Effect of Composition and Temperature on the Viscosity and Electrical Conductivity of Ferronickel Slags","Metals 15(11), 1237","10.3390/met15111237","https://www.mdpi.com/2075-4701/15/11/1237","P","page"),
("rath","G. Rath, J. Kunze, R. Degel","","Status Report on Pyrometallurgical Ferronickel Production","INFACON IX, from p. 174","","https://www.pyrometallurgy.co.za/InfaconIX/174-Rath.pdf","P",""),
("walker2010","Walker et al.","2010","[Topic: High-power shielded-arc ferronickel furnaces]","INFACON XII, Helsinki, from p. 681","","https://www.pyrometallurgy.co.za/InfaconXII/681-Walker.pdf","S",""),
("rodd2010","Rodd et al.","2010","[Topic: 94 MW ferronickel furnace]","INFACON XII, Helsinki, from p. 697","","https://www.pyro.co.za/InfaconXII/697-Rodd.pdf","P",""),
("wei2020","Wei et al.","2020","Energy Consumption and Greenhouse Gas Emissions of Nickel Products","Energies 13(21), 5664","10.3390/en13215664","https://www.mdpi.com/1996-1073/13/21/5664","P","page"),
("solar2008","M.Y. Solar, I. Candy, B. Wasmund","2008","Selection of optimum ferronickel grade for smelting nickel laterites","CIM Bulletin 3(2)","","https://store.cim.org/en/selection-of-optimum-ferronickel-grade-for-smelting-nickel-laterites","A",""),
("chen2005","Chen, Jak, Hayes","2005","[Topic: Phase equilibria in the MgO-FeO-SiO2 system at iron saturation]","ISIJ International 45(6), 791","","https://www.jstage.jst.go.jp/article/isijinternational/45/6/45_6_791/_pdf","S",""),
("jom2016","See publisher page","2016","Melting Behaviour of Ferronickel Slags","JOM","10.1007/s11837-016-2140-6","https://link.springer.com/article/10.1007/s11837-016-2140-6","S","page"),
("jak2010","Jak, Hayes","2010","[Topic: Phase equilibria in FeO-SiO2-MgO-Al2O3 ferronickel slags]","INFACON XII, 631-639","","https://www.pyrometallurgy.co.za/InfaconXII/631-Jak.pdf","S",""),
("trittschack2012","Trittschack et al.","2012","[Topic: Serpentine dehydroxylation kinetics]","American Mineralogist","10.2138/am.2012.3952","https://www.degruyterbrill.com/document/doi/10.2138/am.2012.3952/html","A","page"),
("swinburne2014","D.R. Swinbourne","2014","[Topic: Computational thermodynamics model of ferronickel smelting]","Mineral Processing and Extractive Metallurgy 123(3), 127-140","10.1179/1743285514Y.0000000056","https://journals.sagepub.com/doi/10.1179/1743285514Y.0000000056","A","page"),
("park2011","Park et al.","2011","[Topic: Nickel distribution between Fe-Ni alloy and MgO-SiO2-FeO slag]","steel research international 82(4), 415","10.1002/srin.201000151","https://onlinelibrary.wiley.com/doi/10.1002/srin.201000151","A","page"),
("li2001","Li, Tsukihashi","2001","[Topic: Distribution of nickel between FeOx-MgO-SiO2 slag and alloy]","ISIJ International 41(11), 1303","10.2355/isijinternational.41.1303","https://www.jstage.jst.go.jp/article/isijinternational1989/41/11/41_11_1303/_article","A","review"),
("kim2014","Kim, Huh, Min","2014","[Topic: Sulphide capacity of MgO-SiO2-FeO slags with Fe-Ni alloy]","Metallurgical and Materials Transactions B 45, 889","10.1007/s11663-013-9994-6","https://link.springer.com/article/10.1007/s11663-013-9994-6","A","page"),
("li2018","Li et al.","2018","Kinetics of Reduction of Low-Grade Nickel Laterite Ore Using Carbon Monoxide","Metallurgical and Materials Transactions B","10.1007/s11663-018-1367-8","https://link.springer.com/article/10.1007/s11663-018-1367-8","A","page"),
("h22024","See publisher page","2024","[Topic: Laterite reduction by hydrogen in a micro-fluidised bed]","International Journal of Hydrogen Energy","","https://www.sciencedirect.com/science/article/abs/pii/S0360319924055095","A",""),
("jom2026","See publisher page","2026","[Topic: Coupled kinetics and one-dimensional kiln model for limonitic and saprolitic laterites]","JOM","10.1007/s11837-026-08848-8","https://link.springer.com/article/10.1007/s11837-026-08848-8","S","page"),
("metals2026","See publisher page","2026","[Topic: Ring formation in a 5.5 x 131 m kiln for nickel laterite]","Metals 16(5), 545","10.3390/met16050545","https://www.mdpi.com/2075-4701/16/5/545","A","review"),
("romero2022","J.M. Romero, Y.S. Pardo, M. Parra, A. De J. Castillo, H. Maury, L. Corredor, I. Sanchez, B. Rueda, A. Gonzalez-Quiroga","2022","Improving the rotary kiln-electric furnace process for ferronickel production: Data analytics-based assessment of dust insufflation into the rotary kiln flame","Alexandria Engineering Journal","","https://doaj.org/article/981081f2143f4324823d24a2a0caff5b","A",""),
("metu","METU thesis","","Optimization of ferronickel production from Sivrihisar nickel laterite ore","Middle East Technical University, Ankara","","https://etd.lib.metu.edu.tr/upload/12617272/index.pdf","A",""),
("gorog1982","Gorog, Adams, Brimacombe","1982","Regenerative heat transfer in rotary kilns","Metallurgical Transactions B 13, 153","10.1007/BF02664572","https://ui.adsabs.harvard.edu/abs/1982MTB....13..153G/abstract","A","review"),
("liu2006","Liu, Specht","2006","Mean residence time and hold-up of solids in rotary kilns","Chemical Engineering Science","","https://www.sciencedirect.com/science/article/abs/pii/S0009250906002429","A",""),
("mintek2015","Mintek authors","2015","[Topic: One-dimensional rotary kiln model]","Journal of the SAIMM 115(5), 419","","https://www.saimm.co.za/Journal/v115n05p419.pdf","S",""),
("cmkiln2022","See publisher page","2022","Large- and Particle-Scale Energy Assessment of Reduction Roasting of Nickel Laterite Ore for Ferronickel Production via the RKEF Process","see link","","https://www.researchgate.net/publication/360428269_Large-_and_Particle-Scale_Energy_Assessment_of_Reduction_Roasting_of_Nickel_Laterite_Ore_for_Ferronickel_Production_via_the_Rotary_Kiln-Electric_Furnace_Process","A",""),
("voermann","N. Voermann, T. Gerritsen, I. Candy, F. Stober, A. Matyas","","Developments in Furnace Technology for Ferro-Nickel Production","INFACON X","","https://www.researchgate.net/publication/229035027_Developments_in_Furnace_Technology_for_Ferro-Nickel_Production","A",""),
("janzen","Janzen et al.","2004","[Topic: Furnace power and feed control at a ferronickel smelter]","INFACON X, paper 064","","https://www.pyrometallurgy.co.za/InfaconX/064.pdf","S",""),
("hundermark2017","Hundermark, Nelson","2017","[Topic: Scale-up of ferronickel furnaces]","JOM 69, 335","10.1007/s11837-016-2156-y","https://link.springer.com/article/10.1007/s11837-016-2156-y","A","page"),
("larco","See publisher page","2017","Ferronickel Slag Uses and Environment","see link","","https://www.researchgate.net/publication/320960603_Ferronickel_Slag_Uses_and_Environment","A",""),
("keskin2019","Keskinkilic","2019","Nickel Laterite Smelting Processes and Some Examples of Recent Possible Modifications to the Conventional Route","see link","","https://www.academia.edu/45231932/Nickel_Laterite_Smelting_Processes_and_Some_Examples_of_Recent_Possible_Modifications_to_the_Conventional_Route","S",""),
("erasmus","Erasmus","2015","[Topic: Limonite smelting paper]","INFACON XIV, from p. 210","","https://www.pyro.co.za/InfaconXIV/210-Erasmus.pdf","S",""),
]
KEY="id authors year title source doi url access doi_check".split()
refs=[dict(zip(KEY,r)) for r in R]
I=lambda **k:k
items=[
I(group="Kiln",name="Calcine discharge temperature",unit="°C",low=700,high=1050,series="calcine_T",refs=["warner2006"],note="Survey plants with electric furnaces."),
I(group="Kiln",name="Iron reduced to Fe(II) in calcine",unit="%",low=80,high=85,tol=5,series="calc_Fe2",refs=["rath"],note="Stated target for good practice. Changes quickly with calcine temperature."),
I(group="Kiln",name="Nickel metallised in calcine",unit="%",low=15,high=25,series="calc_Nimet",refs=["rath","romero2022"],note="A second source gives up to 40%."),
I(group="Kiln",name="Kiln dust",unit="% of dry feed",low=3,high=25,series="dust_tph",per="dry_tph",refs=["warner2006","romero2022"],note="Survey: typically 10 to 20%. One plant reports about 7% of fresh ore."),
I(group="Furnace",name="Slag temperature",unit="°C",low=1550,high=1650,series="slag_T",refs=["warner2006","rath"],note="Ferronickel furnaces in the survey."),
I(group="Furnace",name="Metal temperature",unit="°C",low=1350,high=1550,series="metal_T",refs=["warner2006"],note="Stated target elsewhere: 1,450 to 1,480 °C."),
I(group="Furnace",name="Slag superheat",unit="°C",low=50,high=300,series="superheat",refs=["rath","jom2016"],note="At least 50 °C above liquidus."),
I(group="Furnace",name="Arc share of power",unit="%",low=0,high=40,tol=8,series="arc_pct",refs=["rath"],note="Up to 40% in existing smelters, up to 70% expected in future ones. Set by the bath contact factor."),
I(group="Furnace",name="Roof heat flux",unit="kW/m²",low=7,high=10,tol=1,series="q_roof",perhearth=1,refs=["walker2010"],note="Quoted from the research review; the paper could not be reopened to confirm."),
I(group="Furnace",name="Hearth heat flux",unit="kW/m²",low=2.3,high=2.3,tol=.5,series="q_hearth",perhearth=1,refs=["walker2010"],note="Quoted from the research review."),
I(group="Furnace",name="Electricity",unit="kWh/t calcine",low=379,high=620,series="kwh_t_calc",refs=["warner2006","wei2020"],note="Survey range; a separate study gives 380 to 620."),
I(group="Slag and metal",name="Nickel partition, %Ni alloy / %Ni slag",unit="",low=170,high=264,series="m_Ni",ratio="s_Ni",refs=["warner2006"],note="Ten smelters, leaving out one limonitic plant at 100."),
I(group="Slag and metal",name="Nickel recovery",unit="%",low=87,high=98,series="rec_inst",refs=["warner2006","wei2020"],note=""),
I(group="Slag and metal",name="Slag conductivity",unit="S/m",low=80,high=125,series="cond",refs=["lee2025"],note="Measured correlation evaluated for 7 to 17% FeO at 1,550 to 1,600 °C. The model now uses it."),
I(group="Slag and metal",name="Slag SiO2/MgO",unit="",low=1.2,high=2.8,series="s_SM",refs=["warner2006"],note="Survey, saprolite plants."),
]
changes=[
I(what="Slag-metal nickel exchange constant, mole basis, 1600 °C",old="30",new="190",why="Refitted to ten surveyed smelters: about 200, with a lower bound near 86 and no firm upper bound. An independent free-energy estimate gives about 180.",refs=["warner2006"]),
I(what="Entrained metal in slag",old="0.26% of slag",new="0.32%",why="The same fit gives 0.39% (0.31 to 0.46). Most slag nickel is carried metal, not dissolved oxide.",refs=["warner2006","larco"]),
I(what="Droplet settling",old="Proportional to viscosity",new="Faster at high droplet loading",why="Surveyed low-FeO plants lose no more nickel than the others, although their slag is more viscous.",refs=["warner2006"]),
I(what="Slag conductivity",old="26 S/m",new="102 S/m",why="Replaced by a measured correlation for ferronickel slags.",refs=["lee2025"]),
I(what="Slag viscosity at the reference slag",old="0.21 Pa·s",new="0.44 Pa·s",why="Fitted to the measured viscosity-conductivity relation.",refs=["lee2025"]),
I(what="Bath contact factor",old="2.2",new="0.47",why="Needed to keep the arc share near 40% once the true conductivity is used. Replace it with an electrode dip test.",refs=["rath","janzen"]),
I(what="Kiln reduction",old="68% Fe(II), 29% Ni metallised",new="80% and 20%",why="Now at the published targets of 80 to 85% and 15 to 25%, on a finer mesh of 24 cells instead of 16.",refs=["rath"]),
I(what="Kiln dust",old="5.6% of dry feed",new="about 10%",why="Survey plants typically report 10 to 20%.",refs=["warner2006"]),
I(what="Furnace roof loss",old="14.8 kW/m²",new="9.6 kW/m²",why="Published furnaces show 7 to 10 kW/m².",refs=["walker2010"]),
]
kept=[
I(what="Slag liquidus slope with FeO",text="The review quotes 10 to 12 °C per 1% FeO. The model keeps about 4.3. The steeper slope cannot hold from zero FeO at this SiO2/MgO: it would put the MgO-SiO2 liquidus near 1,650 °C, about 100 °C above the accepted binary diagram. The stated uncertainty is now ±40 °C.",refs=["chen2005","jom2016"]),
I(what="Serpentine dehydroxylation energy",text="200 kJ/mol, inside the published 184 to 255.",refs=["trittschack2012"]),
I(what="Very low or very high laterite reduction energies",text="Published values run from 9 to 351 kJ/mol because they mix gas transport, chemistry and gasification. They are not used as rate constants.",refs=["li2018"]),
I(what="Gas-to-bed coefficient and Peclet number",text="No laterite measurement was found. Both are now inputs. The table above shows their effect: the gas-to-bed coefficient matters far more than any other unsettled constant.",refs=["gorog1982"]),
I(what="Electrical loss of the furnace",text="4.5% of 32 MW. The review quotes 2.0 to 2.5% for an 80 MW furnace, which is a similar loss in megawatts.",refs=["walker2010"]),
]
doubts=[
"Slag loss, dust and roof loss are now fitted to published figures, partly from the same survey used for comparison. Agreement on them is not independent proof; only plant data can give that.",
"The model's partition rises with slag FeO, from about 150 at 6% to 250 at 20%. The survey shows no clear trend, so low-FeO, high-reduction cases may be up to a third too pessimistic on slag nickel.",
"The kiln bed sits close to carbon ignition. On 48 cells calcine is up to 20 °C hotter and pre-reduction much higher than on the 24 cells used here.",
"The review compares an exchange constant of 30 on a mole basis with 45 to 50 on a weight basis. On one basis the gap is small; the real issue is that a single constant cannot describe both dissolved and entrained nickel.",
"A cradle-to-gate figure of 18 t CO2-eq/t Ni for ferronickel is lower than this model's direct emissions of about 23 t/t Ni. The boundaries, fuels and ore grades differ, so the two cannot be used to confirm each other.",
"Tap cycles, campaign life and availability are almost unpublished. Only plant records can fill that gap.",
]
json.dump(dict(revision="1.1.0",basis="Published figures, not plant data. Ranges show what other smelters report; they are not limits for your plant.",title_note="A title in [Topic: ...] describes the paper; the exact title is on the linked page.",access={"F":"Full text read","P":"Read in part through an automated extract","A":"Abstract or search extract only","S":"Quoted from the research review; original not opened"},doi_check={"page":"DOI matches the publisher page","review":"DOI as given in the research review, not checked separately"},items=items,changes=changes,kept=kept,doubts=doubts,references=refs),open('config/literature.json','w'),indent=1,ensure_ascii=False)
ids={r['id'] for r in refs}; assert all(x in ids for L in(items,changes,kept) for i in L for x in i['refs']); print(len(refs),len(items))
