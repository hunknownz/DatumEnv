# Third-Party Notices & Acknowledgements

DatumEnv is an original codebase written for precision-manufacturing agent
evaluation and synthetic data generation. Its architecture draws inspiration
from the following open-source projects, whose licenses and contributions we
gratefully acknowledge:

1. **Health Agent Environment (HAEnv)** — Theta Health (MIT License)
   - Architectural inspiration for the domain-independent verifier core
     (`vintage`, semantic `fingerprint`, non-compensatory hard-gate multiplier,
     noise-floor / degenerate-ceiling audit), 5-layer isolation kernel,
     generation-time anti-shortcut audit (`SA-0..SA-10`), `fact/gold/knob`
     provenance separation, plugin `MountTable`, and minimal MCP serving.
   - https://github.com/thetahealth/Health-Agent-Environment

2. **CADGenBench** — Hugging Face `HuggingAI4Engineering` (Apache-2.0 License)
   - Inspiration for tool-agnostic STEP evaluation with a hard CAD validity
     gate and orthogonal Shape / Interface / Topology (Betti) scoring plus
     no-op renormalization for CAD editing tasks.
   - https://github.com/huggingface/cadgenbench

3. **cad-design-review** — RamunasSab (MIT License)
   - Inspiration for deterministic AST-evaluated machining DFM rule tables,
     ISO 286 fits, 1D tolerance stack-up checks, and the "never guess missing
     fields" review contract.
   - https://github.com/RamunasSab/cad-design-review

4. **CAD-bench** — CAD-bench contributors
   - Inspiration for declarative mechanical part verification contracts and
     classic CNC part families (flanges, slotted plates, L-brackets).
   - https://github.com/CAD-bench/cad-bench

5. **MechVQA** — ICML 2026
   - Inspiration for mechanical drawing capability taxonomy
     (`Recognition / Reasoning / Judging`) in synthetic VLM data exports.
   - https://github.com/xiaofengShi/MechVQA
