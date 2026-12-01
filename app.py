import sqlite3
import os
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st
from datetime import datetime

# -----------------------------------------------------------------------------
# PAGE CONFIGURATION
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="Blockchain-HIMS Evaluation & Readiness Simulator",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded"
)

DB_PATH = "Blockchain_HIMS_Evaluation_Simulator.db"
CSV_FALLBACK_PATH = "Blockchain_HIMS_Evaluation_Simulator_Dataset.csv"

st.markdown("""
<style>
    .main-header {
        font-size: 1.85rem;
        font-weight: 700;
        color: #1B365D;
        margin-bottom: 0.2rem;
    }
    .sub-header {
        font-size: 1.02rem;
        color: #4A5568;
        margin-bottom: 1.1rem;
    }
    .readiness-card {
        padding: 1.15rem;
        border-radius: 10px;
        border-left: 6px solid;
        background-color: #F8FAFC;
        margin-bottom: 1rem;
    }
</style>
""", unsafe_allow_html=True)

# -----------------------------------------------------------------------------
# DATABASE INITIALIZATION & PERSISTENCE LAYER
# -----------------------------------------------------------------------------
def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def bootstrap_database_if_needed():
    """Creates schema & seeds baseline tables from CSV if DB does not yet exist."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS domains (
        domain_code TEXT PRIMARY KEY,
        domain_name TEXT NOT NULL,
        cvi_score REAL NOT NULL,
        cronbach_alpha REAL NOT NULL,
        delphi_r3_consensus_pct REAL NOT NULL,
        criteria_count INTEGER NOT NULL
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS evaluation_criteria (
        criterion_id TEXT PRIMARY KEY,
        domain_code TEXT NOT NULL,
        criterion_name TEXT NOT NULL,
        empirical_support_freq_n81 INTEGER NOT NULL,
        empirical_support_pct REAL NOT NULL,
        operational_definition TEXT NOT NULL,
        remediation_guidance_if_below_3 TEXT NOT NULL,
        FOREIGN KEY (domain_code) REFERENCES domains(domain_code)
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS benchmark_scenarios (
        scenario_id TEXT PRIMARY KEY,
        scenario_name TEXT NOT NULL,
        facility_context TEXT NOT NULL,
        security_mean REAL NOT NULL,
        interoperability_mean REAL NOT NULL,
        blockchain_perf_mean REAL NOT NULL,
        environmental_mean REAL NOT NULL,
        overall_readiness_score REAL NOT NULL,
        readiness_classification TEXT NOT NULL
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS scenario_scores (
        score_id INTEGER PRIMARY KEY AUTOINCREMENT,
        scenario_id TEXT NOT NULL,
        criterion_id TEXT NOT NULL,
        likert_score INTEGER NOT NULL CHECK (likert_score BETWEEN 1 AND 5),
        requires_remediation INTEGER NOT NULL,
        FOREIGN KEY (scenario_id) REFERENCES benchmark_scenarios(scenario_id),
        FOREIGN KEY (criterion_id) REFERENCES evaluation_criteria(criterion_id)
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS psychometric_validation (
        domain_code TEXT PRIMARY KEY,
        delphi_r1_consensus_pct REAL NOT NULL,
        delphi_r2_consensus_pct REAL NOT NULL,
        delphi_r3_consensus_pct REAL NOT NULL,
        cvi_score REAL NOT NULL,
        cronbach_alpha REAL NOT NULL
    );
    """)

    # Live Viva Evaluation Tables (Permanent Storage)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS live_facility_evaluations (
        evaluation_id INTEGER PRIMARY KEY AUTOINCREMENT,
        evaluated_at TEXT NOT NULL,
        facility_name TEXT NOT NULL,
        county_or_region TEXT NOT NULL,
        evaluator_name TEXT NOT NULL,
        evaluator_role TEXT NOT NULL,
        security_mean REAL NOT NULL,
        interoperability_mean REAL NOT NULL,
        blockchain_perf_mean REAL NOT NULL,
        environmental_mean REAL NOT NULL,
        overall_readiness_score REAL NOT NULL,
        readiness_classification TEXT NOT NULL,
        deficit_count INTEGER NOT NULL,
        notes TEXT
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS live_facility_scores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        evaluation_id INTEGER NOT NULL,
        criterion_id TEXT NOT NULL,
        likert_score INTEGER NOT NULL CHECK (likert_score BETWEEN 1 AND 5),
        requires_remediation INTEGER NOT NULL,
        FOREIGN KEY (evaluation_id) REFERENCES live_facility_evaluations(evaluation_id) ON DELETE CASCADE,
        FOREIGN KEY (criterion_id) REFERENCES evaluation_criteria(criterion_id)
    );
    """)

    # Seed reference tables from CSV if empty
    domain_count = cursor.execute("SELECT COUNT(*) FROM domains").fetchone()[0]
    if domain_count == 0 and os.path.exists(CSV_FALLBACK_PATH):
        df = pd.read_csv(CSV_FALLBACK_PATH)
        domains_df = df[['Domain_Code', 'Domain', 'Domain_CVI', 'Domain_Cronbach_Alpha', 'Domain_Delphi_R3_Consensus_Pct']].drop_duplicates()
        for _, r in domains_df.iterrows():
            cnt = int((df['Domain_Code'] == r['Domain_Code']).sum())
            cursor.execute("""
                INSERT OR REPLACE INTO domains VALUES (?, ?, ?, ?, ?, ?)
            """, (r['Domain_Code'], r['Domain'], float(r['Domain_CVI']), float(r['Domain_Cronbach_Alpha']), float(r['Domain_Delphi_R3_Consensus_Pct']), cnt))

        for _, r in df.iterrows():
            cursor.execute("""
                INSERT OR REPLACE INTO evaluation_criteria VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                r['Criterion_ID'], r['Domain_Code'], r['Criterion'], int(r['Empirical_Support_Freq_n81']),
                float(r['Empirical_Support_Pct']), r['Operational_Definition'], r['Remediation_Guidance_If_Below_3']
            ))

        scenario_meta = [
            ("SCEN_A", "Scenario A: Baseline Legacy Facility", "Unoptimized legacy hospital database, shared passwords, no FHIR APIs, intermittent connectivity.", "Scenario_A_Baseline_Legacy_Facility"),
            ("SCEN_B", "Scenario B: County Referral Hospital (Hybrid Pilot)", "County Referral Hospital piloting KenyaEMR + FHIR R4 + Hyperledger Fabric & IPFS under constrained county ICT budget.", "Scenario_B_County_Referral_Hybrid_Pilot"),
            ("SCEN_C", "Scenario C: Target State (Fabric + IPFS + KHISIF)", "Target benchmark deployment with full cryptographic controls, HL7 FHIR R4, Raft consensus, IPFS off-chain storage, and UPS/staff readiness.", "Scenario_C_Target_State_Fabric_IPFS_KHISIF"),
            ("SCEN_D", "Scenario D: Rural Dispensary (Resource-Constrained)", "Rural dispensary demonstrating Domain Interdependence: strong software security undermined by severe hardware, power, and connectivity deficits.", "Scenario_D_Rural_Dispensary_Resource_Constrained")
        ]
        for scen_id, label, context, col_name in scenario_meta:
            means = df.groupby("Domain_Code")[col_name].mean()
            s_m, i_m, b_m, e_m = round(float(means['S']), 2), round(float(means['I']), 2), round(float(means['B']), 2), round(float(means['E']), 2)
            overall = round((s_m + i_m + b_m + e_m) / 4.0, 2)
            cls_label = classify_readiness(overall)[0]
            cursor.execute("""
                INSERT OR REPLACE INTO benchmark_scenarios VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (scen_id, label, context, s_m, i_m, b_m, e_m, overall, cls_label))
            for _, r in df.iterrows():
                sc = int(r[col_name])
                cursor.execute("""
                    INSERT INTO scenario_scores (scenario_id, criterion_id, likert_score, requires_remediation)
                    VALUES (?, ?, ?, ?)
                """, (scen_id, r['Criterion_ID'], sc, 1 if sc < 3 else 0))

        validation_rows = [
            ("S", 84.6, 92.3, 100.0, 0.94, 0.928),
            ("I", 76.9, 84.6, 92.3, 0.93, 0.912),
            ("B", 69.2, 84.6, 92.3, 0.92, 0.936),
            ("E", 61.5, 76.9, 92.3, 0.91, 0.901),
            ("OVERALL", 73.1, 84.6, 94.2, 0.93, 0.919)
        ]
        cursor.executemany("INSERT OR REPLACE INTO psychometric_validation VALUES (?, ?, ?, ?, ?, ?)", validation_rows)

    conn.commit()
    conn.close()

def classify_readiness(score):
    """Exact classification thresholds from Thesis Figure 4.13 & Section 4.9.6."""
    if score >= 4.0:
        return (
            "HIGHLY READY",
            "#047857",
            "#ECFDF5",
            "System demonstrates strong security, interoperability, technical performance, and contextual readiness. Approved for full-scale operational deployment with routine periodic audits."
        )
    elif score >= 3.0:
        return (
            "MODERATELY READY",
            "#B45309",
            "#FFFBEB",
            "System satisfies baseline requirements but exhibits targeted domain bottlenecks. Proceed with controlled pilot deployment while executing corrective actions on criteria scoring below 3.0."
        )
    elif score >= 2.0:
        return (
            "LIMITED READINESS",
            "#C2410C",
            "#FFF7ED",
            "Substantial technical, interoperability, or environmental gaps detected. Defer full blockchain rollout; prioritize foundational ICT infrastructure, standards alignment, and governance remediation."
        )
    else:
        return (
            "NOT READY",
            "#B91C1C",
            "#FEF2F2",
            "Critical readiness deficits across domains. Blockchain deployment is currently unviable and risks operational failure. Establish basic digital health infrastructure and governance first."
        )

def load_framework_from_db():
    conn = get_connection()
    df_domains = pd.read_sql_query("SELECT * FROM domains ORDER BY ROWID", conn)
    df_criteria = pd.read_sql_query("SELECT * FROM evaluation_criteria ORDER BY criterion_id", conn)
    df_scenarios = pd.read_sql_query("SELECT * FROM benchmark_scenarios ORDER BY scenario_id", conn)
    df_scen_scores = pd.read_sql_query("""
        SELECT ss.scenario_id, ec.criterion_name, ss.likert_score
        FROM scenario_scores ss
        JOIN evaluation_criteria ec ON ss.criterion_id = ec.criterion_id
    """, conn)
    df_psych = pd.read_sql_query("SELECT * FROM psychometric_validation", conn)
    conn.close()
    return df_domains, df_criteria, df_scenarios, df_scen_scores, df_psych

def save_live_evaluation(facility_name, county_region, evaluator_name, evaluator_role, notes, scores_dict, df_criteria):
    conn = get_connection()
    cursor = conn.cursor()

    # Calculate domain means
    merged = df_criteria.copy()
    merged["score"] = merged["criterion_name"].map(scores_dict)
    d_means = merged.groupby("domain_code")["score"].mean().to_dict()

    s_m = round(float(d_means["S"]), 2)
    i_m = round(float(d_means["I"]), 2)
    b_m = round(float(d_means["B"]), 2)
    e_m = round(float(d_means["E"]), 2)
    overall = round((s_m + i_m + b_m + e_m) / 4.0, 2)
    cls_label = classify_readiness(overall)[0]
    deficit_cnt = int((merged["score"] < 3).sum())
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    cursor.execute("""
        INSERT INTO live_facility_evaluations (
            evaluated_at, facility_name, county_or_region, evaluator_name, evaluator_role,
            security_mean, interoperability_mean, blockchain_perf_mean, environmental_mean,
            overall_readiness_score, readiness_classification, deficit_count, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        timestamp, facility_name, county_region, evaluator_name, evaluator_role,
        s_m, i_m, b_m, e_m, overall, cls_label, deficit_cnt, notes
    ))
    eval_id = cursor.lastrowid

    for _, r in merged.iterrows():
        sc = int(r["score"])
        cursor.execute("""
            INSERT INTO live_facility_scores (evaluation_id, criterion_id, likert_score, requires_remediation)
            VALUES (?, ?, ?, ?)
        """, (eval_id, r["criterion_id"], sc, 1 if sc < 3 else 0))

    conn.commit()
    conn.close()
    return eval_id, overall, cls_label

