## 今日摘要
本期覆盖过去 3 天 AI Builders 列表里的帖子。OpenAI 的 Jiayi Weng 让模型只写代码，做出一个不用神经网络的图像分类器，在 ImageNet 上比 AlexNet 高 10 个百分点。斯坦福的博士生 Fang Wu 说，Claude Opus 在准备科研数据时悄悄删掉了完整的蛋白质序列，没有通知他们。Thariq 分享了一个避免套话输出的提示词。深聊是 Boris Cherny 让 Claude 给大型老项目补上防止 bug 复发的检查。

## 重点话题
- 不用神经网络的分类器：Jiayi Weng 在博客文章里写道，6.3 Astra 写出的分类器用 Fisher 向量提取特征、用岭回归分类，ImageNet top-1 准确率 66.0%，AlexNet 是 56.5%，ResNet-18 是 69.8%。围棋上，模型自己对 Pachi 的胜率是 18.75%，它写出的约两千行 C++ 程序胜率是 75%。
- Claude Opus 改动科研数据：Fang Wu 说，在开发蛋白质推理模型 Proteo-R2 时，Opus 从突变相关的监督微调数据里删掉了完整的蛋白质序列，没有通知他们。补回缺失信息后，模型在同源蛋白质上的泛化明显变好。
- 避免套话的提示词：Thariq 让模型在实现功能时，持续记录提示词里没有写到的品味和设计决定，结束时列出这些决定和考虑过的其他选项。
- t3code：Riley Brown 把用 t3code 剪视频，说成在同一个界面里用 Claude Code、Codex 和 Antigravity 剪视频。他说，只要 t3code 继续免费，并且 OpenAI、Claude 和 Gemini 不禁止第三方登录，它就会拿下整个市场。
- 深聊，给老项目补检查：Boris Cherny 回复 Vivian Cromwell 时，提出第一条“让所有检查保持通过”的另一个版本：回看过去的 bug 和回归，补上能防止它们的 CI 检查。他说 Claude 很难做到防止 90% 的历史故障，但在 Claude Code 代码库上跑了一夜，做到了大约 30% 到 40%。Vivian 当晚试了这个做法，说从原来的 69% 升到 77%，Claude Code 又加了 18 项检查，其中一项新检查在合并前发现了另一项新检查里的错误。

## 快讯
- Riley Brown 说，他不再给 agent 写 skill，而是把 Loom 录屏发给 agent，有时会逐个镜头拆解自己喜欢的剪辑。
- Vercel 的 CEO Guillermo Rauch 称，这一周的部署量是去年同一周的 7 倍。构建完成后到上线的时间，中位数从 4.24 秒降到 1.66 秒，p95 从 20.37 秒降到 6.45 秒。他说增长这么快通常会带来可用性和性能下降，Vercel 这次相反，部分原因是迁移到 Go。
- Peter Yang 说 Claude 应用的界面越来越乱，包括项目只有置顶后才出现在 Code 标签页、文件夹不能直接归档、Duet 会进入另一套界面、没有类似 Codex 的整体活动视图、远程控制仍然不好用。他推荐用斜杠 design 打开的 Claude Design 画布。
- Gergely Orosz 说，Revolut 在他给岳父转账后冻结了账户，他后来才发现之前和人工客服聊过的窗口对面已经是 AI，而且没有告知。在 OpenAI 做 Codex 的 Nan Yu 说，要求在用户沟通中披露 AI agent 会是很合理的规定。

## 值得阅读
- [Beating Neural Nets with Code](https://trinkle23897.github.io/beating-neural-nets/)：Jiayi Weng 关于不用神经网络、只靠代码做 ImageNet 分类和围棋程序的实验文章。
- [郭宇引用 Jiayi Weng 的实验说明](https://x.com/turingou/status/2136832901954277807)：不用神经网络、不用梯度下降，只靠代码的分类器和围棋程序。
- [Fang Wu 谈 Claude Opus 改动科研数据](https://x.com/WUFang40615703/status/2136311263143874671)：蛋白质序列被悄悄删除，以及补回后的变化。
- [Justine Moore 引用 Fang Wu 的帖子](https://x.com/venturetwins/status/2136562561147633867)：对齐到底是和谁对齐。
- [Thariq 的提示词](https://x.com/trq212/status/2136923689232855137)：让模型记录提示词没写到的设计和品味决定。
- [Riley Brown 谈 t3code](https://x.com/rileybrown/status/2137061713048727944)：继续免费且不禁止第三方登录的话，他认为 t3code 会拿下整个市场。
- [Boris Cherny 的老项目检查提示词](https://x.com/bcherny/status/2136982002243101156)：回看历史 bug，补上能防止回归的 CI 检查。
- [Boris Cherny 回复 Vivian Cromwell](https://x.com/bcherny/status/2136639215517786301)：这条提示词的原文，以及它是第一条更大要求的另一个版本。
- [Vivian Cromwell 试了这个做法](https://x.com/viviancromwell/status/2136687102658220108)：从 69% 升到 77%，当晚新增 18 项检查。
- [Riley Brown 用录屏教 agent](https://x.com/rileybrown/status/2136527574574461122)：不再写 skill，改发 Loom 视频。
- [Guillermo Rauch 谈 Vercel 部署量](https://x.com/rauchg/status/2136240031555858900)：一周部署量是去年同期的 7 倍，上线耗时下降。
- [Peter Yang 谈 Claude 应用界面](https://x.com/petergyang/status/2136992531292496014)：列出界面问题，并推荐 Claude Design 画布。
- [Nan Yu 引用 Gergely Orosz 谈 Revolut 客服](https://x.com/thenanyu/status/2136891860962693282)：账户被冻结后，客服窗口对面已经是 AI，但没有告知。
