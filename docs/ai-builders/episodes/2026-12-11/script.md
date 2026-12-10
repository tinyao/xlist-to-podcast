嗨，各位。
早上好。
今天是 2026年12月11日，星期四。
欢迎收听 AI Builders Daily。每天 10 分钟，看 X 上 AI 圈最值得关注的信号。

Claude Duet 从研究预览毕业，主动式 agent 到底能帮你做什么？Google 一天之内甩出智能眼镜和语音模型，硬件加 AI 的下一步怎么走？Dario Amodei 在 60 Minutes 的采访预告里说了什么，让 Justine Moore 直呼“最让人反感的片段”？先从最让工程师睡不着的那件事说起。

Claude Duet 正式结束研究预览，面向全球 150 多个国家开放。
Anthropic 官方宣布，Boris Cherny 随后分享了自己的使用体验。
Duet 是一个主动式工作 agent，能检查你的邮箱和日历，不等你开口就领任务。Boris 说他散步时跟 Duet 过一遍待办清单，回来代码已经写好甚至合并了。现在 Pro、Max、Ultra、Team 用户都可以直接用，没有等待列表。Robert Bye 和 Peter Yang 也发了祝贺，Peter 预告下周一采访产品负责人 Karan Ahuja。
如果你已经在用 Claude，今天就可以试试 Duet，看看它能不能帮你省掉那些“知道该做但懒得动手”的活儿。

另一件值得说的事。Google 联合 Warby Parker 和 Gentle Monster 正式开售智能眼镜。
Google VP Josh Woodward 和 Shahram Izadi 分别在 X 上宣布。
眼镜重 41 克，续航 9 小时，支持 70 多种语言实时翻译，还有一个物理关闭开关。Josh 说音频很好，适合打电话和听音乐。用户可以在 Warby Parker 和 Gentle Monster 门店体验。这明显是在对标 Meta 的眼镜，但 Google 拉上了时尚品牌，想把智能穿戴做得更像日常配饰。
如果你对 Meta 那副无感，Google 这副可能是一个新选择，尤其翻译功能对跨国团队挺实用。

说到 Google，他们今天还推出了两款新的语音转文字模型。
Logan Kilpatrick 宣布，Gemini Transcribe 1 和 Gemini Transcribe Live 1 正式上线。
这两个模型支持单次请求最长 8 小时音频，最多 1000 个自定义关键词，同时识别 8 个说话人。Live 版本面向实时场景。Logan 说“这是一个好模型”。这是 Google 在语音 AI 上的重要布局，直接对标 OpenAI 的 Whisper 等产品。
如果你在做播客、会议记录或多语种客服，这两个模型值得放进你的评估列表里。

换个方向。60 Minutes 释出了周日即将播出的 Dario Amodei 采访预告，在圈子里传了一夜。
Justine Moore 转发了预告，并说这是她见过 Dario 最让人反感的片段。
预告里，Dario 说 Jensen Huang 和 Mark Zuckerberg 不理解 AI 系统的复杂性。他认为 AI 出问题时不像传统软件那样可以简单定位和修复 bug，因为技术更复杂、更不可预测，安全预防措施必须认真对待。Justine 的批评很直接，她觉得 Dario 的表述方式过于傲慢。完整采访周日才播，但提前掀起的讨论已经不小。
你同意哪一边？AI 安全问题到底该不该用“你不懂”来回应？周日出来后我们可能会看到更多上下文。

同一时间，Linear 在 Orbit 大会上发布了一个大版本更新。
Linear 官方和 Peter Yang 都发了推文。
新版本把 IDE、code review、产品信号整合进了同一个平台。具体包括 Workbench 云 IDE、Linear Code 自动修复和测试、Review Agent 对照产品计划做 code review，还有 Signals 看用户哪里卡住。Peter Yang 认为行业过度关注代码产出速度，Linear 的方向是把注意力拉回到“为什么做、有没有解决问题”上。
如果你团队在用 Linear，今天应该能看到新功能的灰度推送。试试让 Review Agent 跑一次 PR，看它能不能真的理解产品意图。

今天值得展开聊的，是这件事。

OpenAI 的 Hamel Husain 早上发了一条推文，说做产品 evals 不要过度关注工具，核心是过程——尤其是看数据。他引用了一位同事 Sahil 的长线程，详细拆解了 OpenAI 内部怎么做 evals。

Sahil 的线程里写得很具体。他们从读生产环境的 trace 开始，不是靠工具自动跑，而是人工读数据。把问题分组，先修 harness，再为关心的行为写 eval。构建 LLM 法官时，他们手工标注 ticket 建立 ground truth，逐条读 disagreement，反复调整 rubric，直到法官质量可信。Hamel 说“这是构建 LLM 法官的正确方式，很少人这么做”。

Hamel 自己又补了一段。他承认自己也会用工具，但反对把“跑工具”等同于做 evals。他说现在有 coding agent 可以帮你定制，真正需要的基础设施只是一个存 trace 的数据库，其他工具要谨慎添加。他的原话是：“过于关注工具是一个拐杖，会害了你。”

这种转向不只发生在 OpenAI。Vercel 的 CEO Guillermo Rauch 今天也发推说，他们的工作重心已经从“DX 工程”转向了“eval 工程”。他们用内部最难的 bug 做了 stealth evals，发现 Fable 是最聪明的模型，Neon 是性价比之王。但模型还有很长的路要走，他们的任务变成了让 agent 在 eval 上表现更好。

如果你正在团队里推 AI 功能，别急着采购 eval 工具。先花时间读几十条真实交互数据，找出失败模式，手写几条 eval 用例，用 LLM 做法官但一定要人工校准。工具可以后上，但数据感和判断力没法跳过。

再说几条快讯。
Obsidian 宣布商用许可证变为可选，现在任何人都可以免费用于工作。kepano 说很多大公司内部有员工自制的插件目录，但 Obsidian 没有使用数据，所以不知道具体规模。
Vercel 开始自动推出 P-384 证书，应对 Apple 和 Chrome 在明年 3 月弃用 ECDSA P-256 证书的决定。Guillermo 提醒网站管理员检查自己的证书。
Perplexity 的 Agent API 新增浏览器工具，基于 Chromium 的定制无头浏览器，让 agent 可以打开网页、交互并读取结果。Denis Yarats 说他们对 Chromium 做了深度裁剪，让 agent 体验更快。
Black Forest Labs 发布 FLUX 3.1 Video，在参考到视频生成上排名第一。Justine Moore 用它生成了一个 UGC 风格的“今日穿搭”视频，效果很逼真。
PJ Ace 分享了一套用 Claude、Blender 和 Seedance 做动画的工作流，据他说省了 4722 美元。核心技巧是先渲染无角色的场景，再让 AI 添加演员，从而精确控制镜头。如果你在做视频生成或动画，这套流程值得收藏。

今天聊到的 evals 思路，你们团队目前是怎么做的？是已经建立了系统的数据驱动流程，还是还在靠感觉？我们明天一早再见。拜拜。