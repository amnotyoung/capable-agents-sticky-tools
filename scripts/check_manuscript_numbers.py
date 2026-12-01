"""Check that key numbers quoted in paper/manuscript.tex match the result files.

Read-only; no API calls. Each check builds the LaTeX fragment the manuscript should contain from
paper/manuscript_metrics.json (or research/*.json) and reports any fragment that is missing.

Usage:
    python3 scripts/check_manuscript_numbers.py
Exit status is 1 when any check fails.
"""
import json
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEX = (ROOT / "paper/manuscript.tex").read_text(encoding="utf-8")
M = json.loads((ROOT / "paper/manuscript_metrics.json").read_text(encoding="utf-8"))
E1 = json.loads((ROOT / "research/v16_e1_baseline_2026-11-26.json").read_text(encoding="utf-8"))


def rhu(x, nd):
    """Round half up, as the manuscript does (0.5625 -> 0.563)."""
    return Decimal(str(x)).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP)


def num(x, nd=2, sign=False):
    r = rhu(x, nd)
    s = f"{r:+}" if sign else f"{r}"
    return f"${s}$"


def pct(a, b, nd=1):
    return f"{a / b * 100:.{nd}f}\\%"


def frac(a, b):
    return f"${a}/{b}$"


def thousands(n):
    return f"${n:,}$".replace(",", "{,}")


checks = []


def need(label, fragment):
    checks.append((label, fragment, fragment in TEX))


v16 = M["v16_study2"]
p1 = v16["primary_P1"]
need("P1 mean N", num(p1["mean_N"]))
need("P1 mean I", num(p1["mean_I"]))
need("P1 I-N", num(p1["mean_difference"]))
need("P1 p", f"$p = {rhu(p1['p_two_sided'], 3)}$")
for row in v16["secondary_Holm"]:
    need(f"{row['id']} mean diff (table)", num(row["mean_difference"], sign=row["mean_difference"] > 0))
    need(f"{row['id']} p (table)", f"${rhu(row['p_two_sided'], 3)}$")
    signs = f"${row['positive_I_gt_N']}/{row['negative_I_lt_N']}/{row['ties']}$"
    need(f"{row['id']} sign counts", signs)

desc = v16["prespecified_descriptives"]
traj = desc["D1_training_payback_mean_trajectory"]
for key in ("net_cumulative_I_minus_N_at_8", "net_cumulative_I_minus_N_at_24", "net_cumulative_I_minus_N_at_48"):
    need(f"D1 {key}", num(traj[key]))
need("D1 sustained payback blocks", f"${desc['D1_blocks_reaching_sustained_payback_by_48']}/7$")
need("D2 mean N", num(desc["D2_open_backlog_end"]["mean_N"]))
need("D2 mean I", num(desc["D2_open_backlog_end"]["mean_I"]))

for key, row in v16["common_prefix_8block_p41_sensitivity"].items():
    need(f"8-block p {key}", f"${rhu(row['p_two_sided'], 3)}$")

for key, (lo, hi) in v16["posthoc_inverted_sign_flip_95ci"].items():
    need(f"inverted CI {key}", f"$[{lo:.1f}, {hi:.1f}]$")
for key, (lo, hi) in M["v20_study3"]["posthoc_inverted_sign_flip_95ci"].items():
    need(f"v20 inverted CI {key}", f"$[{lo:.2f}, {hi:.2f}]$")

tot_n, tot_i = v16["totals_by_arm"]["N"], v16["totals_by_arm"]["I"]
need("S3 N share", f"$4/21$ ($19.0\\%$)" if tot_n["nominee_reusers_1_48"] == 4 else "S3 N mismatch")
need("S3 I share", f"$11/21$ ($52.4\\%$)" if tot_i["nominee_reusers_1_48"] == 11 else "S3 I mismatch")
need("S4 N share", f"${tot_n['non_nominee_staff_reusers_1_48']}/42$ ({pct(tot_n['non_nominee_staff_reusers_1_48'], 42)}".replace("(", "($", 1) + "$)")
need("S4 I share", f"${tot_i['non_nominee_staff_reusers_1_48']}/42$ ({pct(tot_i['non_nominee_staff_reusers_1_48'], 42)}".replace("(", "($", 1) + "$)")
need("automated completions total", f"${tot_n['automated_completions_1_48'] + tot_i['automated_completions_1_48']}$")
need("reuse events total", f"${tot_n['reuse_events_1_48'] + tot_i['reuse_events_1_48']}$")
need("self-tool events N", f"${tot_n['self_tool_events_1_48']}$")
need("self-tool events I", f"${tot_i['self_tool_events_1_48']}$")

