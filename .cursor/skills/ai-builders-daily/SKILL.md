---
name: AI Builders Daily 每期制作
description: Use this before producing each AI Builders Daily episode: fetch, media review, script, audio, OSS upload, and publish PR.
---

# AI Builders Daily 每期制作

这份 skill 是 AI Builders Daily 的完整制作流程。仓库 `tinyao/xlist-to-podcast` 只当作发布站：更新 `docs/ai-builders/` 下的节目文件和 RSS。不要再依赖仓库的 GitHub Actions 去抓 X、写稿或合成。

写稿按三步走，分别以本目录这三份文件为准：
- `references/step1-select.md`：选题和 `plan.md`
- `references/step2-write.md`：核对事实并写出草稿 `script.md`
- `references/step3-edit.md`：冷眼审稿，产出终稿 `script.md`、`shownotes.md` 和节目标题

发布约定以 `references/publishing.md` 为准。这份 skill 同时由 Grok Bot 安装使用；仓库里的副本是版本追踪源。

## 固定信息

- X List：`AI Builders`，ID `2007466263661232466`
- 仓库：`https://github.com/tinyao/xlist-to-podcast`
- 发布目录：`docs/ai-builders/`
- 公开 RSS：`https://podcast.zao.im/ai-builders/feed.xml`
- 音频 OSS：`https://xlist-podcast.oss-cn-beijing.aliyuncs.com/ai-builders/episodes/{date}/audio.mp3`
- 默认音色：豆包 `zh_female_qingchezizi_uranus_bigtts`（清澈梓梓 2.0）
- 时区：Asia/Shanghai（北京时间）。节目日期一律用北京时间。

## 每期流程

工作目录建议：本地 `ai-builders-daily/{YYYY-MM-DD}/`。确认发布前，不要把外链原文写进公开仓库。

### 1. 抓取

1. 默认抓过去 1 天。只有用户明确要求时才扩大窗口。
2. 用 X list posts 工具抓取，并请求媒体字段：`url`、`preview_image_url`、`alt_text`、`duration_ms`、`variants`、`type`、`media_key`。
3. 同时展开作者、引用帖、外链实体。被引用帖作者不全时补查。
4. 写成 `posts.md`，格式见 `references/publishing.md`。
5. 记录抓取窗口起止，并换算成北京时间告诉用户。

### 2. 选题

1. 读取 `references/step1-select.md`。
2. 先做三位选题编辑的独立投票：每人只看 `posts.md` 和最近几期标题，互相不商量，各自排出选题单和深聊提名。投票时不要附外链原文，避免长文话题被额外抬高。
3. 按 `references/step1-select.md` 合并三份投票，写出本地 `plan.md`。

### 3. 补料

1. 对入选帖子：下载并查看图片；视频至少看封面，封面不够再看视频。
2. 深聊话题额外回捞：原帖、引用/回复、同 thread、外链长文。把补到的材料并进写稿素材。外链原文只留在本地工作目录。
3. 选题阶段没有看过的原文，不要拿来改 `plan.md` 的排序；原文只决定入选话题能讲多深。

### 4. 写稿

1. 读取 `references/step2-write.md`，根据 `plan.md`、`posts.md`、已查看的媒体、已读原文和往期节目，写出草稿 `script.md`。
2. 往期文稿只用来查重和衔接，不要模仿它们的句式。

### 5. 审稿

1. 读取 `references/step3-edit.md`，对草稿做独立冷眼审稿。
2. 产出终稿 `script.md`、`shownotes.md`，以及节目标题。标题写入本地 `title.txt`，发布时写入 `episode.json` 的 `title`。

### 6. 音频

1. 合成前先让用户选音色；用户没改口时推荐清澈梓梓 2.0。
2. 按自然段分开合成。单段超过大约 210 字时，脚本会在句号处拆开。

```bash
python .cursor/skills/ai-builders-daily/scripts/synthesize.py \
  --script script.md \
  --voice zh_female_qingchezizi_uranus_bigtts \
  --work-dir tts-chunks
python .cursor/skills/ai-builders-daily/scripts/stitch_audio.py \
  --script script.md \
  --work-dir tts-chunks \
  --output audio.mp3
```

3. 合成后把稿子和音频先给用户听。未确认前不上传、不开发布 PR。

### 7. 发布

1. 用户确认后，上传音频并核对公开 URL：

```bash
python .cursor/skills/ai-builders-daily/scripts/upload_oss.py \
  --file audio.mp3 \
  --key ai-builders/episodes/{YYYY-MM-DD}/audio.mp3
```

2. 把 `posts.md`、`script.md`、`shownotes.md` 放进 `docs/ai-builders/episodes/{YYYY-MM-DD}/`，再生成 `episode.json`：

```bash
python .cursor/skills/ai-builders-daily/scripts/prepare_episode.py \
  --date {YYYY-MM-DD} \
  --title "{YYYYMMDD}-主标题" \
  --audio-duration {seconds} \
  --audio-size {bytes} \
  --tweet-count {n}
python scripts/rebuild_feed.py --podcast ai-builders
```

3. 用 cloud agent 在仓库开 PR。清单见 `references/publishing.md`。不要提交 mp3，不要提交外链原文。
4. 用户明确要求合并时再合并。不要自行创建每日定时任务，除非用户要求。

## 完成标准

- 用户拿到可听的音频和可读的稿子。
- 确认发布后，OSS 音频可访问，发布 PR 内容与本期一致。
- 北京时间抓取窗口、音色、时长、费用等关键信息已告知用户。