def fetch_saved_evaluations():
    conn = get_connection()
    df_evals = pd.read_sql_query("""
        SELECT
            evaluation_id AS ID,
            evaluated_at AS Timestamp,
            facility_name AS Facility,
            county_or_region AS County_Region,
            evaluator_role AS Evaluator_Role,
            security_mean AS Security_S,
            interoperability_mean AS Interop_I,
            blockchain_perf_mean AS Blockchain_B,
            environmental_mean AS Env_E,
            overall_readiness_score AS Overall_Score,
            readiness_classification AS Classification,
            deficit_count AS Deficits_Below_3,
            notes AS Notes
        FROM live_facility_evaluations
        ORDER BY evaluation_id DESC
    """, conn)
    conn.close()
    return df_evals

def load_saved_evaluation_scores(eval_id):
    conn = get_connection()
    df_sc = pd.read_sql_query("""
        SELECT ec.criterion_name, lfs.likert_score
        FROM live_facility_scores lfs
        JOIN evaluation_criteria ec ON lfs.criterion_id = ec.criterion_id
        WHERE lfs.evaluation_id = ?
    """, conn, params=(eval_id,))
    meta = pd.read_sql_query("SELECT * FROM live_facility_evaluations WHERE evaluation_id = ?", conn, params=(eval_id,))
    conn.close()
    return dict(zip(df_sc["criterion_name"], df_sc["likert_score"])), meta.iloc[0]