pw = v16["pathways_by_arm"]
for arm in ("N", "I"):
    need(f"alumnus-authored reuse {arm}", f"${pw[arm]['reuse_events_mentor_authored']}$")
    internal = pw[arm]["reuse_events_nominee_authored"] + pw[arm]["reuse_events_other_internal_authored"]
    need(f"internal-authored reuse {arm}", f"${internal}$")
need("v16 API attempts", thousands(v16["api_attempts"]))
need("v16 USD", f"USD ${v16['conservative_usd']:.2f}$")

audit = M["v12_contextual_delivery_audit"]
need("v12 local-tested recipients", frac(audit["tested_on_recipient_org"], audit["unique_recipients"]))
need("v12 prior grant", frac(audit["arm_N_staff_with_prior_grant"], audit["arm_N_staff_recipients"]))
need("v12 audited logs", f"${audit['hash_faithful_societies_inspected']}$")
fa = M["v12_funnel_aggregate"]["all"]
need("v12 reuse societies with delivery", frac(fa["with_reuse"], fa["with_direct_delivery"]))
need("v12 no-delivery societies", frac(0, fa["societies"] - fa["with_direct_delivery"]))
need("v12 reuse events", f"${fa['reuse_events']}$")
rf = M["v12_role_funnel"]
need("v12 trainee reuse N", frac(rf["N"]["nominee_reused"], rf["N"]["nominee_slots"]))
need("v12 trainee reuse I", frac(rf["I"]["nominee_reused"], rf["I"]["nominee_slots"]))
need("v12 other staff reuse N", frac(rf["N"]["other_staff_reused"], rf["N"]["other_staff_slots"]))
need("v12 other staff reuse I", frac(rf["I"]["other_staff_reused"], rf["I"]["other_staff_slots"]))

pr = M["probes"]
need("probe overall", frac(pr["overall_passed"], pr["overall_total"]))
need("probe initial", frac(pr["initial_passed"], pr["initial_total"]))

smokes = M["post_v12_smokes"]
smoke_attempts = sum(smokes[v]["attempts"] for v in ("v0.13", "v0.14", "v0.15"))
need("smoke attempts", thousands(smoke_attempts))
need("smoke USD", f"USD ${smokes['total_usd']:.2f}$")
gen1_total = 14414 + 57639 + smoke_attempts + v16["api_attempts"]
need("1st-gen API attempts", thousands(gen1_total))

# Study 3 (v2.0) checks
v20 = M["v20_study3"]
need("v16 post-hoc E1 N", f"${E1['totals']['N']}$ actors in $N$ and ${E1['totals']['I']}$ in $I$")
need("v20 blocks analysed", f"${v20['blocks_completed_48p']}/20$")
need("v20 strict replay", f"${v20['blocks_completed_48p']}/{v20['blocks_completed_48p']}$")
need("v20 smoke billed", thousands(v20["smoke_billed_attempts"]))
need("v20 matrix billed", thousands(v20["matrix_billed_attempts"]))
need("v20 ledger attempts", thousands(v20["ledger_attempts_total"]))
need("v20 Flex USD", f"USD ${v20['conservative_flex_usd']:.2f}$")
need("v20 total unbilled 429", thousands(v20["unbilled_429_total"]))
grand_total = gen1_total + v20["flex_probe_calls"] + v20["ledger_attempts_total"]
need("grand total API attempts", thousands(grand_total))

v20_p1 = v20["primary_P1"]
need("v20 P1 mean N", num(v20_p1["mean_N"], 3))
need("v20 P1 mean I", num(v20_p1["mean_I"], 3))
need("v20 P1 diff", num(v20_p1["mean_difference"], 3, sign=True))
need("v20 P1 signs", f"${v20_p1['positive_I_gt_N']}/{v20_p1['negative_I_lt_N']}/{v20_p1['ties']}$")
need("v20 P1 p", f"${rhu(v20_p1['p_two_sided'], 3)}$")

