# AI Builders Daily

这个仓库是 AI Builders Daily 的发布站。节目制作流程在 [`.cursor/skills/ai-builders-daily/`](.cursor/skills/ai-builders-daily/)，由 Grok Bot 安装使用，仓库里的副本用于版本追踪。

公开 RSS：https://podcast.zao.im/ai-builders/feed.xml

## 仓库里有什么

- `docs/ai-builders/`：GitHub Pages 上的 feed、封面、节目文本和索引
- `scripts/rebuild_feed.py`：从已提交的 `episode.json` 重建 `feed.xml`、`episodes/index.json` 和 `index.html`
- `evals/`：文稿质量评测
- `.cursor/skills/ai-builders-daily/`：每期制作 skill（抓取、三步写稿、合成、上传、发布）

音频托管在阿里云 OSS，不进 git。

## 重建 feed

```bash
pip install -r requirements.txt
python scripts/rebuild_feed.py --podcast ai-builders
```

脚本只依赖 `feedgen`、`pyyaml` 和标准库。它读取 `podcasts.yaml` 与 `docs/ai-builders/episodes/*/episode.json`，封面只使用 `docs/ai-builders/cover.jpg`。

## 发布一期

按 skill 完成写稿、合成和用户确认后：

1. 上传 `audio.mp3` 到 OSS
2. 把 `posts.md`、`script.md`、`shownotes.md`、`episode.json` 写入 `docs/ai-builders/episodes/{YYYY-MM-DD}/`
3. 运行 `python scripts/rebuild_feed.py --podcast ai-builders`
4. 开 PR，只提交发布站文件

抓到的外链文章全文不能提交到这个公开仓库。

## 测试

```bash
pip install -r requirements.txt
python -m pytest
python scripts/validate_docs.py
python -m evals.run check --run NAME --dates YYYY-MM-DD
```