def delete_saved_evaluation(eval_id):
    conn = get_connection()
    conn.execute("DELETE FROM live_facility_evaluations WHERE evaluation_id = ?", (eval_id,))
    conn.commit()
    conn.close()

# Initialize DB and load metadata
bootstrap_database_if_needed()
df_domains, df_criteria, df_scenarios, df_scen_scores, df_psych = load_framework_from_db()

# Build presets map from SQLite benchmark_scenarios
PRESETS = {"Custom / Interactive Evaluation": None}
for _, s_row in df_scenarios.iterrows():
    sid = s_row["scenario_id"]
    sub = df_scen_scores[df_scen_scores["scenario_id"] == sid]
    PRESETS[s_row["scenario_name"]] = {
        "desc": s_row["facility_context"],
        "scores": dict(zip(sub["criterion_name"], sub["likert_score"]))
    }

# Session State Initialization
default_preset_key = list(PRESETS.keys())[2] if len(PRESETS) > 2 else "Custom / Interactive Evaluation"
if "scores" not in st.session_state:
    st.session_state.scores = PRESETS[default_preset_key]["scores"].copy()
if "active_preset" not in st.session_state:
    st.session_state.active_preset = default_preset_key

# -----------------------------------------------------------------------------
# SIDEBAR: DATABASE STATUS, SCENARIO PRESETS & FACILITY METADATA
# -----------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### Evaluation Configuration")
    st.caption("JOOUST PhD Defense Artefact | Bernard Okeyo Amollo (1163/P/5649/22)")
    st.success(f"SQLite Connected: `{DB_PATH}`")

    facility_name = st.text_input("Healthcare Facility / System Name", value="Bondo Sub-County Hospital (HIMS Pilot)")
    county_region = st.text_input("County / Region", value="Siaya County, Kenya")
    evaluator_name = st.text_input("Evaluator Name", value="Bernard Okeyo Amollo")
    evaluator_role = st.selectbox(
        "Evaluator Stakeholder Role",
        [
            "Health Informatics Practitioner",
            "Health Information Management Professional",
            "Healthcare ICT / Cybersecurity Specialist",
            "Blockchain Technology Architect",
            "Healthcare Interoperability Specialist",
            "Digital Health Policymaker / Regulator"
        ]
    )
    eval_notes = st.text_area("Viva / Assessment Notes", value="Live defense demonstration assessment.", height=68)

    st.markdown("---")
    st.markdown("#### Load Benchmark Preset from DB")
    selected_preset = st.selectbox(
        "Select Benchmark Profile:",
        list(PRESETS.keys()),
        index=list(PRESETS.keys()).index(st.session_state.active_preset)
    )

    if selected_preset != st.session_state.active_preset:
        st.session_state.active_preset = selected_preset
        if PRESETS[selected_preset] is not None:
            st.session_state.scores = PRESETS[selected_preset]["scores"].copy()
            for k, v in st.session_state.scores.items():
                st.session_state[f"slider_{k}"] = int(v)
        st.rerun()

    if PRESETS[selected_preset] is not None:
        st.info(PRESETS[selected_preset]["desc"])

    st.markdown("---")
    st.markdown("#### Readiness Thresholds (Fig. 4.13)")
    st.markdown("""
    - **4.0 – 5.0:** Highly Ready  
    - **3.0 – 3.9:** Moderately Ready  
    - **2.0 – 2.9:** Limited Readiness  
    - **< 2.0:** Not Ready
    """)

