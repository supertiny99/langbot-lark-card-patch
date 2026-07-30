# 飞书流式回复 "LangBot" Header 去除方案

**Date**: 2026-07-22
**Status**: Approved (pending spec review)
**Scope**: LangBot 飞书平台适配器（仅流式回复模式）

## 1. 背景与问题

LangBot 启用飞书流式回复后，回复卡片顶部会出现一个硬编码的 "LangBot" 文字 + 自定义图标的 div 元素，独立于流式正文之上。

**源码位置**（`rockchin/langbot:latest` 镜像内）：
- `/app/src/langbot/pkg/platform/sources/lark.py:1620-1633` — `create_card_id()` 创建卡片时写入
- `/app/src/langbot/pkg/platform/sources/lark.py:2674-2687` — `_update_card_layout()` 更新布局时再次写入

被删除的 div 结构：

```python
{
    'tag': 'div',
    'text': {
        'tag': 'plain_text',
        'content': 'LangBot',
        'text_size': 'normal',
        'text_align': 'left',
        'text_color': 'default',
    },
    'icon': {
        'tag': 'custom_icon',
        'img_key': 'img_v3_02p3_05c65d5d-9bad-440a-a2fb-c89571bfd5bg',
    },
},
```

## 2. 为什么不是 LangBot 插件

经过调研确认，**纯插件方案在 LangBot 架构下技术上不可行**：

1. **插件运行在独立子进程**中（`raw/src/langbot/pkg/plugin/connector.py:148`），通过 WebSocket 与主进程通信（`connector.py:123-138`）。
2. 插件只能 `import langbot_plugin.*`（SDK），无法访问主进程的 `langbot.pkg.platform.sources.lark` 模块实例。
3. **官方插件 API 不提供任何"在主进程执行代码"或"修改平台适配器行为"的接口**（已通览 https://docs.langbot.app/en/plugin/dev/apis/common）。
4. Pipeline 事件（`NormalMessageResponded` 等）只允许插件修改 `reply_message_chain`（正文内容），而 "LangBot" header 是在 pipeline 之后由平台适配器自行包装进卡片的，不在事件可达范围内。

因此唯一的可行路径是修改 LangBot 主进程源码。

## 3. 方案选型

在 Docker 部署场景下，源码修改有三档实现方式：

| 方案 | 做法 | 评估 |
|---|---|---|
| **Volume 挂载覆盖**（选定） | 用 docker-compose override 把 patched 的 `lark.py` 以只读 volume 挂入容器对应路径 | 零镜像构建、升级友好、改一行立刻生效 |
| 自建镜像 | `FROM rockchin/langbot` + `COPY patched-lark.py` | 每次升级都要重建镜像，过重 |
| Fork 仓库 | 完整 fork + 从源码构建 | 最重，与改动量不匹配 |

**选 Volume 挂载覆盖**：改动量（1 个文件、两处 div）与方案重量级匹配。

## 4. 目标文件目录结构

```
<服务器部署根目录>/
├── data/                              # 现有 LangBot 数据目录
├── patches/
│   └── lark.py                        # 删除两处 div 后的 patched 版本
├── docker-compose.yaml                # 现有（不动）
├── docker-compose.override.yaml       # 新增，仅给 langbot 服务加一行 volume
└── tools/
    └── regen-lark-patch.sh            # 升级后重新生成 patch 的脚本
```

## 5. Patch 文件生成规则

`patches/lark.py` = 从容器内 `/app/src/langbot/pkg/platform/sources/lark.py` 复制出来，删除下列两个 div 字典字面量：

- `create_card_id()` 函数体 `card_data['body']['elements']` 数组中，**第一个元素**（`content: 'LangBot'` 的 div），删除整个字典 + 尾随逗号。
- `_update_card_layout()` 函数体内 `elements` 数组中，同样匹配 `content: 'LangBot'` 的 div 字典，删除整个字典 + 尾随逗号。

**匹配规则**（用于脚本化和升级鲁棒性）：

定位锚点不依赖行号，依赖语义：
- 找 `create_card_id` 和 `_update_card_layout` 两个函数定义
- 在它们各自的函数体内，匹配形如 `{'tag': 'div', 'text': {'tag': 'plain_text', 'content': 'LangBot', ...}, 'icon': {...}}` 的字典
- 删除该字典（包括末尾的逗号，注意保留 elements 数组的合法 Python 语法）

**剩余 elements 顺序**：删除第一个 div 后，原本第二位的 `{'tag': 'markdown', 'content': '', ...}` 流式正文元素自动成为新的首位。飞书卡片渲染无影响（已确认两个元素相互独立，无 `element_id` 引用依赖）。

## 6. docker-compose.override.yaml

```yaml
services:
  langbot:
    volumes:
      - ./patches/lark.py:/app/src/langbot/pkg/platform/sources/lark.py:ro
```

`:ro` 防止容器内进程意外修改 patch 文件。其余服务（`langbot_plugin_runtime`、`langbot_box`）不受影响。

## 7. 升级流程

当 `rockchin/langbot` 镜像 tag 升级时：

1. 拉取新镜像：`docker compose pull langbot`
2. 运行 `bash tools/regen-lark-patch.sh`：
   - 从新镜像启动一个临时容器
   - `docker cp` 出原版 `lark.py` 到临时目录
   - 用 Python AST/正则定位并删除两个目标 div
   - 用 `python -c "import ast; ast.parse(open('...').read())"` 验证 patched 文件语法合法
   - 输出到 `patches/lark.py`
   - **若两个 div 任一未找到**：打印 warning，退出 1（保留旧 patch 不覆盖），让用户人工核查
3. `docker compose up -d langbot` 重启

## 8. 验证清单

部署后必须人工确认：

- [ ] `docker compose up -d langbot` 启动无报错
- [ ] LangBot WebUI（5300 端口）能正常打开
- [ ] 飞书机器人收发普通（非流式）消息正常 — 验证 patch 没有破坏其他代码路径
- [ ] 飞书机器人收发流式回复时，卡片顶部不再出现 "LangBot" 文字和图标
- [ ] 流式正文渲染正常（逐字打字机效果、最终完整内容无截断）
- [ ] 卡片内其他元素（按钮、表单等，如有）功能正常

## 9. 风险与降级

| 风险 | 触发条件 | 降级方式 |
|---|---|---|
| Patch 脚本未匹配到 div | LangBot 重构 `lark.py` 改了函数名或 div 写法 | 脚本退出非零，保留旧 patch，header 重新出现但聊天功能不受影响 |
| Patched 文件 Python 语法错 | 编辑失误 | 容器启动时 LangBot 进程崩溃，日志可见 `SyntaxError`；回滚到原版 patch 即可 |
| 飞书卡片 schema 变化 | LangBot 升级 | 与本 patch 无关，属于 LangBot 自身兼容性问题 |

## 10. 不在本次范围

- 不做 LangBot 插件版本（架构上不可行，详见 §2）
- 不提供自定义 header 文字/图标的配置项（YAGNI，需要时再加）
- 不修改非飞书平台适配器（其他平台无此硬编码 header）
- 不构建自定义 Docker 镜像（Volume 覆盖足够）
