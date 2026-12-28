---
name: AI Builders Daily 每期制作
description: Use this before producing each AI Builders Daily episode: fetch, media review, script, audio, OSS upload, and publish PR.
---

# AI Builders Daily 每期制作

这份 skill 是 AI Builders Daily 的完整制作流程。仓库 `tinyao/xlist-to-podcast` 只当作发布站：更新 `docs/ai-builders/` 下的节目文件和 RSS。不要再依赖仓库的 GitHub Actions 去抓 X、写稿或合成。`panzi-weekly` 不在范围内。

写稿规则以本目录 `references/writing-rules.md` 为准，不以 `prompts/tech-daily-v5.md` 为真相源。这份 skill 同时由 Grok Bot 安装使用；仓库里的副本是版本追踪源。

## 固定信息

- X List：`AI Builders`，ID `2007466263661232466`
- 仓库：`https://github.com/tinyao/xlist-to-podcast`
- 发布目录：`docs/ai-builders/`
- 公开 RSS：`https://podcast.zao.im/ai-builders/feed.xml`
- 音频 OSS：`https://xlist-podcast.oss-cn-beijing.aliyuncs.com/ai-builders/episodes/{date}/audio.mp3`
- 默认音色：豆包 `zh_female_qingchezizi_uranus_bigtts`（清澈梓梓 2.0）
- 时区：Asia/Shanghai（北京时间）

## 每期流程

### 1. 抓取

1. 默认抓过去 1 天。只有用户明确要求时才扩大窗口。
2. 用 X list posts 工具抓取，并请求媒体字段：`url`、`preview_image_url`、`alt_text`、`duration_ms`、`variants`、`type`、`media_key`。
3. 同时展开作者、引用帖、外链实体。被引用帖作者不全时补查。
4. 写成 `posts.md`：保留 `id`、`author`、`author_bio`、`time`、正文（含长推文全文）、`quoted` / `replied_to`、媒体 URL、展开外链 `link:`、互动数据。转发数字段若是 `repost_count`，写入时按转发数保留。
5. 记录抓取窗口起止，并换算成北京时间告诉用户。

### 2. 选题与补料

1. 按 `references/writing-rules.md` 选题。
2. 对入选帖子：下载并查看图片；视频至少看封面，封面不够再看视频。
3. 深聊话题额外回捞：原帖、引用/回复、同 thread、外链长文。把补到的材料并进写稿素材。

### 3. 写稿

1. 读取 `references/writing-rules.md`，输出 script、shownotes、title。
2. 头条大约 550 到 650 字；全文 3000 到 4200 字。
3. 每条要闻先念短标题；条目之间单独一行 `---`。
4. 图/视频里确实看到的信息可以写；没看过的不要编。

### 4. 音频

1. 合成前先让用户选音色；用户没改口时推荐清澈梓梓 2.0。
2. 按自然段分开合成，单段大约不超过 210 字。
3. 裁掉段首尾多余静音后拼接。新闻之间大约 0.5 秒，段之间大约 0.2 秒。
4. 合成后把稿子和音频先给用户听。未确认前不上传、不开发布 PR。

### 5. 发布

1. 用户确认后：上传 `audio.mp3` 到 OSS 对应日期路径，核对公开 URL 可访问且大小一致。
2. 用 cloud agent 在仓库开 PR，只改发布站文件：该期 `script.md`、`shownotes.md`、`posts.md`、`episode.json`，以及 `episodes/index.json` 和 `feed.xml`。不要提交 mp3，不要改 `panzi-weekly`，不要动未要求合并的其他 PR。
3. 用户明确要求合并时再合并。不要自行创建每日定时任务，除非用户要求。

## 完成标准

- 用户拿到可听的音频和可读的稿子。
- 确认发布后，OSS 音频可访问，发布 PR 内容与本期一致。
- 北京时间抓取窗口、音色、时长、费用等关键信息已告知用户。
