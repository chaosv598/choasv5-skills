# choasv5-skills

个人 Claude Code 技能 / 能力沉淀仓库。每个能力是一个 `skills/<name>/SKILL.md`，遵循 Claude Code Skill 格式（带 `name` + `description` frontmatter），可直接被 Claude Code 安装使用。

## 技能清单

| 技能 | 说明 | 触发场景 |
|---|---|---|
| [typora-mermaid](skills/typora-mermaid/SKILL.md) | Typora 兼容的 Mermaid 保守语法 | 在 Typora（或未知/旧渲染器）里查看的 .md 中画 Mermaid 图 |
| [openeuler-kernel-ci](skills/openeuler-kernel-ci/SKILL.md) | openEuler CI/CD 单 PR 流水线分析：Jenkins console + bot 评论 → 3 项指标 + 完整时间线 JSON | 分析 openEuler 仓库（kernel / iSulad / A-Tune / stratovirt / bishengjdk-8 等）某条 PR 的 CI 耗时、定位瓶颈阶段 |

> `openeuler-kernel-ci` 使用前需要 GitCode Access Token（用户自备，不在 skill 内），从 https://gitcode.com/settings/tokens 申请 `read_api` 即可。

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
