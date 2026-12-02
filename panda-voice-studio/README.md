# 胖达配音室

在 Windows 电脑上，用自己的声音念台词。可以直接录一句，也可以选已有录音。配音室会记住常用声音，生成的作品可以试听、下载。

![胖达配音室的浅色工作台，左边写台词，右边设置常用声音](docs/studio-preview.png)

## 第一次打开

1. [下载工具仓库](https://github.com/Pangda-x/-/archive/refs/heads/main.zip)，解压，打开 **panda-voice-studio** 文件夹。
2. 安装 [Python 3.12（Windows）](https://www.python.org/downloads/release/python-31210/)。在文件夹空白处右键选择「在终端中打开」，输入下面这行并回车。第一次安装需要联网。

~~~powershell
py -3.12 setup_studio.py
~~~

3. 安装完成后，双击 **打开胖达配音室.cmd**。以后都可以从这里打开。

## 配第一段声音

点「添加录音」，选一段只有你说话的录音，或点「直接录音」说上十秒。听一遍，把听写有误的字改过来，再点「设为常用声音」。

在左边写台词，选语速，点「生成配音」。打开作品架，可以试听，也可以点下载按钮保存声音文件。录音和作品保存在你电脑的「我的配音」文件夹里。

想删一条配音时，在「最近配音」或「作品架」点它旁边的「删除」，核对台词开头后点「确认删除」。

这个个人版沿用了[开口](https://github.com/syydaniel/kaikou)按句配音、整理停顿和处理声音的做法，Windows 配音采用 [ZipVoice](https://k2-fsa.github.io/sherpa/onnx/tts/zipvoice.html)，录音听写采用 [SenseVoice](https://k2-fsa.github.io/sherpa/onnx/sense-voice/pretrained.html)。原项目的工具与说明在下方。

## 开口 Kaikou

**让克隆的声音，一开口就说人话。**

开源的声音克隆模型已经很强了，可同一个人、同一个模型，做出来的效果可以相差非常远。AI 味不光藏在字里，还藏在声音里：录音的环境、参考的讲法、挑哪一遍、稿子怎么写、后期怎么收，每一步都会留下痕迹。

开口是一个给 AI 助手（Claude Code、Codex 等）用的 skill，把这一整条流程交给它：

1. **录音与预处理**：先空录 5 秒量底噪，环境不行先换环境；清理参考，回声重时去混响。
2. **分场景录参考**：讲解、聊天、讲故事、中英夹杂、有劲的开场，做什么内容用什么讲法。
3. **克隆**：本地运行三个没有情绪开关、允许商用的开源模型（Qwen3-TTS、VoxCPM1.5、LongCat-AudioDiT），一句一句生成，每句 4 遍。
4. **挑句**：另一个 AI 回听，先看念对，再看像不像，最后看和前后句协不协调。
5. **改文案**：配出来听，哪句一听就是 AI 就改哪句；句子说完整、多用双字词、长短穿插、语气词和口头禅挑着放、成语俗语点到为止。
6. **后期**：变速不变调、停顿按意思重排、逐句响度拉平、轻处理。
7. **音效设计**（可选）：空谷回响、老式录音机、水下说话。

和只改稿子的去 AI 味工具不同，开口管的是从录音到成片的整条链。

## 安装

把这个仓库的地址发给你的 AI 助手，跟它说"帮我安装这个 skill"。或者手动：

```bash
git clone https://github.com/syydaniel/kaikou ~/.claude/skills/kaikou
pip install -r ~/.claude/skills/kaikou/tools/requirements.txt
python ~/.claude/skills/kaikou/tools/doctor.py
```

然后跟 AI 说："用开口，帮我用自己的声音配这段旁白。"

## 需要什么

- 苹果芯片的 Mac（三个克隆模型通过 mlx-audio 本地运行；其他平台见 `tools/doctor.py` 给的替代办法）。
- 大约 20 分钟的录音时间（手机语音备忘录就够）。
- 不需要联网调用任何付费接口。

## 目录

```
SKILL.md        给 AI 看的总说明
docs/           每一步的规矩和原因
tools/          录音页、参考清理、克隆、回听打分、稿子检查、停顿和变速、音效
```

## 和《卡字》的关系

开口是《卡字》（让讲解动画卡在旁白的字上，https://github.com/syydaniel/kazi）的姊妹 skill。卡字管"画面跟着声音走"，开口管"声音本身像个人"。两个可以一起用：先用开口配出旁白，再交给卡字做画面。

## 许可

MIT。三个克隆模型各自的许可：Qwen3-TTS 和 VoxCPM 是 Apache-2.0，LongCat-AudioDiT 是 MIT，都允许商用；用之前请再看一眼它们的最新许可。克隆别人的声音之前，请先取得本人同意。
