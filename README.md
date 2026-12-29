# choasv5-skills

个人 Claude Code 技能 / 能力沉淀仓库。每个能力是一个 `skills/<name>/SKILL.md`，遵循 Claude Code Skill 格式（带 `name` + `description` frontmatter），可直接被 Claude Code 安装使用。

## 技能清单

| 技能 | 说明 | 触发场景 |
|---|---|---|
| [typora-mermaid](skills/typora-mermaid/SKILL.md) | Typora 兼容的 Mermaid 保守语法 | 在 Typora（或未知/旧渲染器）里查看的 .md 中画 Mermaid 图 |
| [openeuler-kernel-ci](skills/openeuler-kernel-ci/SKILL.md) | openEuler CI/CD 单 PR 流水线分析：Jenkins console + bot 评论 → 3 项指标 + 完整时间线 JSON | 分析 openEuler 仓库（kernel / iSulad / A-Tune / stratovirt / bishengjdk-8 等）某条 PR 的 CI 耗时、定位瓶颈阶段 |
| [vllm-ascend-recipe-nightly](skills/vllm-ascend-recipe-nightly/SKILL.md) | vLLM-Ascend Recipe overlay 与 Nightly SIT 用例的开发、校验和 CI 排障 | 新增/修改 Recipe 或 Nightly 用例、本地渲染校验、排查 Recipe/Nightly PR CI |
| [vllm-ascend-nightly-dashboard](skills/vllm-ascend-nightly-dashboard/SKILL.md) | vLLM-Ascend Nightly 性能仪表盘：4 个 recipe case 的真实 Actions 数据、Recipe/SIT 回退、硬件/失败原因、可离线打开的页面与完整构建/刷新代码 | 生成/更新 Nightly 性能看板，分析 A2/A3/A5、Qwen3.6/Qwen4 的 run、失败和基线变化，扩展 run/stage |

> `openeuler-kernel-ci` 使用前需要 GitCode Access Token（用户自备，不在 skill 内），从 https://gitcode.com/settings/tokens 申请 `read_api` 即可。
>
> `vllm-ascend-nightly-dashboard` 的页面可直接打开；刷新 `logs/` 和 metadata 需要已登录的 `gh` CLI，日志不入库。
> 在线看板：<https://chaosv598.github.io/choasv5-skills/>（2026-12-29 快照）。

## 目录结构

```
skills/
  <skill-name>/
    SKILL.md        # frontmatter(name, description) + 正文（必需）
    *.py / *.sh     # 可选：skill 配套脚本
    *.md            # 可选：support docs / 示例输出
```

## 怎么用

### 作为 Claude Code 技能安装
把某个 `skills/<name>/` 目录放到 Claude Code 能识别的技能位置（个人技能目录或项目 `.claude/skills/`），Claude 会按 `description` 里的 TRIGGER 自动决定何时启用。

### 直接当参考文档看
每个 SKILL.md 本身就是一份自洽的能力说明，直接阅读即可。

## 新增一个技能

1. 建目录 `skills/<kebab-name>/`
2. 写 `SKILL.md`，frontmatter 至少含：
   ```yaml
   ---
   name: <kebab-name>
   description: 何时使用（写清 TRIGGER 与 SKIP，便于自动匹配）
   ---
   ```
3. 正文写清规则 / 反例正例 / 例外
4. 在本 README「技能清单」加一行
