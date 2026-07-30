# LangBot Lark Card Patch

[English](README.md) | [中文](README.zh-CN.md)

Customizes the Feishu/Lark **streaming-reply card** in [LangBot](https://github.com/langbot-app/LangBot)
by overlaying a patched `lark.py` into the LangBot Docker container — no custom
image build required. It makes two changes to every streaming card:

1. **Header** — removes the hardcoded "LangBot" header (text + icon) at the top.
2. **Footer** — rewrites the AI disclaimer at the bottom.

> ⚠️ **This tool is tightly coupled to a specific LangBot version.** See
> [§ Version coupling](#version-coupling--langbot-v4105) before deploying or
> upgrading. The patch is based on **LangBot v4.10.5**.

---

## Version coupling — LangBot v4.10.5

The patcher does **not** use a stable API. It works by *structural text matching*
against the exact source of LangBot's Lark platform adapter
(`src/langbot/pkg/platform/sources/lark.py`):

- The **header** is matched by a verbose regex (`_HEADER_DIV_PATTERN` in
  `tools/_patch_lark.py`) that pins the precise shape of the header `div` dict —
  `'tag': 'div'` → `'text': { … 'content': 'LangBot' … }` → `'icon': { 'tag':
  'custom_icon', 'img_key': … }`.
- The **footer** is matched by an exact substring (`_FOOTER_DISCLAIMER_OLD`).

If LangBot refactors that dict (renames keys, restructures it, stops using
`'LangBot'` as the content) or rewords the disclaimer, the match count drops to
zero and **the patch can no longer be generated for that version.**

**Based on:** LangBot **v4.10.5** (image `rockchin/langbot`, observed
`version = "4.10.5"` read from `/app/pyproject.toml` inside the image).

**Safe by design:** `regen-lark-patch.sh` runs a `--dry-run` first. If the
header/footer match counts fall below the minimum, it exits non-zero and
**leaves the existing `patches/lark.py` untouched** — the running container
keeps serving the previous patch. It never silently produces a broken file.

**Always verify the version you patch against.** The script prints:

```
>> patching against rockchin/langbot:<tag> (version = "4.10.5")
```

Confirm that version line. If it shows something other than what you intend
(e.g. `4.10.6`), someone pulled a newer image into the local cache — stop and
reconcile before continuing. See the
[runbook](./docs/superpowers/plans/2026-07-22-lark-patch-server-runbook.md) for
the image-ID cross-check procedure.

---

## Footer disclaimer rewrite

Both occurrences of the footer string (card creation + layout update) are
replaced. The grey `<font color="grey-600">…</font>` wrapper is preserved; only
the inner text changes:

| | Text |
|---|---|
| **Before** | 以上内容由 AI 生成，仅供参考。更多详细、准确信息可点击引用链接查看 |
| **After** | 以上内容由AI生成，仅供参考，建议联系所在社区核实确认。 |

To change the wording again, edit `_FOOTER_DISCLAIMER_NEW` in
`tools/_patch_lark.py` and re-run `tools/regen-lark-patch.sh`.

## Why

LangBot's Lark adapter hardcodes `{'tag': 'div', 'content': 'LangBot', …}` at
the top of every streaming card, and a fixed AI-disclaimer string at the
bottom. No config or plugin API can change either — see
[the design doc](./docs/superpowers/specs/2026-07-22-lark-streaming-header-removal-design.md)
for the full investigation of why a plugin approach is infeasible.

---

## Files

| Path | Purpose |
|---|---|
| `tools/_patch_lark.py` | Stdlib-only patcher. Reads upstream `lark.py`, deletes the header divs, rewrites the footer disclaimer, validates, writes. |
| `tools/regen-lark-patch.sh` | Upgrade/deploy wrapper: gates on a locally-cached image, extracts upstream `lark.py`, runs the patcher (dry-run first). Never auto-pulls. |
| `docker-compose.override.yaml` | **Production overlay.** Tells docker compose to mount the patched file into an *existing* langbot service. |
| `docker-compose.demo.yaml` | **Standalone demo.** A complete langbot service with the patch mount inlined — try it end-to-end without an existing deployment. |
| `.gitignore` | Ignores `patches/` (generated) and Python bytecode. |
| `patches/lark.py` | **Generated on the deploy host** — do not commit. |
| `docs/superpowers/` | Design spec + operational runbook for this patch. |

---

## Quick start — docker-compose demo

A self-contained compose that runs LangBot with the patch applied, pinned to
the version the patcher was written against:

```bash
docker pull rockchin/langbot:v4.10.5                 # 1. fetch the pinned image
bash tools/regen-lark-patch.sh v4.10.5               # 2. generate patches/lark.py from it
docker compose -f docker-compose.demo.yaml up -d     # 3. run LangBot with the patch
```

Then open the LangBot WebUI at `http://localhost:5300`, connect a Lark bot, and
send a streaming reply — the card should have no "LangBot" header and the new
footer disclaimer.

> Order matters and the script never auto-pulls: `pull` is always an explicit
> step you perform yourself, so the running version can't drift by accident.
> If `rockchin/langbot:v4.10.5` is unavailable on Docker Hub, use `:latest` but
> verify the version per [§ Version coupling](#version-coupling--langbot-v4105).

---

## Deploy to server (first time, production)

The production mechanism is the **overlay** (`docker-compose.override.yaml`)
layered onto the LangBot compose you already run — it only adds one volume
mount line and touches nothing else.

The script **never pulls** — it patches against whatever LangBot image is
already cached locally on the server, so your running version is safe.

```bash
# On your local machine:
scp -r langbot-lark-card-patch/ user@server:/opt/langbot/

# On the server (LangBot already running, no pull needed):
cd /opt/langbot/langbot-lark-card-patch
bash tools/regen-lark-patch.sh          # generates patches/lark.py from the cached image
# Copy docker-compose.override.yaml next to your existing compose, then:
docker compose up -d langbot
```

If your LangBot deployment uses a different compose root, copy
`docker-compose.override.yaml` there and adjust the relative `./patches/lark.py`
path to match.

## Upgrade LangBot

```bash
cd /opt/langbot/langbot-lark-card-patch
docker compose pull langbot             # 1. explicit pull (upgrades the cached image)
bash tools/regen-lark-patch.sh          # 2. regenerate patch from the new image
docker compose up -d langbot            # 3. restart with the new image + new patch
```

**Order is critical: never run `regen-lark-patch.sh` and then `pull`.** That
generates the patch against the *old* image but starts the container on the
*new* one — a file/version mismatch.

If `regen-lark-patch.sh` fails with `found 0` or `found 1` header div blocks,
or `found 0` footer occurrences: LangBot refactored the card code and the
**version is no longer compatible with this patcher.** The existing
`patches/lark.py` is untouched and the container keeps running on the old
patch. Extract the new upstream file, inspect it, and update the regex /
disclaimer string in `tools/_patch_lark.py`.

## Rollback

```bash
rm docker-compose.override.yaml      # (or remove the override you copied in)
docker compose up -d langbot
```

---

## Full operational runbook

See
[`docs/superpowers/plans/2026-07-22-lark-patch-server-runbook.md`](./docs/superpowers/plans/2026-07-22-lark-patch-server-runbook.md)
for step-by-step verification, the version-check procedure, and the upgrade
workflow.