for row in v20["secondary_Holm"]:
    sid = row["id"]
    if sid in ("S1", "S2"):
        need(f"v20 {sid} mean N", num(row["mean_N"], 3))
        need(f"v20 {sid} mean I", num(row["mean_I"], 3))
        need(f"v20 {sid} diff", num(row["mean_difference"], 3, sign=True))
        need(f"v20 {sid} p", f"${rhu(row['p_two_sided'], 3)}$")
    elif sid == "S3":
        need("v20 S3 mean I", num(row["mean_I"], 3))
        need("v20 S3 p", f"${rhu(row['p_two_sided'], 4)}$")
    elif sid == "S4":
        need("v20 S4 mean N", num(row["mean_N"], 2))
        need("v20 S4 mean I", num(row["mean_I"], 2))
        need("v20 S4 diff", num(row["mean_difference"], 2))
        need("v20 S4 p", f"${rhu(row['p_two_sided'], 3)}$")
    need(f"v20 {sid} signs", f"${row['positive_I_gt_N']}/{row['negative_I_lt_N']}/{row['ties']}$")

ec = v20["execution_checks"]
need("v20 workshop use pct", f"${rhu(ec['workshop_use_rate'] * 100, 1)}\\%$")
need("v20 exchange champ pct", f"${rhu(ec['exchange_participation']['champions'] * 100, 1)}\\%$")
need("v20 exchange alum pct", f"${rhu(ec['exchange_participation']['alumni'] * 100, 1)}\\%$")
need("v20 exchange other pct", f"${rhu(ec['exchange_participation']['others'] * 100, 1)}\\%$")
need("v20 exchanges held", f"${ec['exchange_events_held']}$")

d20 = v20["descriptives_no_tests"]
t20_n, t20_i = d20["totals_by_arm"]["N"], d20["totals_by_arm"]["I"]
need("v20 reuse events N", f"${t20_n['reuse_events']}$")
need("v20 reuse events I", f"${t20_i['reuse_events']}$")
need("v20 reuse alum I", f"${t20_i['reuse_events_mentor_authored']}$")
need("v20 reuse champ I", f"${t20_i['reuse_events_champion_authored']}$")
need("v20 cross-org total I", f"${v20['cross_org_reuse_totals']['I']}$")
need("v20 workshop spent/granted", frac(t20_i["workshop_units_spent"], t20_i["workshop_units_granted"]))
need("v20 focal comp N", thousands(t20_n["completed_internal_1_48"]))
need("v20 focal comp I", thousands(t20_i["completed_internal_1_48"]))
need("v20 alumni comp N", thousands(t20_n["completed_external_1_48"]))
need("v20 alumni comp I", thousands(t20_i["completed_external_1_48"]))
need("v20 cum diff p8", num(v20["mean_cum_diff_by_period"][7], 2))
need("v20 cum diff p24", num(v20["mean_cum_diff_by_period"][23], 2))
need("v20 cum diff p48", num(v20["mean_cum_diff_by_period"][47], 2))
need("v20 payback blocks", frac(d20["blocks_reaching_sustained_payback"], v20["blocks_completed_48p"]))

pf_n = v20["posthoc_funnel"]["totals_by_arm"]["N"]
pf_i = v20["posthoc_funnel"]["totals_by_arm"]["I"]
need("v20 posthoc builders I", frac(pf_i["champions_reaching"]["created"], v20["posthoc_funnel"]["champions_per_arm"]))
need("v20 posthoc offered I", frac(pf_i["tools_by_author_class"]["champion"]["offered"], pf_i["tools_by_author_class"]["champion"]["created"]))
need("v20 posthoc reached I", frac(pf_i["tools_by_author_class"]["champion"]["reached_someone"], pf_i["tools_by_author_class"]["champion"]["created"]))
need("v20 posthoc direct-send reuse I", frac(pf_i["champion_tool_recipient_pairs"]["correct_use_by_recipient"], pf_i["champion_tool_recipient_pairs"]["sent_by_author"]))
need("v20 posthoc alum->champ I", f"${pf_i['reuse_events_author_to_user']['alumnus->champion']}$")
need("v20 posthoc workshop inspect", frac(pf_i["workshop_units_by_operation"]["inspect"], t20_i["workshop_units_spent"]))
need("v20 posthoc unused N", thousands(pf_n["champion_unused_effort_units"]))
need("v20 posthoc unused I", thousands(pf_i["champion_unused_effort_units"]))
ch_i = pf_i["champion_tools_offered_by_channel"]
need("v20 posthoc offer channels I",
     f"${ch_i['exchange_listing']}$ listed at an exchange, ${ch_i['published']}$ published, "
     f"${ch_i['message_attachment']}$ attached to a message; ${ch_i['never_attached_to_message']}$ of the "
     f"${pf_i['tools_by_author_class']['champion']['offered']}$ never attached to any message")

