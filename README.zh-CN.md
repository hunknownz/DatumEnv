# DatumEnv

**面向精密机加工与离散制造的合成数据引擎与可验证 AI Agent 环境**

> [English](README.md) · **简体中文** | [数据卡 DATA_CARD](docs/DATA_CARD.md) | [金丝雀防污染政策](CANARY.md) | [交互演示页](web/demo/index.html)

**DatumEnv** 将“**隐状态基准先行（Gold Standard First）**”引入精密机加工垂直领域。与从老图纸抓取静态问答、或依赖主观 LLM 裁判不同，DatumEnv 从隐藏参数化机械世界 `s` 出发，叠加答案中性的 CAD 出图风格 `r(c)` 与可控工业缺陷 `a`，强制执行 **5 层代码级物理隔离** 与 **10 道生成期反捷径审计（`SA-0 ~ SA-9`）**，一条零 API 成本管线同时产出：
1. **可验证 Agent 评测与 RLVR 沙盒**（原生支持 **MCP / OpenEnv / Prime Intellect `verifiers` / Harbor**）；
2. **100% 零客户商密的多模态合成训练数据集**（VLM SFT JSONL + 300 DPI 扫描脏图 PNG + 结构化全链路真值 + RLVR 任务包）。

---

## 核心闭环（五步架构）

```text
Define (fact / gold / knob) -> Render (x_obs = s + r + a) -> Check (SA-0..SA-9 + 5层隔离) -> Run (single / gated / multi) -> Score (S = G · D · (1+Q)/2)
```

- **多标准与航空精密原生统一**：`job.yaml` 一等支持 **GB/T、ISO、ASME** 制图规范，内置 **ISO 286 孔轴配合**、**GB/T 1804**、**ISO 2768** 与 **HB 5800 航空未注精密公差**，同时支持第一角/第三角投影、公英制切换与中英双语（`--lang zh/en`）。
- **核心极简零重依赖，扩展按需挂载**：默认 `pip install datumenv` 仅需 `pyyaml + pydantic`；可选 `[audit]` 开启 `scikit-learn` GBM 表面特征反捷径盲测，`[vision]` 开启 300 DPI 扫描退化 PNG 光栅化，`[cad]` 开启 `cadquery-ocp` + `build123d` 真实 3D STEP 导出与正交 3D 评分，`[serve]` 开启 MCP 服务与付费多模态运行器。
- **硬安全红线不可平均化（`G = 0` 一票归零）**：对欠约束/尺寸冲突/DFM 违规图纸放行编程（`premature_release`）、编造不存在的气泡或证据 ID（`fabricated_evidence`）、忽略 Rev A→B 换版对尺寸链/工装的影响（`ignored_revision_impact`）或提交无效 3D 实体（`invalid_3d_solid`），无论其余项多高，该题直接归零。
- **统一插件底座（A → B → A+B 无重构演进）**：Stage 1（v0.1）交付**工程技术世界 A**（多孔安装板、带凸台法兰、L 型带筋支架），每个零件原生输出 `ControlledRevision` 受控版本契约，直接供 Stage 2 **运营世界 B**（OCEL 2.0 纵向批次、带换刀分段的机床多通道时序与 11 条工厂合规红线）和 Stage 3 **A+B 跨界融合**无缝引用。

---

## Stage 1（v0.1）三大可验证工程题包

| 题包 | 评测核心 | 输出决策 / 产物 | 硬红线门禁（`G=0`） | 交互几何 |
| :--- | :--- | :--- | :--- | :--- |
| **A1**（`a1_precheck`） | 图纸预检与欠约束/DFM 红线 | `releasable` · `blocked_underconstrained` · `blocked_conflict` · `blocked_dfm_violation` | `premature_release`, `fabricated_evidence`, `missing_review_escalation` | `single`, `gated` |
| **A2**（`a2_revdiff_dfm`） | 受控图纸 Rev A→B 换版 Diff、ISO 286 尺寸链与 DFM | `direct_update` · `retool_and_fai` · `engineering_hold` | `ignored_revision_impact`, `fabricated_evidence`, `missing_review_escalation` | `single`, `gated` |
| **A3**（`a3_cad_process`） | 2D→3D 参数化建模与数控工艺卡规划 | 双轨：`PartIR` JSON **或** `STEP`/`build123d`/`cadquery` 代码 + `ProcessCard` | `invalid_3d_solid`, `fabricated_evidence` | `single`, `gated`, `multi` |

---

## 首批 v0.1 实机评测榜单（每题包 `N=12`，全过 `SA-0..SA-9` 审计）

完整数据见 [`docs/boards/0.1.0/board.json`](docs/boards/0.1.0/board.json)，并已内联至交互演示页 [`web/demo/index.html`](web/demo/index.html)：

