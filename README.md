# kefu-dialogue-retouch · 飞鸽客服对话截图修图

精确重绘抖音电商飞鸽客服工作台聊天截图的智能体技能（Skill）。安装到任何 AI 智能体（Claude Code、豆包及其他兼容 agent）后，按对话引导即可在截图末尾追加客服回复、买家回复，画 QIC 编码文字框，把"未读"改"已读"、去掉"回到最后"按钮。

全程脚本像素级重绘，**不用 AI 改图**——订单号、金额、物流单号等关键信息绝不被重新生成。

## 功能

- 追加客服消息：右侧蓝色气泡，昵称和头像沿用原图（像素级复制），带"已读"状态
- 追加买家消息：左侧头像 + 白色气泡，头像直径按原图实测自动缩放（28px/40px 等版式通吃）
- 底部输入区画白底粗体文字框："QIC编码：xxx"
- 替换末条客服消息（`--replace-agent`）
- "未读"改"已读"（`--mark-read`）、去掉"回到最后"按钮（`--remove-back`）
- 聊天内容自动上移、底部输入栏保留，原尺寸 PNG 交付
- 只支持飞鸽客服工作台截图（其他平台界面参数不同）

## 安装

**Claude Code（macOS / Linux）**：

```bash
git clone https://github.com/jacksun1319/kefu-dialogue-retouch.git ~/.claude/skills/kefu-dialogue-retouch
```

**Claude Code（Windows）**：

```bash
git clone https://github.com/jacksun1319/kefu-dialogue-retouch.git "%USERPROFILE%\.claude\skills\kefu-dialogue-retouch"
```

**其他智能体**（Codex、OpenClaw 等）：克隆或解压到该智能体的技能目录（各家目录不同，参照其文档）；SKILL.md 是通用指令格式，宿主有弹窗提问工具就能走逐题弹窗，没有则文字提问。

装好后**重开会话**（技能是会话启动时加载的），对智能体说"改一下这张飞鸽客服截图"并附图即可，也可用 `/kefu-dialogue-retouch` 直接调用。

**依赖**：Python 3.8+。首次运行 `scripts/run.sh` 会自动创建虚拟环境并安装 Pillow、numpy（约 1 分钟）；Linux 需系统装有中文字体（思源黑体 / Noto Sans CJK 均可，或运行时 `--font` 指定）。

**更新**：在技能目录里 `git pull`，重开会话；zip 用户重新下载，删旧目录、解压新包。运行时会自动提示有新版本。

### 国内安装与访问

直连 GitHub 慢或失败时：

```bash
# 克隆（gh-proxy 加速）
git clone https://gh-proxy.com/https://github.com/jacksun1319/kefu-dialogue-retouch.git ~/.claude/skills/kefu-dialogue-retouch
```

- zip 下载：把 `https://gh-proxy.com/` 加在 `https://github.com/jacksun1319/kefu-dialogue-retouch/archive/refs/tags/<版本>.zip` 前面
- 加速域名失效时换 `https://ghfast.top/` 前缀，或搜索当时可用的 gh proxy
- 更新检查内置双源：raw.githubusercontent 不可达时自动切 jsdelivr（国内直连可达），无需任何配置

## 使用

对智能体说"改一下这张飞鸽客服截图"并附上原图。流程自动走：

1. **预检**（`--inspect`）：检测客服昵称行、未读、按钮、头像版式，按结果决定要问什么
2. **逐题弹窗**收集三项内容：客服回答 / 用户回答 / 文字框数字（纯自由填空）
3. **脚本出图** + 单行 JSON 报告核对 + 质检清单目检
4. 原尺寸 PNG 交付

## 版本与更新

- `scripts/run.sh --version` 查看版本（单一来源：根目录 `VERSION` 文件）
- 每次运行自动检查更新（24 小时一次，离线静默跳过）；报告出现 `update_available: true` 即有新版
- 更新方式：git 克隆者 `git pull`；zip 用户重新下载，删旧目录、解压新包、重开会话

## 自检

```bash
scripts/run.sh --selftest                    # 合成图用例，17 项
scripts/run.sh --selftest --image 某张截图.png  # 附带一张真实截图验证
```

## 许可证

[MIT](LICENSE) —— 任何人可自由使用、修改、再分发，只需保留版权与许可声明。
