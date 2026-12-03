# GPT Image 工作台

[English](README.md) · **中文** · [日本語](README.ja.md) · [한국어](README.ko.md) · [Русский](README.ru.md)

**用你自己的 OpenAI API key 调用 `gpt-image-2.6-sunburst` 的出图工作台。在 AI 智能体里说一句话就能出图，网页上实时看到图片、这张花了多少钱，以及还剩多少余额。**

![GPT Image 工作台：图库](docs/screenshot.png)

*在智能体里说一句，网页上实时出现：*

![AI 智能体出图时，网页图库实时显示进度](docs/agent-sync.png)

## 它能做什么

- **在 AI 智能体里直接出图**：对 Claude Code、Codex 或别的能运行命令的智能体说「出一张 2K 16:9 的……」，它会调用官方接口出图、存到本地，并告诉你这张花了多少钱。
- **网页图库实时同步**：智能体出图时，网页上会出现「正在出图」的卡片和计时，出完自动换成结果。你也可以直接在网页上出图。
- **参数齐全**：GPT Image 2 · GPT Image 2.5 / 2.6 的 sunburst / flare；1K / 2K / 4K 任意比例（最大 3840×2160）；质量从 low 到 **xhigh / max**；最多 16 张参考图；遮罩局部重绘。
- **花费统计。** 每张图按 OpenAI 返回的 token 用量计费，工作台汇总今天、本月和累计花费，并从上次同步或手动填写的余额中扣除后续用量。
- **图库**：收藏、按状态筛选（已完成 / 生成中 / 失败）、搜索、一键复用参数、把结果当参考图继续改。删除的图会移到 `.trash` 文件夹，不会直接抹掉。
- **哪里都能打开**：同一个网页可以放在 GitHub Pages 上。在运行着本机服务的电脑上打开，会自动连上本机服务；在别的设备上打开就是「浏览器模式」，key 和图都只存在那个浏览器里。
- **对 AI 说「同步余额」。** AI 会从 OpenAI 官网读取当前组织的 API 余额，写回本地工作台。想定时更新，也可以使用[可选浏览器扩展](extension/README.md#中文)。
- **五种语言**：English、中文、日本語、한국어、Русский，默认跟随浏览器语言，也可以在网页上切换。
- **支持中转站**：兼容 one-api、new-api 等 OpenAI 中转，支持返回图片链接、按张计费、直接读取中转站的真实余额，见下面的[中转站](#中转站兼容-openai-的中转服务)一节。
- **官方接入字节 Seedream（即梦）**：Seedream 5.5 / 5.0 Pro / 5.0 Flash / 4.0 走火山方舟官方 API，不经过中转站。和 GPT 混在同一个模型菜单里；5.5 能出 4K、透明背景，最多 10 张参考图，按人民币计费。见下面的「Seedream」。
- **零依赖**：只需要 Python 3.9 以上，不用 `pip install` 任何东西。

### 本地服装与姿势图库

在本地工作台的提示词输入框下方打开 **「服装与姿势」**。第一次使用可先看[图库下载与保存位置](#图库下载与保存位置)。

**1. 挑服装。** 在「夏季穿搭 → 短款连衣裙」中选中 `SUM-0039`，右侧就能看清珊瑚红连衣裙、草编手袋和凉鞋。点「加入参考图」把它放进提示词输入框。

![夏季短款连衣裙网格，右侧预览选中的珊瑚红套装 SUM-0039](docs/library-outfits-zh.webp)

**2. 给同一姿势换机位。** 下图并排放了 `P024 单腿后抬` 的三次实际预览，从左到右是正面、侧面和俯视。这次选俯视，作为第 2 张参考图。

![同一单腿后抬姿势的正面、侧面和俯视预览，各自选中的视角按钮为橙色](docs/library-pose-angles-zh.webp)

**3. 在提示词里分工。** 图 1 管穿搭，图 2 管姿势和机位。两张图按添加顺序编号，可以直接写进同一条 9:16 夏日街拍提示词。

![输入框中的两张参考图分别标为 1 和 2，提示词指定图 1 的红裙与图 2 的俯视站姿](docs/library-composer-zh.webp)

*截图中的服装与姿势素材来源于 [@giaaibusi](https://x.com/giaaibusi)。*

#### 图库下载与保存位置

**v0.5.0 新功能。** 第一次打开本地工作台时，页面会显示下载大小和 **「立即下载」「不下载」** 两个按钮。选项在屏幕上可见满 **20 秒** 后，工作台会自动从上游 GitHub 仓库下载缺少的图库。完整图库包含 **1,407 套服装、288 组姿势（1,439 张视角图）**，下载量约 **820 MB**，安装时建议预留 **1.7 GB** 空间。

- **暂时不需要**可以直接点「不下载」，工作台重启后也会记住。下载途中可以点「停止下载」，以后从「服装与姿势 → 立即下载」继续。遇到网络中断可点「重试」，已装好的图库会保留，尚未完成的那一套会重新下载。
- **保存位置**默认为用户主目录下的 `Pictures/gpt-image-libraries`。启动前设置环境变量 `GPT_IMAGE_LIBRARY_DIR` 可以换盘，设置 `GPT_IMAGE_AUTO_DOWNLOAD=0` 可以预先关闭自动下载。安装图库需要启动本地服务，单独打开 GitHub Pages 使用的是纯浏览器模式。
- **选图生图**时，在输入框下方点「服装与姿势」，按分类或编号选服装，或先选动作再切换视角。点「加入参考图」后可与自己上传的图片混用。参考图按添加顺序编号，提示词可以写“服装按图 1，姿势和机位按图 2”。浏览读取本机文件，点生成时才会把选定的原图发给你配置的生图 API。

**已有图库**可以直接接入。在本机服务使用的 `config.json` 旁创建 `reference-libraries.local.json`，填入已分类的目录。工作台优先使用这些目录，只自动安装尚未配置的图库。

```json
{
  "outfits": {"root": "D:/图库/服装"},
  "poses": {"root": "D:/图库/姿势"}
}
```

服装目录的结构是 `大类/子类/编号.webp`，姿势目录是 `体系/动作分类/姿势组/视角_编号.png`。每个库还可填写 `thumbnails`，指向目录结构相同的缩略图库（服装用 WebP，姿势用 JPG）。重新打开图库会读取目录中的变化。

**素材来源与使用范围。** 工作台从固定的上游版本下载并校验文件，在本机保留来源许可。工作台的 MIT 许可适用于工作台代码。服装来源对素材重新打包分发另有说明，姿势来源明确将图片及原始数据限定为**非商业用途**，并注明原作者为 @giaaibusi。[服装来源与素材条款](https://github.com/paipiange/nvzhuang/blob/f13741ebc09c73a63b92f626a115a1bb74ed779f/docs/LICENSE-DECISION.md) · [姿势来源与许可](https://github.com/paipiange/ai-pose-gallery-zh/blob/0596708b11fe7ce874ac519e4f2538c92918b07f/LICENSE)。

## 安装

### 作为 Claude Code 技能（推荐）

```bash
git clone https://github.com/konglingbukong/gpt-image-studio ~/.claude/skills/gpt-image
```

1. 运行 `start.bat`（Windows）或 `sh start.sh`（Mac / Linux），浏览器会打开 `http://127.0.0.1:8765`。
2. 在 设置 → API 配置 里填你的 OpenAI API key，点「测试连接」（不花钱）。
3. 在 Claude Code 里让它出图就行了。

key 也可以用环境变量 `OPENAI_API_KEY` 提供，或者写进 `config.json`（参考 `config.example.json`；这个文件不会被 git 提交）。

### 只用网页（不用安装）

打开 **https://konglingbukong.github.io/gpt-image-studio/**，在设置里填好 key 就能出图。这时用的是浏览器模式：key 和图片只存在你的浏览器里，浏览器直接请求 OpenAI，中间不经过任何第三方服务器。

### 其他智能体（Codex、Cursor、Gemini、Antigravity、WorkBuddy……）

按你的智能体支持哪种，选一种接法：

**① 通过 MCP 接入。** 把 `scripts/mcp_server.py` 注册为 MCP 服务，即可使用 `generate_image`、`check_connection`、`get_spending` 和 `sync_balance`。把下面的 `<路径>` 换成你克隆的文件夹。

- **Claude Code**：`claude mcp add gpt-image -- python <路径>/scripts/mcp_server.py`
- **Codex**（`~/.codex/config.toml`）：
  ```toml
  [mcp_servers.gpt-image]
  command = "python"
  args = ["<路径>/scripts/mcp_server.py"]
  ```
- **Cursor / Gemini CLI / 其他用 JSON 配置的客户端**（`mcpServers` 字段）：
  ```json
  { "mcpServers": { "gpt-image": { "command": "python", "args": ["<路径>/scripts/mcp_server.py"] } } }
  ```

#### 对 AI 说「同步余额」

1. 在工作台里设置自己的 OpenAI 项目 API key，然后在 AI 可以访问的浏览器里登录 OpenAI 并选好组织。Edge、Chrome 都可以，取决于你的 AI 客户端能连接哪个浏览器。[打开官方账单页](https://platform.openai.com/settings/organization/billing/overview)
2. 直接对 AI 说 **「同步余额」**。如果浏览器提示登录或允许连接，在浏览器里完成即可。AI 会读取 **API credit balance**，核对组织，然后告诉你美元余额和读取时间。整个过程无需手抄金额或安装本项目的扩展。
3. 打开本地工作台，顶部就能看到余额。工作台关着也可以同步。两次同步之间，显示值会随工作台记录的花费更新。

这个功能需要 AI 客户端能访问已登录的浏览器。已有用户更新代码后，重新连接一次 MCP 服务即可加载新工具。

**② 技能文件夹**：支持 `SKILL.md` 格式的智能体（Codex、WorkBuddy 等），把整个文件夹放进它们的技能目录就行。

**③ 说明文件**：其他能运行命令的智能体，让它读 [AGENTS.md](AGENTS.md) 照着做。

不管用哪种接法，出的图都存进同一个文件夹，并实时出现在网页工作台上。

**已验证可用**：Claude Code、Codex（含 ChatGPT 桌面版）、WorkBuddy、Antigravity、DeepSeek Harness（dsh）。完整列表、各家的配置写法、接口格式和新智能体的接入步骤，见 **[docs/INTEGRATIONS.md](docs/INTEGRATIONS.md)**。你用的智能体还没支持的话，欢迎到 Issues 提「适配申请」，或者参照 [CONTRIBUTING.md](CONTRIBUTING.md) 自己接好后提交 PR。

## 中转站（兼容 OpenAI 的中转服务）

很多人不是直连 OpenAI，而是通过中转站（one-api、new-api 这类）来用 gpt-image，这些也都能用：

- **怎么填**：设置 → API 配置 里，API URL 填中转站的地址（一般以 `/v1` 结尾），API Key 填中转站给的 key。中转站的模型名不一样（比如叫 `gpt-image-2.5`）的话，在模型菜单里直接输入它的名字。
- **返回图片链接**：有的中转站返回的是图片链接而不是图片数据，程序会自动下载保存，跟官方一样。
- **严格的中转站**：如果中转站不认官方才有的参数（`moderation`、`output_format`、`background`），打开「**只发送基础参数**」就行。遇到这种报错时，提示里也会告诉你这么做。
- **按张计费**：中转站大多按张收费。在「计费 → 按张计费」里填上单价，花费就按张算，不再按 token 算。
- **真实余额**：中转站支持 one-api / new-api 的账单接口的话，会自动读取中转站的真实余额，不用手动校准。
- **测试连接**：只支持 `GET /models` 的中转站也能正常测试。

命令行对应的 `config.json` 字段：`"api_url"`、`"api_key"`、`"model"`、`"minimal_params": true`、`"rates": {"per_image": 0.04}`、`"balance_source": "auto" | "relay" | "manual"`。

## Seedream（字节即梦，火山方舟官方接口）

Seedream 模型和 GPT Image 在同一个模型菜单里，选中后请求直接发到火山方舟官方接口，用的是火山自己的 key，不经过任何中转站。

- **准备**：在火山方舟控制台开通要用的 Seedream 模型、充值、创建 API Key。把 key 填到 设置 → API 配置 → **Seedream（火山方舟）**，或者设置环境变量 `ARK_API_KEY`。点「**测试 Seedream 连接**」免费检查能不能用。
- **模型**：Seedream 5.5（最高 4K，能出透明背景）、5.0 Pro（最高 2K，人脸最好）、5.0 Flash（最便宜）、4.0。尺寸分 1K / 1.5K / 2K / 4K 档，比例随意（最宽 16:1）；最多 10 张参考图（4.0 是 14 张）。
- **费用**：从火山账户扣人民币，每张约 ¥0.12～0.60（5.5 出 4K 是 ¥0.52），和美元花费分开统计。火山的 key 查不了余额，所以在 设置 → 余额 → 火山方舟余额 里填一次当前余额、充值时记一笔，之后自动减去本工具的花费。
- **和 GPT 的区别**：没有「质量」档位，也没有遮罩局部重绘（把要改的地方写进提示词）。默认不加 AI 水印。「提示词改写」决定模型改写你提示词的程度（标准 / 快速）。
- **海外账号（BytePlus ModelArk）**：Seedream 接口地址填 `https://ark.ap-southeast.bytepluses.com/api/v3`，模型名用 `dola-seedream-…`。

命令行：`python scripts/gen.py --prompt-file p.txt --model doubao-seedream-5-5-261028 --size "4K 9:16"`。`config.json` 字段：`"ark_api_key"`、`"ark_api_url"`、`"ark_watermark"`、`"ark_optimize"`、`"ark_low_balance_warn"`、`"ark_prices"`。

## 命令行用法

```bash
python scripts/gen.py --prompt-file prompt.txt --size "2K 16:9" --quality high --name 封面
python scripts/gen.py --prompt "一只橘猫" --size 1024x1024 --quality low
python scripts/gen.py --prompt-file p.txt --ref face.png --ref outfit.png --size "4K 9:16"
python scripts/gen.py --check          # 只测 key 和网络，不花钱
python scripts/gen.py ... --json       # 只输出一行 JSON，给脚本和适配程序用
```

完整参数见 [SKILL.md](SKILL.md)。命令行提示默认是英文，在 `config.json` 里写 `"lang": "zh"` 就改成中文。

## 个性化

在技能文件夹里新建 `rules.local.md`，写上你自己的偏好（默认规格、写提示词的习惯等），智能体出图前会先读它。这个文件不会被 git 提交。

## 安全说明

- 本机服务只监听 `127.0.0.1`，并且检查 `Host` 和 `Origin`，只接受本机页面和 `config.json` 里 `allowed_origins` 列出的网站发来的请求，别的网页没法拿它来花你的钱。
- key 只会发给你设置的 API 地址（默认是 OpenAI 官方）。

## 费用说明

花费按 `config.json` 里的 `rates`（美元 / 百万 token）计算，默认值是写作时 gpt-image-2.5 的价格：文字输入 5、图片输入 8、图片输出 30。**OpenAI 调价后请到 设置 → 计费 里修改。** 显示的余额是估算值，以 OpenAI 后台为准。

## 致谢

界面布局参考了 [CookSleep/gpt_image_playground](https://github.com/CookSleep/gpt_image_playground)（MIT），代码是独立编写的。

## 许可

工作台代码采用 [MIT](LICENSE) 许可。下载的参考图遵循各自的[上游素材条款](#本地服装与姿势图库)。
