# AI Builders Daily 发布约定

公开仓库只放发布站需要的文件。抓到的外链文章全文、本地策划过程和 TTS 分段缓存，都不要提交。

## posts.md

每期一份，记录当天抓到的 posts，供选题和写稿使用。建议包含：

- 抓取窗口：`window_start` / `window_end`，并写北京时间
- 每条 post：`id`、`author`、`author_bio`、`time`（UTC）、正文（含长推文全文）
- `quoted` / `replied_to`、媒体 URL、展开外链 `link:`、互动数据
- 转发数字段若是 `repost_count`，按转发数保留

`posts.md` 可以进公开仓库。外链文章的全文不可以。

## 本地写稿文件

确认发布前，这些文件留在本地工作目录：

- `plan.md`：三位编辑投票合并后的策划单，见 `step1-select.md`
- `script.md`：朗读稿。第二步写草稿，第三步审成终稿
- `shownotes.md`：节目说明，第三步产出
- 节目标题：第三步写入本地 `title.txt`，发布时写入 `episode.json` 的 `title`

## episode.json

路径：`docs/ai-builders/episodes/{YYYY-MM-DD}/episode.json`

日期用北京时间。字段：

| 字段 | 说明 |
|---|---|
| `id` | UUID |
| `podcast_id` | `ai-builders` |
| `date` | `YYYY-MM-DD` |
| `title` | `{YYYYMMDD}-主标题` |
| `script` | 与同目录 `script.md` 一致 |
| `shownotes` | 与同目录 `shownotes.md` 一致 |
| `audio_path` | `ai-builders/episodes/{YYYY-MM-DD}/audio.mp3` |
| `audio_duration` | 秒，整数 |
| `audio_size` | 字节数 |
| `tweet_count` | 本期 posts 条数 |
| `status` | 成功发布为 `done` |
| `error_msg` | 成功时为空字符串 |
| `created_at` | UTC，无时区后缀的 ISO 时间 |
| `audio_url` | `https://xlist-podcast.oss-cn-beijing.aliyuncs.com/ai-builders/episodes/{YYYY-MM-DD}/audio.mp3` |

同目录还必须有 `posts.md`、`script.md`、`shownotes.md`。

用脚本生成并校验：

```bash
python .cursor/skills/ai-builders-daily/scripts/prepare_episode.py \
  --date YYYY-MM-DD \
  --title "YYYYMMDD-主标题" \
  --audio-duration 535 \
  --audio-size 8560556 \
  --tweet-count 138
```

## OSS URL

- 音频：`https://xlist-podcast.oss-cn-beijing.aliyuncs.com/ai-builders/episodes/{YYYY-MM-DD}/audio.mp3`
- 封面：`https://xlist-podcast.oss-cn-beijing.aliyuncs.com/ai-builders/cover.jpg?v=<md5_8>`
- 封面源文件只有一份：`docs/ai-builders/cover.jpg`
- Bucket 默认 `xlist-podcast`，endpoint 默认 `oss-cn-beijing.aliyuncs.com`
- 上传默认拒绝覆盖已有对象，除非明确传入 `--overwrite`

环境变量：`OSS_ACCESS_KEY_ID`、`OSS_ACCESS_KEY_SECRET`。TTS 使用 `VOLCENGINE_DOUBAO_TTS_API_KEY`。

## 发布 PR 清单

1. 用户已听过音频并确认发布。
2. OSS 公开 URL GET 返回 200，大小和 MD5 与本地文件一致。
3. `docs/ai-builders/episodes/{date}/` 含 `posts.md`、`script.md`、`shownotes.md`、`episode.json`。
4. 运行 `python scripts/rebuild_feed.py --podcast ai-builders`，更新 `feed.xml`、`episodes/index.json`、`index.html`。
5. PR 只改发布站文件。不要提交 mp3，不要提交外链文章全文，不要改其他未要求合并的 PR。
6. 用户明确要求合并时再合并。