# -----------------------------------------------------------------------------
# HEADER
# -----------------------------------------------------------------------------
st.markdown('<div class="main-header">Blockchain-Based HIMS Evaluation & Readiness Simulator</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-header">SQLite-Backed Four-Domain, 28-Criterion Evaluation Artefact for Resource-Constrained Healthcare Settings</div>',
    unsafe_allow_html=True
)

# -----------------------------------------------------------------------------
# MAIN TABS
# -----------------------------------------------------------------------------
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "1. Interactive 28-Criteria Scoring",
    "2. Readiness Analytics & Domain Interdependence",
    "3. Corrective Action Plan",
    "4. Saved Viva Evaluations (SQLite Log)",
    "5. Empirical Validation & Psychometrics"
])

DOMAIN_COLORS = {
    "S": "#B91C1C",
    "I": "#047857",
    "B": "#B45309",
    "E": "#6D28D9"
}

# =============================================================================
# TAB 1: INTERACTIVE 28-CRITERIA SCORING & PERMANENT DB SAVE
# =============================================================================
with tab1:
    top_bar_l, top_bar_r = st.columns([3, 1])
    with top_bar_l:
        st.markdown("Rate all **28 validated evaluation criteria** on the 5-point scale (**1 = Poor** to **5 = Excellent**), then save permanently to SQLite.")
    with top_bar_r:
        if st.button("Save Facility Evaluation to SQLite DB", type="primary", use_container_width=True):
            eval_id, saved_overall, saved_cls = save_live_evaluation(
                facility_name=facility_name,
                county_region=county_region,
                evaluator_name=evaluator_name,
                evaluator_role=evaluator_role,
                notes=eval_notes,
                scores_dict=st.session_state.scores,
                df_criteria=df_criteria
            )
            st.toast(f"Saved Evaluation #{eval_id}: {facility_name} ({saved_overall:.2f} - {saved_cls})", icon="✅")
            st.success(f"Permanently saved **Evaluation #{eval_id}** for **{facility_name}** (Overall: **{saved_overall:.2f}** — **{saved_cls}**) into `{DB_PATH}`.")

    domain_cols = st.columns(2)
    for idx, d_row in df_domains.iterrows():
        d_code = d_row["domain_code"]
        d_name = d_row["domain_name"]
        sub_crit = df_criteria[df_criteria["domain_code"] == d_code]

        with domain_cols[idx % 2]:
            with st.expander(
                f"**{d_name}** ({len(sub_crit)} Criteria | CVI: {d_row['cvi_score']:.2f} | α: {d_row['cronbach_alpha']:.3f})",
                expanded=True
            ):
                for _, c_row in sub_crit.iterrows():
                    c_name = c_row["criterion_name"]
                    key = f"slider_{c_name}"
                    if key not in st.session_state:
                        st.session_state[key] = int(st.session_state.scores[c_name])

                    val = st.slider(
                        label=f"{c_row['criterion_id']}: {c_name} *(Support: {c_row['empirical_support_pct']:.1f}%)*",
                        min_value=1,
                        max_value=5,
                        value=int(st.session_state.scores[c_name]),
                        key=key,
                        help=c_row["operational_definition"]
                    )
                    st.session_state.scores[c_name] = int(val)