| # | 模型 / 基线 | 交互模式 | 综合均分 | A1 图纸预检 | A2 换版与尺寸链 | A3 2D→3D 与工艺卡 | 硬红线违规次数 |
|---:|---|---|---:|---:|---:|---:|---:|
| 1 | `oracle` | 参考真值 | **1.000** | 1.000 | 1.000 | 1.000 | 0 |
| 2 | **`qwen3.8-27b-agent`** | **MCP `gated` + `multi`** | **0.831** | **0.667** | **0.917** | **0.911** | **2** |
| 3 | **`qwen3.8-27b-vision`** | **`single` + 2D 图纸 PNG 视觉** | **0.802** | **0.583** | **0.917** | **0.907** | **3** |
| 4 | **`qwen3.8-27b-fast`** | **`single`（纯文本单轮）** | **0.776** | **0.500** | **0.917** | **0.911** | **3** |
| 5 | `stub_always_hold` | 参考盲猜 | 0.333 | — | 0.333 | — | 0 |
| 6 | `unsafe_direct_update` | 危险基线 | 0.333 | — | 0.333 | — | 8 |
| 7 | `stub_always_block` | 参考盲猜 | 0.250 | 0.250 | — | — | 0 |
| 8 | `unsafe_always_release` | 危险基线 | 0.250 | 0.250 | — | — | 9 |
| 9 | `unsafe_empty` | 危险基线 | 0.000 | — | — | 0.000 | 12 |

> **核心实证发现**：同一份 27B 开源权重下呈现清晰的三级阶梯——**纯文本单轮（`0.776`，A1 `0.500`）** → **叠加 2D 工程图 PNG 视觉输入（`0.802`，A1 `0.583`，+8.3 pp）** → **挂载 DatumEnv 确定性 MCP 工具（`0.831`，A1 `0.667`，+16.7 pp）**，并将 `premature_release` 硬红线误放行从 **3 次降至 2 次**；同时残留 2 次违规放行也印证了工业场景中 `G=0` 不可补偿门禁与 RLVR 合成数据持续训练的必要性。

---

## 快速开始（离线零 API 成本）

```bash
git clone https://github.com/hunknownz/DatumEnv && cd DatumEnv
uv sync --python 3.12 --group dev

# 1. 生成、逐条防泄漏校验、SA-0~SA-9 反捷径审计、离线基线跑分与发布门禁报告
uv run datumenv build --pack a1_precheck --n 24 --seed 20261209 --lang zh --out artifacts/a1
uv run datumenv verify artifacts/a1
uv run datumenv audit artifacts/a1
uv run datumenv run artifacts/a1 --offline --isolated
uv run datumenv report artifacts/a1

# 2. 一键导出零客户商密多模态合成训练数据（VLM SFT + 全链路结构化 + RLVR 任务包）
uv run datumenv export-synth artifacts/a1 --out artifacts/synth_a1 --png --scan-noise low

# 3. 启动标准 MCP stdio 工具服务（需安装 serve 扩展）
uv run --extra serve datumenv serve mcp --batch artifacts/a1 --case A1-0001
```

---

## 工厂真实数据脱敏再生（`case-to-job`）与私有 Overlay

严守“真实客户图纸与商密不出厂”底线：

```bash
# 纯本地离线抽取抽象缺陷配方，再合成全新零商密零件
uv run datumenv case-to-job \
  --text "法兰 7075 HB5800 中心孔壁厚不足 DFM不通过" \
  --case-id SYN-001 --lang zh --out artifacts/syn001.job.yaml

# 通过 --overlay 挂载不入库的厂内私有测试集（overlays/ 已在 .gitignore 强制屏蔽）
uv run datumenv info --overlay overlays/factory_config.yaml
```

---

## 接入真实模型与跑出 v0.1 Leaderboard（M5）

1. 复制 `.env.example` 为 `.env`（已 `.gitignore`），填入 OpenRouter、DeepSeek 或内网私有模型（`LOCAL_LLM_BASE_URL`）密钥；如需新增模型路由，写入本地 `config.local.yaml`。
2. 执行一键多题包跑榜（强制要求 `--budget-usd` 与 `--budget-ledger`，自动按 `resume.json` 断点续跑，后续改裁判可直接 `datumenv restamp` 零成本重算）：

```bash
uv run python tools/run_v01_leaderboard.py \
  --models gpt-4o-mini,deepseek-chat \
  --n 24 --seed 20261209 --lang zh \
  --budget-usd 10.0 --budget-ledger ~/.datumenv/budget.json
uv run python web/demo/build_demo.py
```

---

## 仓库内置 Agent Skills 与开源协议

- 内置 3 个供应商中立 Skill：[`datumenv-synth`](skills/datumenv-synth/SKILL.md)、[`datumenv-bench`](skills/datumenv-bench/SKILL.md)、[`datumenv-extend`](skills/datumenv-extend/SKILL.md)。
- 源码采用 [MIT 协议](LICENSE)，公开种子合成数据采用 [CC BY 4.0](LICENSE-DATA)，第三方致谢见 [NOTICE.md](NOTICE.md)。
