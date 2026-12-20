嗨，各位。
早上好。
今天是 2026年12月21日，星期一。
欢迎收听 AI Builders Daily。
每天 10 分钟，看 X 上 AI 圈最值得关注的信号。

BSD猜想的rank conjecture出现了新论文，Sam Altman只发了一个链接，这意味着什么？Node.js的JSON.parse漏洞有多严重，Vercel是怎么在19个region同时修复的？还有，AI-native团队和传统企业的差距，真的从10%拉到了10倍吗？先从最让工程师睡不着的那件事说起。

椭圆曲线的rank conjecture今天出现了一篇新论文。Sam Altman没有任何评论，只发了一个AlphaXiv链接。

BSD猜想是数学界最著名的未解难题之一。这篇论文声称解决了椭圆曲线L函数零点阶数与代数rank的关系。如果证明成立，这是千禧年难题级别的事件。

但Altman的动机是什么，坦白说不好判断。近来AI在数学证明上的进展，让这个信号变得更微妙。如果你是做数学推理或者形式化证明的，这篇论文的证明方法值得认真看。

不过还有个细节容易被忽略。AlphaXiv这个平台本身，最近也在AI数学圈子里越来越活跃。这次Altman直接发链接而不加评论，反而让讨论更热闹了。

你最近有没有遇到过类似的情况？一个你信任的人，发了一个完全超出他日常领域的东西，你会怎么解读？

另一件值得说的事。Node.js 26.15.1修复了一个critical级别的JSON.parse()漏洞。Vercel Developers昨天宣布了这个修复，Guillermo确认。

漏洞编号CVE-2026-143945。Vercel在19个region同步修复了所有Node.js 26.x Functions，不需要redeploy。自管理Node.js的用户需要自己更新版本。

如果你在Vercel上跑Functions，你已经安全了。如果你自己维护Node.js，现在就去升级到26.15.1以上。这个漏洞的具体影响面，建议你看一下Vercel的公告。

同时有个数据转折。Agent框架的月SDK下载量出现了变化。Vercel AI SDK和LangChain超过了Claude和OpenAI的官方SDK。

Guillermo昨天转发了这张对比图，他只说了一句，open已经赢了。

这背后的含义是，开发者在选择agent框架时，越来越倾向于开放生态。你下次起agent项目时，会先看下载趋势，还是先看具体需求？

接下来这段我们多说几句。

Box的CEO Aaron Levie昨晚发了一条长推。他讨论AI-native团队和传统企业之间的生产力差距。核心观点是，差距从10%拉到了10倍。

他的论据是：AI-native从零设计workflow时，agent就在流程中心。而大企业在现有流程上加速每个环节，保留所有人和步骤。后者只能拿到2倍增益，很难达到10倍。

swyx昨天也提到一个相关的观点。他quote了Coinbase创始人Brian Armstrong关于创业想法的三种approach。Elon是vision-first，Thiel是contrarian，Paul Graham是problem-first。swyx补充说，AIE是all 3。

FirstMark的VC Matt Turck则在另一个角度呼应。他问现在还有没有必要讨论，说应该基于open weights构建自己的模型。他点名了2026年的政治风险和vendor风险。

这些声音指向同一个判断。如果你真的想吃到AI的红利，从零设计比改造现有系统更有效。具体怎么做？先画出你当前的workflow，标出哪些环节能被agent完全替代。如果你在大公司，考虑设立独立AI-native团队，而不是逐个加速现有环节。

说到底，Levie说的10倍差距，不是模型能力的差距，是组织结构的差距。而组织结构恰恰是最难改的东西。

再说几条快讯。

Ryo Lu用GPT-6.3 Astra把日月潭做成了open world multiplayer game。浏览器里跑，有车、船、实时天气、语音、支线任务、电台和手机app。

PJ Ace分享了Muse Video 2的8条photorealism规则。核心是告诉模型shot覆盖多少真实时间，把运动写成英寸，还要在镜头和主体之间放前景元素。

Zara Zhang的Pomelo上线了。把设计不好的landing page、PDF、poster一键变美，她说这是自己mega-cooking的作品。

Nikita Bier宣布Poop Bench 1.0。用Astra Ultrafast训练狗上厕所，称这是AGI的最新衡量标准。如果你在测试agent的视觉理解，这个benchmark可以当玩笑看。

如果你在做AI项目，你是从零设计agent-native workflow，还是在现有流程上加速？这个问题可能比选哪个模型更值钱。我们明天一早再见。拜拜。