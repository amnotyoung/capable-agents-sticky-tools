# Capable Agents, Sticky Tools (`AI-Champ-MAS`)

Companion code, frozen protocols, experimental outputs, and manuscript assets for:

> **Capable Agents, Sticky Tools: Tool-Diffusion Experiments with LLM Agents Inspired by a South Korean Public-Sector AI Champion Program**  
> Wooyoung Kim, Jui Park, and Hosang Shin (December 2026)\
> Manuscript PDF: [`paper/manuscript.pdf`](paper/manuscript.pdf) · LaTeX source: [`paper/manuscript.tex`](paper/manuscript.tex)

---

## Overview

`AI-Champ-MAS` is a multi-period generative agent-based model (ABM) / multi-agent system (MAS) studying where employee-authored Python automation tools spread or stall across organizational boundaries when every step—authoring, discovery, permissioning, delivery, setup, and execution—is optional, costly, and deterministically scored against ground truth.

Across two model generations and three studies (`183,516` billed or ledger-recorded API attempts), the repository preserves:
- **Study 1 (`v0.5`–`v0.12`, exploratory, `L0 = 0.5`):** Cross-version behavioral trajectories and the `v0.12` `2 × 5` architecture matrix (`42` societies across `21` matched pairs), plus isolated capability probes (`432` single-turn checks).
- **Held Intermediate Protocols (`v0.13`–`v0.15`, Appendix A):** Three SHA-256 frozen protocols audited and held after excluded mechanical smoke checks (`v0.13` cold tool injection, `v0.14` workload calibration, `v0.15` statutory accountability).
- **Study 2 (`v0.16`, confirmatory, `L2 = 1.5`):** Hash-frozen upper-bound overload stress test (`8` matched blocks, `7/7` completed blocks passing byte-exact saved-response replay).
- **Study 3 (`v2.0`, confirmatory, `L1 = 1.125`):** Second-generation hash-frozen experiment placing both focal agencies and external alumni under calibrated clerical overtime load (`20` matched blocks, `19/19` completed blocks passing byte-exact saved-response replay), adding an own-agency workshop budget (`C1`), hub-leader role/label (`C2`), and `5` cross-agency exchange events (`C3`).

> **Scope note:** This research is a simulation study inspired by published elements of South Korea's AI Champion initiative; it uses no operational data from the real program and is not an evaluation of that program.

---

## Repository Structure

```text
├── ai_champ_mas/          # 1st-gen core simulation engine, tasks, Seatbelt sandbox & replay (v0.5–v0.12)
├── ai_champ_mas_v13/      # Frozen v0.13 cold-injection extension (Appendix A)
├── ai_champ_mas_v14/      # Frozen v0.14 workload-regime extension (Appendix A)
├── ai_champ_mas_v15/      # Frozen v0.15 accountability extension (Appendix A)
├── ai_champ_mas_v16/      # Study 2 (v0.16) confirmatory overload package
├── ai_champ_mas_v20/      # Study 3 (v2.0) 2nd-gen working-alumni & champion-bundle package
├── configs/               # Frozen per-version and per-seed experiment configurations
├── prompts/               # System, persona, and institutional prompt templates
├── research/              # SHA-256 frozen protocols, prespecified results, and post-hoc pathway audits
├── scripts/               # Freeze, runner, deterministic replay, audit, and number-check scripts
├── tests/                 # Offline unit & invariance test suite (zero API calls)
└── paper/                 # Manuscript TeX/PDF, figures, audited metrics JSON, and asset builder
```

Multi-gigabyte raw API call directories (`runs/`, ~15 GB) are omitted from Git storage; all SHA-256 protocol manifests, run/analysis provenance records, prespecified outputs, and post-hoc trajectory audits are archived in `research/`.

---

## Platform Requirements & Offline Verification (Zero API Calls)

- **Simulation & replay (`run`, `resume`, `replay`):** Executing live simulations or bit-exact saved-response replay requires **macOS** because isolated Python tool execution runs inside `/usr/bin/sandbox-exec` (Seatbelt); there is no non-macOS execution fallback.
- **Offline verification & figure reproduction:** Requires Python 3.11+ with `numpy` and `matplotlib` (cross-platform; no macOS or API key required). All verification commands below run completely offline from preserved JSON records in `research/` and never modify frozen files:

```bash
# 1. Verify all 141 numbers quoted in paper/manuscript.tex against result JSONs
python3 scripts/check_manuscript_numbers.py

# 2. Rebuild paper/manuscript_metrics.json and all 6 manuscript figures from preserved records
python3 paper/build_manuscript_assets.py

# 3. Run the offline unit and protocol-invariance test suite
python3 -m unittest discover -s tests
```

To compile `paper/manuscript.tex` with `pdfLaTeX` (TeX Live):

```bash
cd paper
pdflatex -interaction=nonstopmode manuscript.tex
pdflatex -interaction=nonstopmode manuscript.tex
pdflatex -interaction=nonstopmode manuscript.tex
```

---

## Citation

```bibtex
@article{kim2026capable,
  title   = {Capable Agents, Sticky Tools: Tool-Diffusion Experiments with LLM Agents Inspired by a South Korean Public-Sector AI Champion Program},
  author  = {Kim, Wooyoung and Park, Jui and Shin, Hosang},
  year    = {2026},
  month   = dec,
  note    = {arXiv preprint}
}
```

---

## License

- **Code** (`ai_champ_mas*/`, `scripts/`, `tests/`, `demo/`, `paper/build_manuscript_assets.py`): [MIT License](LICENSE)
- **Data, frozen protocols, figures, and manuscript** (`research/`, `configs/`, `prompts/`, `paper/`): [CC BY 4.0](LICENSE)
