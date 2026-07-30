# LangBot Lark Card Patch

[English](README.md) | [中文](README.zh-CN.md)

通过将修补后的 `lark.py` 叠加（overlay）到 [LangBot](https://github.com/langbot-app/LangBot)
的 Docker 容器中，自定义飞书 / Lark 的**流式回复卡片**（streaming-reply card），无需构建自定义
镜像。它对每张流式卡片做两处改动：

1. **卡片头部（Header）** —— 移除顶部硬编码的 "LangBot" 头部（文字 + 图标）。
2. **卡片底部（Footer）** —— 改写底部的 AI 免责声明。

> ⚠️ **本工具与特定 LangBot 版本强耦合。** 在部署或升级前，请先阅读
> [§ 版本耦合](#版本耦合--langbot-v4105)。本补丁基于 **LangBot v4.10.5**。

---

## 版本耦合 —— LangBot v4.10.5

补丁工具**不使用**稳定的 API，而是通过对 LangBot 的 Lark 平台适配器
（`src/langbot/pkg/platform/sources/lark.py`）的源码做*结构性文本匹配*来工作：

- **头部**通过一个详尽的正则（`tools/_patch_lark.py` 中的 `_HEADER_DIV_PATTERN`）匹配，精确锁定
  头部 `div` 字典的结构 —— `'tag': 'div'` → `'text': { … 'content': 'LangBot' … }` →
  `'icon': { 'tag': 'custom_icon', 'img_key': … }`。
- **底部**通过一个精确的子串（`_FOOTER_DISCLAIMER_OLD`）匹配。

如果 LangBot 重构了这个字典（重命名键、改变结构、不再用 `'LangBot'` 作为 content），或改写了
免责声明的措辞，匹配数量会降到零，**该版本将无法再生成补丁。**

**基于：** LangBot **v4.10.5**（镜像 `rockchin/langbot`，从镜像内 `/app/pyproject.toml` 读到的
`version = "4.10.5"`）。

**设计上的安全保证：** `regen-lark-patch.sh` 会先执行一次 `--dry-run`。如果头部 / 底部的匹配数量
低于最小值，脚本会以非零状态退出，并**保持已有的 `patches/lark.py` 不变** —— 运行中的容器继续
使用上一次的补丁。它绝不会悄悄生成一个坏文件。

**始终核对你要打补丁的版本。** 脚本会打印：

```
>> patching against rockchin/langbot:<tag> (version = "4.10.5")
```

请确认这一行版本号。如果显示的不是你预期的（例如 `4.10.6`），说明有人往本地缓存里拉入了更新的
镜像 —— 先停下来核对清楚再继续。镜像 ID 的交叉校验流程见
[运维手册](./docs/superpowers/plans/2026-07-22-lark-patch-server-runbook.md)。

---

## 底部免责声明改写

底部字符串的两处出现（卡片创建 + 布局更新）都会被替换。灰色的
`<font color="grey-600">…</font>` 包裹层保留不变，只改内部文字：

| | 文本 |
|---|---|
| **改写前** | 以上内容由 AI 生成，仅供参考。更多详细、准确信息可点击引用链接查看 |
| **改写后** | 以上内容由AI生成，仅供参考，建议联系所在社区核实确认。 |

如需再次改写措辞，编辑 `tools/_patch_lark.py` 中的 `_FOOTER_DISCLAIMER_NEW`，然后重新运行
`tools/regen-lark-patch.sh`。

## 为什么需要

LangBot 的 Lark 适配器在每张流式卡片顶部硬编码了 `{'tag': 'div', 'content': 'LangBot', …}`，
底部硬编码了固定的 AI 免责声明字符串。任何配置或插件 API 都无法修改这两处 —— 关于为什么插件方案
不可行的完整调研，见
[设计文档](./docs/superpowers/specs/2026-07-22-lark-streaming-header-removal-design.md)。

---

## 文件说明

| 路径 | 用途 |
|---|---|
| `tools/_patch_lark.py` | 仅依赖标准库的补丁工具。读取上游 `lark.py`，删除头部 div，改写底部免责声明，校验后写出。 |
| `tools/regen-lark-patch.sh` | 升级 / 部署封装脚本：以本地缓存的镜像为准，提取上游 `lark.py`，运行补丁工具（先 dry-run）。绝不自动拉取。 |
| `docker-compose.override.yaml` | **生产环境叠加层。** 告诉 docker compose 把修补后的文件挂载进一个*已存在*的 langbot 服务。 |
| `docker-compose.demo.yaml` | **独立演示。** 一个完整的、内联了补丁挂载的 langbot 服务 —— 无需已有部署即可端到端试用。 |
| `.gitignore` | 忽略 `patches/`（生成物）和 Python 字节码。 |
| `patches/lark.py` | **在部署主机上生成** —— 不要提交。 |
| `docs/superpowers/` | 本补丁的设计规格 + 运维手册。 |

---

## 快速开始 —— docker-compose 演示

一个自包含的 compose，运行带补丁的 LangBot，并锁定在补丁工具所针对的版本：

```bash
docker pull rockchin/langbot:v4.10.5                 # 1. 拉取锁定的镜像
bash tools/regen-lark-patch.sh v4.10.5               # 2. 基于它生成 patches/lark.py
docker compose -f docker-compose.demo.yaml up -d     # 3. 运行带补丁的 LangBot
```

然后打开 LangBot WebUI（`http://localhost:5300`），连接一个飞书 bot，并发送一条流式回复 —— 卡片
应该不再有 "LangBot" 头部，底部显示新的免责声明。

> 顺序很重要，且脚本绝不自动拉取：`pull` 永远是你自己显式执行的一步，所以运行中的版本不会意外
> 漂移。如果 Docker Hub 上 `rockchin/langbot:v4.10.5` 不可用，可改用 `:latest`，但请按
> [§ 版本耦合](#版本耦合--langbot-v4105) 核对版本。

---

## 部署到服务器（首次、生产环境）

生产机制是把**叠加层**（`docker-compose.override.yaml`）叠加到你已经在跑的 LangBot compose
之上 —— 它只新增一行 volume 挂载，其余一概不动。

脚本**绝不拉取** —— 它只针对服务器本地已缓存的 LangBot 镜像打补丁，所以你运行中的版本是安全的。

```bash
# 在本地机器上：
scp -r langbot-lark-card-patch/ user@server:/opt/langbot/

# 在服务器上（LangBot 已在运行，无需拉取）：
cd /opt/langbot/langbot-lark-card-patch
bash tools/regen-lark-patch.sh          # 基于缓存镜像生成 patches/lark.py
# 把 docker-compose.override.yaml 复制到你现有的 compose 旁边，然后：
docker compose up -d langbot
```

如果你的 LangBot 部署使用不同的 compose 根目录，把 `docker-compose.override.yaml` 复制过去，并
调整相对路径 `./patches/lark.py` 使之匹配。

## 升级 LangBot

```bash
cd /opt/langbot/langbot-lark-card-patch
docker compose pull langbot             # 1. 显式拉取（升级缓存镜像）
bash tools/regen-lark-patch.sh          # 2. 基于新镜像重新生成补丁
docker compose up -d langbot            # 3. 用新镜像 + 新补丁重启
```

**顺序至关重要：绝不要先运行 `regen-lark-patch.sh` 再 `pull`。** 那样会用*旧*镜像生成补丁，却用
*新*镜像启动容器 —— 文件 / 版本不匹配。

如果 `regen-lark-patch.sh` 报错 `found 0` 或 `found 1` 头部 div 块，或 `found 0` 底部出现次数：
说明 LangBot 重构了卡片代码，**该版本已与补丁工具不兼容。** 已有的 `patches/lark.py` 不受影响，
容器继续运行在旧补丁上。请提取新的上游文件，检查它，并更新 `tools/_patch_lark.py` 中的正则 /
免责声明字符串。

## 回滚

```bash
rm docker-compose.override.yaml      # （或移除你复制进去的叠加层）
docker compose up -d langbot
```

---

## 完整运维手册

逐步校验、版本检查流程和升级工作流，见
[`docs/superpowers/plans/2026-07-22-lark-patch-server-runbook.md`](./docs/superpowers/plans/2026-07-22-lark-patch-server-runbook.md)。
