## 今日摘要
Orange AI 在长文《从许愿式编程，到许愿式剪辑》里，讲了他怎样让 agent 把一期四人聊天的播客剪成综艺风格的视频。OpenAI 的 Codex Cloud 可以在 iPhone 上构建和预览 iPhone 应用。Anthropic 的 Addy Osmani 说，Claude Desktop 上的一次反滥用测试已经关闭。

## 重点话题
- Orange AI 的许愿式剪辑：他把播客链接交给 Flova Koda，让它下载原片、找片段，参考湖南台综艺做片头，把四个人建成 3D 小人，并用可灵在一条 15 秒动画里做完三场考拉戏。4 分钟的成片前后花了好几个小时，他的心得是先用小项目定下画面、声音和动效，之后复用。
- Codex Cloud 预览 iPhone 应用：OpenAI 称在桌面端或手机上描述想做的 iOS 应用，就能在聊天旁边看到实时预览，不需要配置 Xcode。Theo 说它不用模拟器、能在云端运行、不需要 Mac；muvaf 说它是把 SwiftUI 编译成了 WebAssembly。
- Claude Desktop 反滥用测试：Addy Osmani 说，测试是在部分账号上做的，用来抓账号农场和转卖访问权限的人，没有读取聊天，已经关闭。Amjad Masad 批评付费还被监视，Matan Grinberg 主张不要从模型厂商那里拿 harness。
- Aaron Levie 谈 agent 脚手架：他说为 agent 搭的脚手架半衰期很短，架构大概每 3 到 6 个月就会根本变化，模型让旧设计变得多余时应该立刻丢掉。

## 快讯
- Theo 让 Opus 关闭了 T3 Code 仓库里所有和 Mistral 相关的 issue 和 PR，起因是社区提交的 PR 绕开了 Mistral 的 ACP 接入。
- Vercel 的 AI Gateway 上线自动路由公开测试，把请求分成四档，再交给该档里按能力和价格排在前面的模型。
- Theo 宣布 T3 Code 用户数突破一百万，并说苹果审核他们的更新拖了 5 天，修复改为通过 OTA 下发。
- lauren 说她在新项目里用了三个 skill：design principles、project goals 和 empirical research，用来让 agent 更自主地替她做决定。

## 值得阅读
- [从许愿式编程，到许愿式剪辑](https://x.com/i/article/2137536967198064640)：Orange AI 讲用 agent 把聊天播客剪成综艺风格视频的全过程。
- [OpenAI Developers 介绍 Codex Cloud 预览 iPhone 应用](https://twitter.com/openaidevs/status/2137619257206976604)：在 iPhone 上构建和预览 iPhone 应用，不需要 Xcode。
- [Theo 谈 Codex 的 iPhone 应用预览](https://x.com/theo/status/2137696475215953931)：不用模拟器、能在云端运行、不需要 Mac。
- [Addy Osmani 说明 Claude Desktop 测试](https://twitter.com/addyosmani/status/2137276318526148657)：测试用于抓账号农场和转卖访问权限的人，已经关闭。
- [Amjad Masad 评论 Claude Desktop 测试](https://x.com/amasad/status/2137584473013453165)：付费还被监视。
- [Aaron Levie 谈 agent 工程的苦涩教训](https://x.com/levie/status/2137398295471509893)：脚手架半衰期短，旧设计要及时丢掉。
- [Theo 讲他为什么关闭 Mistral 相关的 issue 和 PR](https://x.com/theo/status/2137680009653592282)：ACP 接入和 ToS 的争执。
- [Auto Routing is now available on AI Gateway](https://vercel.com/changelog/auto-routing-now-available-on-ai-gateway)：Vercel 自动路由的说明。
- [Theo 宣布 T3 Code 用户突破一百万](https://x.com/theo/status/2137579480575099305)：用户数和苹果审核的抱怨。
- [lauren 的三个 skill](https://x.com/poteto/status/2137630422595231887)：design principles、project goals、empirical research。