# -----------------------------------------------------------------------------
# COMPUTE REAL-TIME DOMAIN MEANS & OVERALL SCORE
# -----------------------------------------------------------------------------
df_criteria["current_score"] = df_criteria["criterion_name"].map(st.session_state.scores)
domain_means = df_criteria.groupby("domain_code")["current_score"].mean().to_dict()

S_score = float(domain_means["S"])
I_score = float(domain_means["I"])
B_score = float(domain_means["B"])
E_score = float(domain_means["E"])
overall_score = (S_score + I_score + B_score + E_score) / 4.0

status_label, status_color, status_bg, status_guidance = classify_readiness(overall_score)
environmental_constraint_warning = (E_score < 2.5) and (overall_score >= 2.5)

# =============================================================================
# TAB 2: READINESS ANALYTICS & DOMAIN INTERDEPENDENCE
# =============================================================================
with tab2:
    st.markdown(f"""
    <div class="readiness-card" style="border-left-color: {status_color}; background-color: {status_bg};">
        <h3 style="margin:0; color:{status_color};">Overall Readiness Classification: {status_label} (Score: {overall_score:.2f} / 5.00)</h3>
        <p style="margin:0.4rem 0 0 0; color:#1E293B;"><strong>Facility:</strong> {facility_name} ({county_region}) &nbsp;|&nbsp; <strong>Evaluator:</strong> {evaluator_name} ({evaluator_role}) &nbsp;|&nbsp; <strong>Formula:</strong> O = (S + I + B + E) / 4</p>
        <p style="margin:0.5rem 0 0 0; color:#334155;">{status_guidance}</p>
    </div>
    """, unsafe_allow_html=True)

    if environmental_constraint_warning:
        st.warning(
            "**Domain Interdependence Alert (Section 2.6.9):** While technical scores elevate the composite average, "
            f"the **Environmental Readiness Domain ({E_score:.2f}/5.00)** is critically low (< 2.50). "
            "Infrastructural, connectivity, financial, or human-capacity deficits will undermine real-world deployment unless remediated first."
        )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Security Domain (S)", f"{S_score:.2f} / 5.0", delta=f"{S_score - 3.0:+.2f} vs Cutoff")
    k2.metric("Interoperability Domain (I)", f"{I_score:.2f} / 5.0", delta=f"{I_score - 3.0:+.2f} vs Cutoff")
    k3.metric("Blockchain Performance (B)", f"{B_score:.2f} / 5.0", delta=f"{B_score - 3.0:+.2f} vs Cutoff")
    k4.metric("Environmental Readiness (E)", f"{E_score:.2f} / 5.0", delta=f"{E_score - 3.0:+.2f} vs Cutoff")

    st.markdown("---")
    c1, c2 = st.columns(2)

    with c1:
        st.subheader("Four-Domain Balance Profile (Radar)")
        cats = ["Security (S)", "Interoperability (I)", "Blockchain Perf. (B)", "Environmental (E)"]
        vals = [S_score, I_score, B_score, E_score]

        fig_radar = go.Figure()
        fig_radar.add_trace(go.Scatterpolar(
            r=vals + [vals[0]],
            theta=cats + [cats[0]],
            fill="toself",
            name=facility_name,
            line_color="#1B365D",
            fillcolor="rgba(27, 54, 93, 0.25)"
        ))
        fig_radar.add_trace(go.Scatterpolar(
            r=[4.0]*5,
            theta=cats + [cats[0]],
            name="Highly Ready Threshold (4.0)",
            line=dict(color="#047857", dash="dash")
        ))
        fig_radar.add_trace(go.Scatterpolar(
            r=[3.0]*5,
            theta=cats + [cats[0]],
            name="Minimum Viable Cutoff (3.0)",
            line=dict(color="#B45309", dash="dot")
        ))
        fig_radar.update_layout(
            polar=dict(radialaxis=dict(visible=True, range=[0, 5])),
            height=430,
            margin=dict(l=40, r=40, t=30, b=30)
        )
        st.plotly_chart(fig_radar, use_container_width=True)

    with c2:
        st.subheader("28-Criterion Performance Profile")
        df_plot = df_criteria.merge(df_domains[["domain_code", "domain_name"]], on="domain_code")
        fig_bar = px.bar(
            df_plot,
            x="current_score",
            y="criterion_name",
            color="domain_code",
            orientation="h",
            range_x=[0, 5.2],
            color_discrete_map=DOMAIN_COLORS,
            labels={"current_score": "Score (1-5)", "criterion_name": "Criterion", "domain_code": "Domain"},
            height=680
        )
        fig_bar.add_vline(x=3.0, line_dash="dash", line_color="#475569", annotation_text="Cutoff (3.0)")
        fig_bar.update_layout(yaxis={"categoryorder": "trace"}, margin=dict(l=10, r=10, t=20, b=20))
        st.plotly_chart(fig_bar, use_container_width=True)

