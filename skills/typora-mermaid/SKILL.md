---
name: typora-mermaid
description: >-
  生成在 Typora 中查看的 Markdown Mermaid 图时使用。Typora 内置 Mermaid 版本较旧，
  新语法会导致整张图渲染成空白。TRIGGER：在 .md 文档里写 Mermaid 流程图/图表，
  且文档要用 Typora（或未知/较旧渲染器）打开。SKIP：目标平台是 github.com /
  GitCode 新版等已知支持新版 Mermaid 的渲染器。
---

# Typora 兼容的 Mermaid 图

Typora 内置的 Mermaid 版本偏旧。用新语法时，Typora 不会报错、也不显示代码，而是**整张图渲染成一片空白**。为避免逐个试错，生成图时一次性遵循下列保守语法。

## 必守规则（违反 → 该图在 Typora 里空白）

1. 用 `graph TD/LR/BT`，**不要用 `flowchart`** 关键字。
2. **不要用 `subgraph`**（尤其 `subgraph ID["标题"]` 这种带 ID + 方括号标题的形式）。需要分组时，把组名写进节点文字的第二行，用 `<br>` 分隔。
3. 所有节点 / 判定框文字**加引号**：`A["文字"]`、`D{"判定?"}`。
4. 边标签只用**纯文字**：不要 `=`（如 `drift=false`），也不要 `≠` `≥` `≤` `→` `%` `@` `:` `~`。改写成「无 drift」「返回码非 0」「超过 5 pct」等。
5. 连线标签里**不要出现 `--`**（如 `--check` / `--write`）——双横线会被当成连线符。写成 `check` / `write`。
6. 不要 HTML 实体 `&gt;` / `&lt;`、不要 `{v}` 花括号占位、不要 emoji（✅ ❌ ⚠）、不要圈号 `①②③`。
7. `<br>` 换行，以及**引号内**节点文字里的全角括号 `（）`，是**安全**的。

## 判断法则

- Typora 里图**空白** ≈ 语法不兼容。
- 若 Typora 里显示成**代码块**（能看到 ```` ```mermaid ````），则是图表渲染功能被关：`文件 → 偏好设置 → Markdown → 图表` 勾上后**完全重启** Typora。

## 反例 → 正例

```mermaid
%% ❌ 会在 Typora 空白的写法
flowchart TD
    subgraph G["开发者手写（唯一入口）"]
        A["versions/{v}/version.yaml"]
    end
    A -->|drift=false| B["sync --check"]
    B -. "--write 回写" .-> A
```

```mermaid
%% ✅ Typora 可渲染
graph TD
    A["version.yaml<br>开发者手写 唯一入口"]
    B["sync check"]
    A -->|无 drift| B
    B -.->|write 回写| A
```

## 例外

目标平台是 **github.com / GitCode 新版**（Mermaid 版本较新）时，可放宽使用 `flowchart` / `subgraph` / 更丰富的样式。规则只在面向 Typora 或未知渲染器时强制。

## 无法本地渲染验证时

`@mermaid-js/mermaid-cli`（`mmdc`）需要 Chromium。若环境无浏览器 / 网络受限装不上，就只能靠上述规则自检 + 用户在 Typora 里目视确认。此时优先**一次性用保守语法产出**，别指望渲染验证。