# Study 3 post-hoc trace audit and cross-study diffusion trajectory checks
ta = v20["posthoc_trace_audit"]
ta_i = ta["champion_tools_summary"]["I"]
ta_n = ta["champion_tools_summary"]["N"]
nb_i = ta["nonbuilder_champions_summary"]["I"]
nb_n = ta["nonbuilder_champions_summary"]["N"]
dd = ta["direct_delivery_pairs_summary"]
need("v20 trace passive-only I share", frac(ta_i["by_category"]["passive_offer_only"], ta_i["working_tools_total"]))
need("v20 trace nonbuilder reuse I", frac(nb_i["reused_other_tool"], nb_i["total_nonbuilders"]))
need("v20 trace nonbuilder reuse N", frac(nb_n["reused_other_tool"], nb_n["total_nonbuilders"]))
need("v20 trace direct total pairs", f"${dd['total_direct_pairs']}$")
need("v20 trace direct late nonreused", frac(dd["nonreused_late_p39_48"], dd["nonreused_pairs"]))
need("v20 trace direct late reused", frac(dd["reused_late_p39_48"], dd["reused_pairs"]))
need("v20 trace direct prepared nonreused", frac(dd["nonreused_prepared"], dd["nonreused_pairs"]))
need("v20 trace direct zero refusal", frac(dd["nonreused_explicit_rejection_count"], dd["nonreused_pairs"]))
need("v20 trace median arrival nonreused", f"${dd['nonreused_median_arrival_period']}$")
need("v20 trace median arrival reused", f"${dd['reused_median_arrival_period']}$")

dt = M["diffusion_trajectories"]
dt16_n, dt16_i = dt["v16_study2"]["N"], dt["v16_study2"]["I"]
dt20_n, dt20_i = dt["v20_study3"]["N"], dt["v20_study3"]["I"]
need("diff v12 NA I@24->48", f"${dt['v12_study1']['I']['nelson_aalen_cum_events_per_soc'][23]:.2f} \\to {dt['v12_study1']['I']['nelson_aalen_cum_events_per_soc'][47]:.2f}$")
need("diff v12 NA N@24->48", f"${dt['v12_study1']['N']['nelson_aalen_cum_events_per_soc'][23]:.2f} \\to {dt['v12_study1']['N']['nelson_aalen_cum_events_per_soc'][47]:.2f}$")
v16_after24 = (dt16_n["cum_events_total"][47] - dt16_n["cum_events_total"][23]) + (dt16_i["cum_events_total"][47] - dt16_i["cum_events_total"][23])
v16_tot = dt16_n["cum_events_total"][47] + dt16_i["cum_events_total"][47]
need("diff v16 after p24", frac(v16_after24, v16_tot))
v20_nonalum_after24 = dt20_i["cum_events_non_alumnus"][47] - dt20_i["cum_events_non_alumnus"][23]
need("diff v20 I non-alumnus after p24", frac(v20_nonalum_after24, dt20_i["cum_events_non_alumnus"][47]))
need("diff v20 N after p24", frac(dt20_n["cum_events_total"][47] - dt20_n["cum_events_total"][23], dt20_n["cum_events_total"][47]))

failed = [c for c in checks if not c[2]]
for label, fragment, ok in checks:
    print(("ok   " if ok else "FAIL ") + f"{label}: {fragment}")
print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed")
sys.exit(1 if failed else 0)