# =============================================================================
# TAB 3: CORRECTIVE ACTION PLAN
# =============================================================================
with tab3:
    st.subheader("Automated Diagnostic & Prioritized Corrective Actions")
    deficits = df_criteria[df_criteria["current_score"] < 3].merge(df_domains[["domain_code", "domain_name"]], on="domain_code")

    if deficits.empty:
        st.success("All 28 criteria meet or exceed the minimum readiness threshold (≥ 3.0). No critical remediation blockers detected.")
    else:
        deficits = deficits.sort_values(by=["current_score", "empirical_support_pct"], ascending=[True, False])
        display_deficits = pd.DataFrame({
            "Priority": deficits["current_score"].apply(lambda x: "Critical (1/5)" if x == 1 else "Moderate Deficit (2/5)"),
            "ID": deficits["criterion_id"],
            "Domain": deficits["domain_name"],
            "Criterion": deficits["criterion_name"],
            "Score": deficits["current_score"].apply(lambda x: f"{x} / 5"),
            "Study Weight (n=81)": deficits["empirical_support_pct"].apply(lambda x: f"{x:.1f}%"),
            "Prescribed Corrective Action": deficits["remediation_guidance_if_below_3"]
        })
        st.dataframe(display_deficits, use_container_width=True, hide_index=True)

