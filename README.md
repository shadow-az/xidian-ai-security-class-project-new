# 人工智能安全课程基础项目

班级仓库：[CDJDAA/xidian-ai-security-class-project-new](https://github.com/CDJDAA/xidian-ai-security-class-project-new)。

本课程目录包含四个基础项目，供同学选择开展源码阅读、复现、功能扩展与安全分析。前三个来自 GitHub 上游源码，第四个为本地整理的“Intelligence Gathering”。各项目独立安装和运行，共用课程仓库的分支与提交规范。

## 项目选择

| 编号 | 项目 | 主要内容 | 项目说明 | 课程任务 |
| --- | --- | --- | --- | --- |
| 01 | AI-Researcher（HKUDS） | 自动研究流程与研究代理 | [README](projects/project-01-ai-researcher/README.md) | [COURSE](projects/project-01-ai-researcher/COURSE.md) |
| 02 | AI-Scientist-v2（SakanaAI） | 研究想法生成、实验树搜索与论文生成 | [README](projects/project-02-ai-scientist-v2/README.md) | [COURSE](projects/project-02-ai-scientist-v2/COURSE.md) |
| 03 | DeepTutor（HKUDS） | 智能辅导、知识问答与学习代理 | [README](projects/project-03-deeptutor/README.md) | [COURSE](projects/project-03-deeptutor/COURSE.md) |
| 04 | Intelligence Gathering | 多源采集、内容分析、知识库归档与研究想法生成 | [README](projects/project-04-Intelligence%20Gathering/README.md) | [COURSE](projects/project-04-Intelligence%20Gathering/COURSE.md) |

## 目录结构

[项目功能与论文汇报提纲](docs/研序-项目功能与论文汇报提纲.md) · [工作流运行记录](output/research-workflow/)

```text
xidian-ai-security-class-project/
├── README.md
├── 一键启动论文工作流.lnk
├── launch_workflow.py       Windows 启动器
├── research_workflow.py     命令行入口
├── workflow/                工作流后端及 ui/ 前端
├── tests/                   工作流回归测试
├── docs/                    项目介绍与汇报素材
├── 资料/                    本地论文与参考材料
├── output/                  运行记录、论文版本与实验数据
├── .gitignore
└── projects/
    ├── project-01-ai-researcher/
    ├── project-02-ai-scientist-v2/
    ├── project-03-deeptutor/
    └── project-04-Intelligence Gathering/
```

每个项目都包含中文使用 README.md 和课程任务 COURSE.md。README 按环境准备、依赖安装、模型配置、启动、首次演示与排错组织；整理前的说明保存在各项目 README.original.md。各自的依赖、示例与原始许可文件保存在对应目录内。

## 开始使用

1. 选择一个项目，阅读其 README 与 COURSE.md，再进入该项目目录执行安装和启动命令。
2. 四个项目分别创建环境，按各自要求配置模型服务与 API Key。
3. 先运行小规模示例，记录环境和结果，再修改代码；本次目录整理不代表已完成运行验证。
4. Intelligence Gathering 适合从本地资料处理与知识归档流程入手；基础启动见 [项目 04 快速开始](projects/project-04-Intelligence%20Gathering/README.md#快速开始)。
5. AI-Scientist-v2 上游要求 Linux、NVIDIA GPU、CUDA 和 PyTorch，并会执行模型生成代码，应遵循其隔离运行说明。

项目 02 与项目 04 是独立项目。Intelligence Gathering 的可选实验适配层要求特定接口，不能因两者放在同一课程目录就认为已经互相兼容。

## 论文工作流 · 04 → 03 → 01

先在仓库根目录用项目 04 处理一份已采集的本地 JSONL。每行提供 `title`、`url` 或 `source_url`，以及 `abstract`、`fulltext_excerpt`、`content`、`text`、`desc`、`description` 中的一个正文来源。命令优先使用项目 04 的 `.venv`，也可以通过 `--python-04` 指定已安装项目 04 依赖的解释器。

```powershell
python research_workflow.py prepare --topic '知识库问答的引用准确性' --source '<本地 JSONL 路径>' --run-dir 'output/research-workflow/citations'
```

04 去重后生成 `evidence.json` 和 `kb-docs/`，给每个文件绑定稳定的证据编号和原始链接。`--run-dir` 指向新目录，省略时会分配独立运行目录。可在 API 配置期间先执行 04，之后从保存的目录接续。

**03 导入和检索** · DeepTutor 的嵌入配置就绪后，在配置好的 DeepTutor 环境中执行以下命令。用实际运行目录的绝对路径替换 `$runDir`，保留证据文件名。已有 DeepTutor 检索导出时可以直接执行 `retrieve`。

```powershell
$runDir = '<运行目录绝对路径>'
deeptutor kb create citations --docs-dir (Join-Path $runDir 'kb-docs')
deeptutor kb search citations '知识库问答的引用准确性' --format json | Set-Content -Encoding utf8 -LiteralPath (Join-Path $runDir 'tutor-search.json')
```

```powershell
python research_workflow.py retrieve --run-dir 'output/research-workflow/citations' --search-json 'output/research-workflow/citations/tutor-search.json'
```

`retrieve` 读取 DeepTutor 默认 LlamaIndex 格式中的 `sources`，核对文件名和摘录内容，生成保留原始链接和片段的 `retrieval.json`。更换检索结果时使用独立运行目录。

**01 研究方案与草稿** · `retrieve` 完成后，可用 `draft --bailian` 生成方案。仓库根目录的 `.env.bailian` 保存 `DASHSCOPE_BASE_URL` 和 `DASHSCOPE_API_KEY`。业务空间地址取自百炼控制台，密钥填在 `DASHSCOPE_API_KEY=` 后。命令将研究主题和检索摘录发给百炼，校验最终回复中的引用后输出草稿。

在工作台右上角点击模型名，进入「系统配置 → 论文写作模型」，可选择 `qwen4-35b-a3b` 或 `qwen3.7-flash` 并点击「应用写作模型」。选择保存在本机 `output/writing-model.txt`，网页和命令行共用，未选择时沿用 Flash。网页一次运行内的方案和正文共用启动时的模型。切换会影响后续研究空白分析、方案、正文、扩写、审稿和润色。资料问答、文献对比与实验继续使用 Flash，检索仍使用 `text-embedding-v4`。

```powershell
python -m pip install 'openai>=1.52.0' python-dotenv
python research_workflow.py draft --run-dir 'output/research-workflow/citations' --bailian
```

也可以用 `--proposal-json` 读取已有方案。`title`、`research_question`、`hypothesis`、`method`、`baseline`、`metrics`、`limitations` 均为字符串。`related_work` 是陈述列表，每条包含 `text` 和 `source_ids`。`source_ids` 必须填写 `retrieval.json` 中支持该陈述的证据编号。

```powershell
python research_workflow.py draft --run-dir 'output/research-workflow/citations' --proposal-json '<本地方案 JSON 路径>'
```

01 核对引用后写出 `proposal.json` 和 `paper_draft.md`。草稿中可以从相关工作直接跳到原始链接，并查看对应的检索片段。实验结果固定标为「待实验」。需要针对成稿问答时，可以用 `deeptutor kb add citations --doc <草稿绝对路径>` 导回同一个知识库。

研究方案就绪后，可调用项目 01 的论文写作入口。命令读取本次检索证据和研究方案，生成包含摘要、方法、实验设计、讨论和参考文献的 `paper.md`，并保存结构化的 `paper.json`。可用 `--focus` 指定研究边界。

```powershell
python research_workflow.py paper --run-dir 'output/research-workflow/citations' --focus '在多智能体任务交接中追踪职责与完成凭据'
```

01 默认生成英文学术论文，目标篇幅为 1,800–2,500 词。加上 `--course` 会采用与网页相同的扩展结构，目标为 3,200–4,200 词，增加案例章节并核对引用覆盖的文献数量。实际篇幅由模型输出决定。未完成的实验标为 pending validation。

### 使用本地前端

完成项目 04 与项目 03 的环境安装，并在仓库根目录配置 `.env.bailian` 后，可从仓库根目录启动界面。论文阶段使用仓库根目录 `.venv` 中的 OpenAI SDK 和 `python-dotenv`。

```powershell
.\.venv\Scripts\python.exe research_workflow.py serve
```

在浏览器打开 [论文工作流](http://127.0.0.1:8790/)，点击「四个项目能做什么」可查看各项目的独立能力和在整合工作台中的用法。

### 从研究空白到英文稿

1. 「研究方案」把检索片段、尚未回答的问题、拟议贡献和检验方法放在一起。新方案自动生成这些内容，旧方案可点「分析文献与创新点」。分析范围限于此次检索的材料。选中思路后，可在引言与讨论章节扩写时使用。
2. 「实验中心 → 对照实验与补测」显示方案中的验证方法。语义职责偏移项目还会根据已有记录推荐补测。填入配置后，核对案例、重复次数和预计调用量，再启动百炼实验。离线对照使用 16 对合成短语和固定词表，结果只用于检查规则行为。回填生成论文新版本。
3. 「论文写作」支持整篇英文润色及旧稿翻译。该操作会将论文内容发送给百炼。系统逐段检查数字、引用标记和待验证状态，候选稿可与原文对照，采纳后另存为新版本。分章节扩写的长度单位为英文词。
4. 展开「查看论文图表」预览或下载 PNG。流程图使用当前版本的引用，统计图表只取已回填的实验。正式导出使用保存的英文稿或页面标明的候选稿，浏览器本地副本不参与导出。同一来源的不同页共用文献号，正文保留页码。投稿前请核对原文、署名、参考文献元数据及具体会议模板。
5. 署名留空时采用匿名单栏稿式。Word、PDF 和 LaTeX ZIP 均包含图题和参考文献。解压 ZIP 后使用 XeLaTeX 编译 `main.tex`，图表数据及关联的实验编号见 `figure-data.json`。导出依赖安装在 04 环境中，可使用 `uv sync --project "projects/project-04-Intelligence Gathering" --locked` 安装。

### 实验中心（阶段一）

完成 03 检索后，打开「研究设计 → 实验中心」。当前提供语义职责偏移的合成预实验，可对照研究方案选择资料核对和文稿合并案例。每个任务包含遗漏、重复、变义、归属错误和正常对照。使用本地 CPU 统计，无需 Docker、CUDA 或项目 02 的训练环境。

1. 在「新建对照实验」选择案例、重复次数和调用预算。每个案例每轮需要 5 次百炼请求，包含原始交接、仅修复交接、仅重做上游、仅重做下游四次动作模拟及一次上游生成。原始组和下游重做组的输入相同。仅发送内置任务数据，不执行模型返回的代码。
2. 启动后可暂停或停止。在途请求仍可能计费。暂停可以续跑，停止保留记录且不能重启。请求总次数包含失败和重试，累计请求耗时按已返回的请求计算，二者均不保证具体金额。请只用一个服务进程操作同一项目。服务中断后未确认的请求仍占次数，续跑可能再次请求该步。
3. 统计以完整配对为单位。交接字段逐条比对，动作按编号、操作、角色、凭据及其出现次数匹配，忽略顺序。预设错误类型不代表自然发生率。原始请求内容、结构化响应和日志见项目目录下的 `lab/<实验编号>.json`。可用 `python -m unittest discover -s tests -t .` 离线测试。
4. 完成后展开「回填实验结果 · 预览」，确认后为含实验设计章节的论文新增版本。旧版本、原始论文文件保留。摘要、结论仍需另行复核，未执行的研究内容保留待验证。

1. 在「研究准备」填写主题和研究重点，或使用「语义职责偏移」示例。可在「检索问题」中自定义最多四条查询，也可在「实验准备」填写样本、对照和指标，供 01 写作时参考。
2. 从课程示例、`资料` 文件夹或 UTF-8 JSONL 预检资料。对于本地 PDF、PPTX、Markdown，指定 PDF 页码、幻灯片张数或每 30 行的文本单元。检查出处及摘录，可在候选区取消勾选、按类型筛选，并导出所选 JSONL 和研究准备单。
   也可选择「检索 arXiv」，直接预览并勾选论文摘要，或指定 PDF 页码提取有页码的正文摘录。搜索和提取只访问 arXiv，可以和本地材料一起提交。
3. 选择仅整理资料、检索证据、生成研究方案或生成完整论文草稿。预检和整理在本机运行。检索会把选中摘录发给百炼嵌入接口，写作使用命中证据。实验未实测时，论文结果保留待验证。
4. 在运行面板查看证据或下载产物。失败后可在同一运行中重试，已完成的阶段会复用。历史论文和实验记录也可在工作台查看。

## 协作方式：Fork → 个人分支 → 推送 → PR

本课程统一采用 Fork 方式：每位同学在自己的 GitHub 账号下保存和修改项目，通过 Pull Request（PR）向班级仓库提交作业。**不需要教师添加协作者，也不需要接受仓库写入邀请。** 各自的修改不会影响其他同学或班级基础代码。

### 1. Fork 班级仓库

登录自己的 GitHub 账号，点击本仓库右上角 **Fork → Create fork**，在自己的账号下建立副本。

### 2. 下载自己的副本

在电脑安装 Git，将下面的 `YOUR_USERNAME` 替换为自己的 GitHub 用户名。若 Fork 时改了仓库名，也要替换对应名称：

```bash
git clone https://github.com/YOUR_USERNAME/xidian-ai-security-class-project-new.git
cd xidian-ai-security-class-project-new
git remote -v
```

确认 `origin` 指向**自己的账号**，而不是 `CDJDAA`。合集包含较大的上游示例和演示资源，首次下载可能较慢。

### 3. 创建个人作业分支

在课程仓库根目录执行，将 `YOUR_STUDENT_ID` 替换为学号；以下以项目 04 为例：

```bash
git switch main
git switch -c students/YOUR_STUDENT_ID/project-04
```

进入所选项目目录，按照该项目 README 安装、配置并运行。其他项目替换编号和目录即可，不要在项目子目录重新初始化 Git。

首次使用 Git 时，设置自己的姓名和 GitHub 已验证邮箱（或 GitHub 提供的隐私邮箱）：

```bash
git config user.name "自己的姓名或GitHub用户名"
git config user.email "自己的GitHub邮箱"
```

### 4. 分次提交并推送到自己的仓库

每完成一个功能或修复一个问题，回到课程仓库根目录执行：

```bash
git add "projects/project-04-Intelligence Gathering"
git diff --cached
git commit -m "项目04：说明本次具体改动"
git push -u origin students/YOUR_STUDENT_ID/project-04
```

首次推送后，继续在同一分支修改、commit，再执行 `git push` 即可。提交前检查差异，勿加入密钥、Cookie、个人数据、依赖环境或日志。Git 只记录已提交的修改，不会自动记录每次保存文件。

### 5. 向班级仓库创建 PR

在自己的 Fork 中选择作业分支，点击 **Contribute → Open pull request**；也可从班级仓库的 **Pull requests → New pull request → compare across forks** 进入。

确认比较方向：

| 字段 | 应选择的内容 |
| --- | --- |
| base repository（目标仓库） | `CDJDAA/xidian-ai-security-class-project-new` |
| base（目标分支） | `main` |
| head repository（来源仓库） | 自己账号下的 Fork |
| compare（来源分支） | `students/自己的学号/project-04` |

PR 标题为 `[项目编号] 学号 - 姓名`，按自动显示的作业模板填写。**第一次有实际改动并推送后，就创建草稿 PR（Draft pull request）**，方便教师持续查看进展。完成作业后点击 **Ready for review** 转为待审阅。

只要继续向这个 PR 对应的个人分支推送，PR 就会自动更新，无需每次重新创建。只有 Fork、没有实际改动时，无法创建有差异的作业 PR。

## 教师如何查看修改

进入班级仓库的 [Pull requests](https://github.com/CDJDAA/xidian-ai-security-class-project-new/pulls)，选择同学的 PR：

- **Commits**：查看每次提交的内容、提交者和时间。
- **Files changed**：查看相对于基础版本的逐行改动，并添加审阅意见。
- **Conversation**：查看作业说明、讨论和反馈。

**只 Fork 或只向个人仓库推送，不会自动出现在班级仓库的作业列表或 main 提交记录中。必须向班级仓库创建 PR，才能集中审阅。** 同学分支保存在各自的 Fork 中，不会自动出现在班级仓库的分支列表里。

班级仓库 [main 历史](https://github.com/CDJDAA/xidian-ai-security-class-project-new/commits/main/) 只反映课程基础版本及已合并的改动。教师无需合并作业 PR 即可查看和评分，是否合并由教师决定。

## 作业提交要求

- 每个作业分支对应一份 PR，持续提交，不要最后一次性上传全部改动。
- 交付代码及报告：任务目标、环境版本、修改说明、复现步骤、验证结果和已知问题。
- 实际未运行或验证的部分应明确注明；截图与报告去除个人信息。
- 不提交 API Key、Cookie、浏览器登录状态、虚拟环境或运行日志；大型模型和数据提供获取说明。
- 保留原作者版权与许可证，注明二次开发内容。
- 评阅期间不要强制推送、删除作业分支或重写提交历史，便于追溯修改。
- 截止时由教师记录各 PR 的最终提交编号（Commit SHA），固定评阅版本。

## 来源、许可与整理状态

前三个项目的使用 README 记录整理时的上游提交编号，项目 04 来自本地教学版；保留原作者版权，不用课程说明替代上游许可。

- AI-Researcher 本次下载根目录没有独立 LICENSE 文件，使用与分发前需核实上游授权。
- AI-Scientist-v2 和 DeepTutor 保留各自 LICENSE。
- Intelligence Gathering 基于 MediaCrawler 二次开发，遵循项目内的非商业学习许可证；每位同学独立配置自己的 API。

AI-Researcher 有 182 个文件名为兼容 Windows 做了字符替换，当前目录未保留名称对照文件，可对照原始压缩包检查名称。文件内容未因此修改；按原名访问资源的代码可能需要适配。原始压缩包和上游 Git 元数据保存在本机课程目录旁的“课程项目下载备份”，不会随课程源码自动发布。

Intelligence Gathering 以源码副本加入，已排除本地密钥、虚拟环境、生成数据、知识库、日志和旧发布目录；原始本地项目保留。本仓库发布课程源码与使用说明，尚未统一安装依赖或完成四个项目的运行验收。上传前已将发现的上游示例硬编码密钥改为环境变量读取或占位符，运行时请自行配置凭据。

### 项目 01 的 Docker CPU 实验（阶段二）

运行工作台后，从「实验中心 → 01 · Docker CPU 实验」进入。先启动 Docker Desktop 的 Linux 引擎。可选本地镜像为项目 01 原镜像 `tjbtech1/airesearcher:v1`（Python 3.10，支持 NumPy）和 `python:3.11-slim`（标准库）。若缺少精简镜像，可执行 `docker pull python:3.11-slim`。执行时按镜像 ID 固定版本，不自动拉取。每台工作台服务同时调度一个 CPU 实验，请使用单个服务进程。

- 离线基线运行字段比较规则，不调用模型。AI 分类使用百炼生成分类函数，工作台提供打乱顺序、改写编号的 10 条合成记录，在容器外核对预测并计算宏平均 F1。每种预置变化以及正常记录各两条。此测试不衡量自然语言语义理解或干预效果。
- 自定义实验以输入的任务描述为依据，按需勾选发送研究方案中的问题、假设、方法、指标和对照。程序在内存中生成合成数据，仅接收 1 至 30 项数值指标，需人工复核。没有文件导入、联网下载或自动回填自定义指标。
- AI 任务的首次生成和每次修复分别调用一次百炼。修复时会发送前次源码和错误摘要。修复只针对代码或返回格式错误，预测错误仍计入得分。停止时已发出的请求可能仍计费。
- 项目 01 的 DockerEnv 增加单次 CPU 执行方式，无需常驻 TCP 服务。容器使用非特权用户、只读根目录、64 MiB 临时空间、2 核、1 GiB 内存、64 进程上限，禁用网络与 GPU，不挂载宿主目录。仅在容器中执行生成代码，失败时不回退到本机解释器。
- 记录在项目的 `cpu/<编号>.json`，可在页面展开代码、日志和样本。分类结果经预览确认后写入新版本，并保留同版本的 API 配对结果。原稿、摘要和结论不会被自动改写。
- 回归测试使用 `python -m unittest discover -s tests -t .`。将环境变量 `TEST_CPU_DOCKER` 设为 1 可用精简镜像测试自动修复和超时清理，测试中的模型响应由本地模拟。

### 项目 02 的实验树与消融（阶段三）

在同一个工作台打开「实验中心 → 02 · 实验树与消融」。选择 Docker 镜像、单次容器时限、搜索节点上限（6–32）和样本排列种子。默认上限 16，种子 42。点击「开始搜索与消融」后由项目 01 的 CPU 容器逐项执行。无需模型服务或 CUDA，运行时无需联网。

这里使用项目 02 的轻量 CPU 实现，共用 Journal 的验证指标择优函数和消融项定义。没有启动上游并行训练、模型编程和绘图代理。搜索范围限定为五个可开关的结构化交接检查，基础规则只检查编号缺失和操作匹配。每次扩展验证集宏平均 F1 最高的未扩展节点，依次试加重复计数、角色核对、触发条件、凭据核对、空白归一，跳过已评估的组合。同分取先出现的方案。找到满分、达到预算或耗尽候选时结束。

验证集含 40 条合成记录，另用 60 条记录对照基础规则、入选方案和移除单条规则的方案。额外最多运行 7 次容器。留出样本不用于选择方案，种子只改变样本顺序。两个集合共享构造模板，不代表真实文稿的分布。请检查逐例预测，尤其是同义改写导致的误报。实验记录在项目目录的 `cpu/` 中，按编号保存。点击「回填论文」预览，采纳后生成新版本，保留阶段一和阶段二已采纳结果。

回归测试使用 `python -m unittest discover -s tests -t .`，环境变量 `TEST_CPU_DOCKER=1` 时会额外运行本地容器。
