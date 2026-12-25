"""Series dictionary: key -> (label EN, label ID, unit, group). One source for API, CSV headers and charts."""
S = {
 # feed and dryer
 "wet_tph": ("Wet ore feed", "Umpan bijih basah", "t/h", "Feed & dryer"), "dry_tph": ("Dry ore feed", "Umpan bijih kering", "t/h", "Feed & dryer"),
 "moisture_in": ("Ore free moisture (wet basis)", "Kadar air bijih", "%", "Feed & dryer"), "moisture_out": ("Dryer discharge moisture", "Kadar air keluar pengering", "%", "Feed & dryer"),
 "evap_tph": ("Dryer water removal", "Penguapan air", "t/h", "Feed & dryer"), "hgg_mw": ("Hot-gas generator duty", "Daya generator gas panas", "MW", "Feed & dryer"),
 "dryer_Tin": ("Dryer gas inlet", "Gas masuk pengering", "degC", "Feed & dryer"), "dryer_Tout": ("Dryer gas outlet", "Gas keluar pengering", "degC", "Feed & dryer"),
 "ore_Ni": ("Ore Ni (dry)", "Ni bijih (kering)", "%", "Feed & dryer"), "ore_Fe": ("Ore Fe (dry)", "Fe bijih (kering)", "%", "Feed & dryer"),
 "ni_feed_tph": ("Contained Ni in ore", "Ni terkandung dalam bijih", "t/h", "Feed & dryer"),
 # kiln
 "kiln_mw_sp": ("Total pyro fuel set-point (dryer + kiln)", "Setpoint bahan bakar total", "MW", "Kiln"), "burner_mw": ("Kiln burner duty (LHV)", "Daya pembakar kiln", "MW", "Kiln"),
 "carbon_tph": ("Reductant fixed carbon", "Karbon tetap reduktor", "t/h", "Kiln"), "flux_tph": ("Flux (CaO equivalent)", "Fluks", "t/h", "Kiln"), "rpm": ("Kiln speed", "Kecepatan kiln", "rpm", "Kiln"),
 "calcine_T": ("Calcine discharge temperature", "Suhu kalsin", "degC", "Kiln"), "bed_Tmax": ("Peak bed temperature", "Suhu bed maksimum", "degC", "Kiln"), "gas_Tmax": ("Peak gas temperature", "Suhu gas maksimum", "degC", "Kiln"),
 "offgas_T": ("Kiln off-gas temperature", "Suhu gas buang kiln", "degC", "Kiln"), "calcine_tph": ("Calcine production", "Produksi kalsin", "t/h", "Kiln"),
 "calc_C": ("Residual carbon in calcine", "Karbon sisa kalsin", "%", "Kiln"), "calc_Nimet": ("Ni metallisation in calcine", "Metalisasi Ni", "%", "Kiln"), "calc_Femet": ("Fe metallisation in calcine", "Metalisasi Fe", "%", "Kiln"),
 "calc_Fe2": ("Fe(II) share of calcine Fe", "Porsi Fe(II)", "%", "Kiln"), "calc_Fe3": ("Fe(III) share of calcine Fe", "Porsi Fe(III)", "%", "Kiln"), "calc_Ored": ("Oxygen removal from Ni+Fe oxides", "Pelepasan oksigen", "%", "Kiln"),
 "calc_LOI": ("Free + bound water in calcine", "Air sisa kalsin", "%", "Kiln"), "shell_mw": ("Kiln shell heat loss", "Rugi panas dinding kiln", "MW", "Kiln"), "shell_Tmax": ("Peak shell temperature", "Suhu dinding maksimum", "degC", "Kiln"),
 "fill_max": ("Peak kiln fill", "Pengisian kiln maksimum", "%", "Kiln"), "res_h": ("Mean solids residence", "Waktu tinggal", "h", "Kiln"), "gas_v": ("Gas velocity at feed end", "Kecepatan gas", "m/s", "Kiln"),
 "og_CO": ("Off-gas CO (dry)", "CO gas buang", "%", "Kiln"), "og_CO2": ("Off-gas CO2 (dry)", "CO2 gas buang", "%", "Kiln"), "og_O2": ("Off-gas O2 (dry)", "O2 gas buang", "%", "Kiln"), "dust_tph": ("Kiln dust carry-over", "Debu kiln", "t/h", "Kiln"),
 "torque_idx": ("Drive load index", "Indeks beban penggerak", "-", "Kiln"), "dustbin_t": ("Dust bin inventory", "Persediaan debu", "t", "Kiln"),
 # transfer
 "transit_t": ("Calcine in transit", "Kalsin dalam perjalanan", "t", "Transfer"), "bin_t": ("Surge bin inventory", "Persediaan bin", "t", "Transfer"), "bin_T": ("Surge bin temperature", "Suhu bin", "degC", "Transfer"), "charge_tph": ("Furnace charge rate", "Laju umpan tanur", "t/h", "Transfer"),
 "holdback": ("Feed permitted by bin level", "Umpan diizinkan", "%", "Transfer"),
 # furnace
 "ef_mw": ("Furnace real power (metered)", "Daya aktif tanur", "MW", "Furnace"), "melt_tph": ("Smelting rate", "Laju peleburan", "t/h", "Furnace"), "bank_t": ("Calcine bank", "Tumpukan kalsin", "t", "Furnace"), "bank_T": ("Bank mean temperature", "Suhu tumpukan", "degC", "Furnace"),
 "slag_T": ("Slag temperature", "Suhu terak", "degC", "Furnace"), "liq_T": ("Slag liquidus (provisional)", "Suhu likuidus terak", "degC", "Furnace"), "superheat": ("Slag superheat", "Superheat terak", "degC", "Furnace"), "metal_T": ("Metal temperature", "Suhu logam", "degC", "Furnace"),
 "freeboard_T": ("Freeboard temperature", "Suhu ruang bebas", "degC", "Furnace"), "visc": ("Slag viscosity (apparent)", "Viskositas terak", "Pa.s", "Furnace"), "cond": ("Slag conductivity", "Konduktivitas terak", "S/m", "Furnace"),
 "z_metal": ("Metal depth", "Kedalaman logam", "m", "Furnace"), "z_slag": ("Slag depth", "Kedalaman terak", "m", "Furnace"), "z_bank": ("Bank depth", "Kedalaman tumpukan", "m", "Furnace"),
 "slag_inv": ("Slag inventory", "Persediaan terak", "t", "Furnace"), "metal_inv": ("Metal inventory", "Persediaan logam", "t", "Furnace"), "char_kg": ("Floating char", "Arang mengapung", "kg", "Furnace"),
 "I_kA": ("Electrode current", "Arus elektroda", "kA", "Furnace"), "pf": ("Power factor", "Faktor daya", "-", "Furnace"), "mva": ("Apparent power", "Daya semu", "MVA", "Furnace"), "R_mohm": ("Phase resistance", "Resistansi fasa", "mOhm", "Furnace"), "arc_pct": ("Arc share of power", "Porsi busur", "%", "Furnace"),
 "freeze_mm": ("Freeze lining", "Lapisan beku", "mm", "Furnace"), "q_side": ("Sidewall heat loss", "Rugi dinding samping", "MW", "Furnace"), "q_roof": ("Roof heat loss", "Rugi atap", "MW", "Furnace"), "q_hearth": ("Hearth heat loss", "Rugi dasar", "MW", "Furnace"),
 "hearth_T": ("Hearth hot-face", "Muka panas dasar", "degC", "Furnace"), "settle_min": ("Droplet settling time", "Waktu pengendapan", "min", "Furnace"),
 # metal and slag chemistry
 "m_Ni": ("Metal bath Ni", "Ni logam", "%", "Metal"), "m_Fe": ("Metal bath Fe", "Fe logam", "%", "Metal"), "m_Co": ("Metal bath Co", "Co logam", "%", "Metal"), "m_C": ("Metal bath C", "C logam", "%", "Metal"), "m_Si": ("Metal bath Si", "Si logam", "%", "Metal"),
 "m_Cr": ("Metal bath Cr", "Cr logam", "%", "Metal"), "m_P": ("Metal bath P", "P logam", "%", "Metal"), "m_S": ("Metal bath S", "S logam", "%", "Metal"), "make_grade": ("Ni grade of alloy being made", "Kadar Ni produksi", "%", "Metal"),
 "alloy_tph": ("Alloy make rate", "Laju produksi paduan", "t/h", "Metal"), "ni_tph": ("Contained Ni make rate", "Laju Ni terkandung", "t/h", "Metal"),
 "s_SiO2": ("Slag SiO2", "SiO2 terak", "%", "Slag"), "s_MgO": ("Slag MgO", "MgO terak", "%", "Slag"), "s_FeO": ("Slag Fe as FeO", "Fe terak sebagai FeO", "%", "Slag"), "s_Al2O3": ("Slag Al2O3", "Al2O3 terak", "%", "Slag"), "s_CaO": ("Slag CaO", "CaO terak", "%", "Slag"), "s_Cr2O3": ("Slag Cr2O3", "Cr2O3 terak", "%", "Slag"),
 "s_Ni": ("Slag Ni (bulk)", "Ni terak", "%", "Slag"), "s_Nidis": ("Slag Ni dissolved", "Ni terlarut", "%", "Slag"), "s_Nient": ("Slag Ni entrained", "Ni terperangkap", "%", "Slag"), "s_SM": ("Slag SiO2/MgO", "SiO2/MgO terak", "-", "Slag"), "slag_tph": ("Slag make rate", "Laju produksi terak", "t/h", "Slag"),
 # KPIs
 "rec_inst": ("Ni recovery to alloy (make basis)", "Perolehan Ni", "%", "KPI"), "kwh_t_calc": ("Electricity per t calcine smelted", "Listrik per t kalsin", "kWh/t", "KPI"), "kwh_t_ni": ("Electricity per t contained Ni made", "Listrik per t Ni", "kWh/t", "KPI"),
 "gj_t_dry": ("Fuel per t dry ore (LHV)", "Bahan bakar per t bijih kering", "GJ/t", "KPI"), "co2_tph": ("Direct CO2", "CO2 langsung", "t/h", "KPI"), "co2_t_ni": ("Direct CO2 per t contained Ni", "CO2 per t Ni", "t/t", "KPI"), "so2_kgph": ("SO2 at stack (no desulphurisation)", "SO2 cerobong", "kg/h", "KPI"),
 "heat_resid": ("Unexplained kiln heat shortfall", "Kekurangan panas kiln", "MW", "Kiln"),
 # cumulative
 "c_ore_dry": ("Dry ore fed", "Bijih kering kumulatif", "t", "Cumulative"), "c_calcine": ("Calcine made", "Kalsin kumulatif", "t", "Cumulative"), "c_slag": ("Slag tapped", "Terak kumulatif", "t", "Cumulative"), "c_metal": ("Alloy tapped", "Paduan kumulatif", "t", "Cumulative"), "c_ni": ("Contained Ni tapped", "Ni kumulatif", "t", "Cumulative"),
 "c_mwh": ("Electricity used", "Listrik kumulatif", "MWh", "Cumulative"), "c_co2": ("Direct CO2", "CO2 kumulatif", "t", "Cumulative"),
 "res_mass": ("Mass balance residual", "Residu neraca massa", "rel", "Closure"), "res_elem": ("Worst element residual", "Residu unsur terburuk", "rel", "Closure"), "res_energy": ("Energy balance residual", "Residu neraca energi", "rel", "Closure"),
}
CV = {  # controlled variables: default band per product, hard limit, weight scale
 "calcine_T": dict(band={"FeNi": (850, 910), "NPI": (850, 920)}, hard=(None, 985), scale=20, w=1.6),
 "slag_T": dict(band={"FeNi": (1545, 1595), "NPI": (1590, 1640)}, hard=(None, 1700), scale=15, w=1.0),
 "bin_t": dict(band={"FeNi": (40, 120), "NPI": (40, 120)}, hard=(None, None), scale=25, w=0.7),
 "make_grade": dict(band={"FeNi": (16, 20), "NPI": (10, 13)}, hard=(None, None), scale=1.0, w=0.5),
 "s_Ni": dict(band={"FeNi": (0, 0.16), "NPI": (0, 0.12)}, hard=(None, None), scale=0.03, w=0.4),
}
MV = {  # synthetic advisory envelopes: (low, high, max move per 10 min, move scale)
 "kiln_mw": (38, 58, 1.0, 1.0), "ef_mw": (22, 38, 1.0, 1.0), "carbon_tph": (1.8, 5.0, 0.15, 0.2), "wet_tph": (75, 125, 3.0, 5.0),
}