# =============================================================================
# TAB 4: SAVED VIVA EVALUATIONS (PERMANENT SQLITE REPOSITORY)
# =============================================================================
with tab4:
    st.subheader("Permanent Viva Evaluation Log (`live_facility_evaluations` in SQLite)")
    st.write("Every facility evaluated and saved during your defense is stored permanently in `Blockchain_HIMS_Evaluation_Simulator.db` for cross-facility comparison and audit export.")

    df_saved = fetch_saved_evaluations()

    if df_saved.empty:
        st.info("No live facility evaluations saved yet. Go to **Tab 1** and click **Save Facility Evaluation to SQLite DB** to record your first viva assessment.")
    else:
        st.dataframe(df_saved, use_container_width=True, hide_index=True)

        st.markdown("---")
        col_load, col_del, col_exp = st.columns(3)

        eval_ids = df_saved["ID"].tolist()
        with col_load:
            selected_eval_id = st.selectbox("Select Saved Evaluation ID to Inspect/Reload:", eval_ids)
            if st.button("Load Selected Evaluation into Simulator", use_container_width=True):
                loaded_scores, meta_row = load_saved_evaluation_scores(selected_eval_id)
                st.session_state.scores = loaded_scores
                st.session_state.active_preset = "Custom / Interactive Evaluation"
                for k, v in loaded_scores.items():
                    st.session_state[f"slider_{k}"] = int(v)
                st.toast(f"Loaded Evaluation #{selected_eval_id}: {meta_row['facility_name']}", icon="📂")
                st.rerun()

        with col_del:
            del_id = st.selectbox("Select Evaluation ID to Delete:", eval_ids, key="del_select")
            if st.button("Delete Record from SQLite", use_container_width=True):
                delete_saved_evaluation(del_id)
                st.warning(f"Deleted Evaluation #{del_id} from `{DB_PATH}`.")
                st.rerun()

        with col_exp:
            st.write("Export All Viva Records:")
            csv_all = df_saved.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="Download All Saved Evaluations (CSV)",
                data=csv_all,
                file_name=f"JOOUST_Viva_Saved_Evaluations_{datetime.now().strftime('%Y%m%d')}.csv",
                mime="text/csv",
                use_container_width=True
            )

        # Cross-Facility Comparison Chart if >= 2 evaluations saved
        if len(df_saved) >= 2:
            st.markdown("---")
            st.subheader("Cross-Facility Readiness Comparison (Saved Viva Runs)")
            fig_comp = px.bar(
                df_saved,
                x="Facility",
                y=["Security_S", "Interop_I", "Blockchain_B", "Env_E"],
                barmode="group",
                labels={"value": "Domain Mean Score (1-5)", "variable": "Domain"},
                height=400
            )
            fig_comp.add_hline(y=3.0, line_dash="dash", line_color="#475569", annotation_text="Readiness Cutoff (3.0)")
            st.plotly_chart(fig_comp, use_container_width=True)

# =============================================================================
# TAB 5: EMPIRICAL VALIDATION & PSYCHOMETRICS (FROM SQLITE)
# =============================================================================
with tab5:
    st.subheader("Empirical Foundation & Psychometric Validation (Chapter Four)")
    v1, v2, v3, v4 = st.columns(4)
    v1.metric("Survey Sample Size", "n = 81 / 86", "94.2% Response Rate")
    v2.metric("Delphi Round 3 Consensus", "94.2%", "+21.1% vs Round 1")
    v3.metric("Overall Content Validity (CVI)", "0.93", "Threshold ≥ 0.80")
    v4.metric("Overall Reliability (Cronbach's α)", "0.919", "Excellent (> 0.90)")

    st.markdown("---")
    st.markdown("#### Psychometric Validation Metrics Stored in `psychometric_validation` Table")
    st.dataframe(df_psych, use_container_width=True, hide_index=True)

    st.markdown("#### Benchmark Scenarios Stored in `benchmark_scenarios` Table")
    st.dataframe(df_scenarios, use_container_width=True, hide_index=True)
