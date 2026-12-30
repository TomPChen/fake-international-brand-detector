# Fake International Brand Detector

检测「假国际品牌」（伪装成国外品牌的国货），通过七项维度验证品牌国际化真实性：海外官网、海外销售渠道、跨境电商记录、海外媒体曝光、WHOIS 注册地、商标注册时间线、销售渠道运营者国籍。

技能定义与使用说明见 [`SKILL.md`](SKILL.md)。

## 仓库结构

| 路径 | 说明 |
| --- | --- |
| `SKILL.md` | 技能定义：触发条件、判定规则、用法、输出示例 |
| `scripts/detect_brand.py` | 四项核心检测（官网 + RDAP 域名年龄、海外销售渠道、跨境销售、媒体曝光） |
| `scripts/detect_brand_v2.py` | 七项版检测；WHOIS 注册地改用 RDAP，商标时间线 / 卖家国籍标记为 `unverified` |
| `scripts/detect_brand_real.py` | 早期真实数据抓取版脚本 |
| `scripts/detect_brand_v2_simple.py` | 简化版（内置已知品牌白名单） |
| `scripts/verify_brand_simple.py` | 辅助校验脚本 |
| `reference/` | API 列表、质量标准、品牌示例数据 |
| `sample/` | 测试用品牌数据 |

## 应用修复补丁（clone → bundle fetch → 合并 → 推送）

以下流程用于把外部提供的修复补丁（`fake-international-brand-detector-fix.bundle`）应用到仓库并推送到 `main`。

### 前置条件

- 已安装 Git，且能访问 `https://github.com/TomPChen/fake-international-brand-detector.git`
- 拥有仓库写权限：使用 PAT（`repo` 权限）或已安装 GitHub App（`CodeBuddy-Connector`，`Contents: Read and write`）
- 本地已有 bundle 文件：`fake-international-brand-detector-fix.bundle`

### 步骤

```bash
git clone https://github.com/TomPChen/fake-international-brand-detector.git
cd fake-international-brand-detector
git fetch /path/to/fake-international-brand-detector-fix.bundle main:fix-branch
git merge --ff-only fix-branch && git push origin main
```

各步骤说明：

1. `git clone`：克隆远端仓库，默认落在 `main` 分支。
2. `git fetch <bundle> main:fix-branch`：把 bundle 里的 `main` 取到本地新分支 `fix-branch`，不改动当前工作区。
3. `git merge --ff-only fix-branch`：只允许快进合并。内容一致时会输出 `Fast-forward` 并更新文件。
4. `git push origin main`：把合并后的 `main` 推送到远端。

> 将 `/path/to/` 替换成 bundle 文件的实际路径。

### 预期输出

首次应用补丁时，合并输出类似：

```text
Updating e822227..ced3c04
Fast-forward
 SKILL.md                          |  14 +-
 scripts/detect_brand.py           | 588 +++++++++++++--------------------
 scripts/detect_brand_real.py      |   4 +-
 scripts/detect_brand_v2.py        | 603 ++++++++----------------------------
 scripts/detect_brand_v2_simple.py |   2 +-
 5 files changed, 432 insertions(+), 779 deletions(-)
```

### 校验

```bash
git log --oneline -3
git ls-remote origin refs/heads/main
```

`git log` 应能看到提交 `fix: 修复检测脚本 bug 并适配 WorkBuddy 技能格式`（作者 TomPChen），`git ls-remote` 返回的 `main` 指向与该提交一致的 SHA（如 `ced3c04` 及其后续提交）。

## 常见情况

| 现象 | 说明与处理 |
| --- | --- |
| `Already up to date.` + `Everything up-to-date` | 远端已包含补丁提交。流程是幂等的，重复执行不会产生变更，属正常结果。 |
| `fatal: Not possible to fast-forward` | 本地 `main` 与 `fix-branch` 出现分叉。先 `git pull --ff-only origin main` 对齐远端，或改用 `git rebase` 后再合并；不要用 `--force` 强推。 |
| `fatal: could not read Username for 'https://github.com'` | 沙箱 / 终端没有 Git 凭据。配置 PAT 或 OAuth 凭据后再 `git push`。 |
| `403 Resource not accessible by integration` | 授权未包含写权限，或 GitHub App 只完成 OAuth 授权而未**安装**到账号/仓库。安装 `CodeBuddy-Connector` 并确认 `Contents: Read and write`。 |
| 合并中断或想回到干净状态 | `git merge --abort`，或重新 clone 后重跑以上步骤。 |

### 离线从 bundle 初始化仓库

没有网络或想先看 bundle 内容时，可先直接克隆 bundle：

```bash
git clone /path/to/fake-international-brand-detector-fix.bundle repo
```

## 本次修复内容（2026-12-30，提交 `ced3c04`）

- `SKILL.md`：补充 YAML frontmatter，路径适配到 `~/.codebuddy/skills`
- `scripts/detect_brand.py`：品牌名规范化、RDAP 替代 whois、Tavily 替代失效的 Amazon 抓取、区分「未验证」与「0 分」
- `scripts/detect_brand_v2.py`：移除硬编码 CN 红旗与占位数据，未实现项标记 `unverified`
- 修复 Python 3.11 f-string 语法问题

## License

MIT License - 自由用于商业和学术研究
