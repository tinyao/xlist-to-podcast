# CLAUDE.md

This file provides guidance when working with code in this repository.

## Commands

```bash
pip install -r requirements.txt
python scripts/rebuild_feed.py --podcast ai-builders
python -m pytest
python scripts/validate_docs.py
python -m evals.run check --run NAME [--dates ...]
python -m evals.run score --run NAME [--dates ...]
python -m evals.run calibrate
```

Episode production commands live in `.cursor/skills/ai-builders-daily/SKILL.md`.

## Architecture

This repository is the AI Builders Daily publish station. Production happens in `.cursor/skills/ai-builders-daily/`, which is installed on Grok Bot and version-tracked here.

```
.cursor/skills/ai-builders-daily/  →  docs/ai-builders/  →  GitHub Pages RSS
                                   →  OSS audio
scripts/rebuild_feed.py rebuilds feed.xml, episodes/index.json, and index.html
evals/ scores script quality
```

### Project structure

```
├── podcasts.yaml                 # Publish-station metadata for ai-builders
├── docs/ai-builders/             # feed.xml, cover.jpg, index.html, episodes/
├── scripts/rebuild_feed.py       # Standalone feed rebuild
├── scripts/templates/index.html  # Landing page template
├── scripts/validate_docs.py      # Publish-file consistency check
├── evals/                        # Script quality evals
├── .cursor/skills/ai-builders-daily/
│   ├── SKILL.md
│   ├── references/step1-select.md
│   ├── references/step2-write.md
│   ├── references/step3-edit.md
│   ├── references/publishing.md
│   └── scripts/                  # synthesize, stitch, upload, prepare
└── .github/workflows/validate-publish.yml
```

### docs/ layout

```
docs/ai-builders/
  feed.xml
  cover.jpg
  index.html
  episodes/
    index.json
    {YYYY-MM-DD}/
      episode.json  posts.md  script.md  shownotes.md
```

### OSS layout

```
ai-builders/
  cover.jpg
  episodes/{YYYY-MM-DD}/audio.mp3
```

Cover URLs use `https://xlist-podcast.oss-cn-beijing.aliyuncs.com/ai-builders/cover.jpg?v=<md5_8>`. The only cover source file is `docs/ai-builders/cover.jpg`.

### Key rules

- RSS item GUID equals `audio_url`.
- `created_at` in `episode.json` is UTC.
- `feed.xml` includes the latest 30 done episodes.
- Rebuild fails fast on malformed `episode.json`.
- **Fetched external article full-text must NEVER be committed to this public repository.** Article text may be used locally while writing, then discarded.
- Do not commit mp3 files.
- `evals/` and `references/声动早咖啡/` stay in the repo as evaluation material.
- Script writing uses the 3-step prompts in `.cursor/skills/ai-builders-daily/references/step1-select.md`, `step2-write.md`, and `step3-edit.md`.
- `python -m evals.run check` scores local 3-step outputs under `data/evals/{run}/{date}/` with no API keys. `score` and `calibrate` keep the LLM rubric and need a configured model backend.
