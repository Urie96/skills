---
name: bookorbit
description: 搜索、查看、下载、编辑和组织用户自建的 BookOrbit 书库（电子书、PDF、有声书、漫画）。用户提到 BookOrbit、自己的书库/服务器、找书、看书里有什么、某本书的详情、下载或上传书籍、封面、阅读进度/阅读状态、个人评分或笔记、书单/合集、标签/类型/作者/系列，或者要批量整理书籍元数据时都应使用本 skill，即使没有直接说 BookOrbit 这个名字。
---

# BookOrbit

BookOrbit 是用户的自建图书馆：电子书、PDF、有声书、漫画，带元数据、标签、书单（collections）、阅读进度和阅读状态，全部通过 REST API 暴露。捆绑的 CLI 直接调用该 API，无需 MCP。

命令都用完整路径执行：

```
<skill-dir>/scripts/bookorbit-cli <command> [options]
```

下面 `bookorbit-cli` 即指该脚本。它只用 Python 3 标准库，自己处理连接配置：直接跑就行。如果 stderr 提示还没配置，那条消息会告诉你怎么用 `setup`（API key）或 `login`（用户名密码）。**不要读、也不要打印配置文件或 token。**

默认输出紧凑 Markdown；加 `--json`（任意位置）输出原始 JSON。出错信息写 stderr 并非零退出。结果可能很多：只总结用户需要的内容，不要把大段结果倒进对话。

## 开始前

1. **确认身份和权限。** 首次或怀疑没配好时先跑 `whoami`，能顺带看到账号权限（下载、上传、编辑元数据等）。不要越权：服务器拒绝写操作（403）时，说明原因让用户处理，不要绕过。
2. **先拿书库 ID。** `libraries` 列出可访问书库的 id、名称、访问级别、书籍数量和文件夹 id（上传 `--folder` 会用到）。
3. **先查词表。** 标签/类型过滤用精确名称，系列和作者用名称匹配。不确定名称时先跑 `tags`、`genres`、`authors`、`series`（按书籍数量排序）。
4. **回答或修改前先读真实数据。** `get <id>` 返回完整元数据、简介、阅读状态、个人笔记和文件列表。不要只凭标题猜测，更不要编造页码、ISBN、出版信息或阅读进度。

## 常见流程

**找书 / 浏览**

```bash
bookorbit-cli search "沙丘" --limit 5
bookorbit-cli books "dune" --library 1 --size 10
bookorbit-cli books --library "Novels" --status reading --sort readProgress --order desc
bookorbit-cli books --tag "科幻" --genre Fiction --format epub --size 20
bookorbit-cli books --unread --series "Foundation" --page 0 --size 25
bookorbit-cli books --filter-json '{"type":"group","join":"AND","rules":[{"type":"rule","field":"pageCount","operator":"gt","value":400}]}'
```

- `search` 是轻量全局搜索，跨书籍、作者、系列，每种最多 10 条，适合快速找 ID。
- `books` 是完整的列表/筛选接口，不传 `--library` 时跨所有可访问书库。`--page` 从 0 开始，`--size` 最大 200。
- 位置参数是全文查询；其余筛选会与服务端 `filter` 规则组合（AND）。
- 常用过滤：`--status`、`--author`、`--tag`、`--genre`、`--collection`、`--series`、`--format`、`--unread`、`--in-progress`、`--finished`。复杂过滤用 `--filter-json`（结构见 `references/api.md`）。
- `--collapse-series` 会把同一系列折叠成一张卡片，`--collapse-linked` 折叠关联版本。

**看一本书的详情和文件**

```bash
bookorbit-cli get 128
bookorbit-cli get 128 --json        # 需要 lockedFields、customMetadata 等原始字段时
```

详情里的 `## Files` 列出文件 id、格式、角色、大小和路径。下载用文件 id：

```bash
bookorbit-cli download 128                       # 默认主文件，写到 /tmp/bookorbit/
bookorbit-cli download 128 --file 457 -o ~/Downloads/book.epub
bookorbit-cli export 128 129 --scope primary -o /tmp/books.zip
bookorbit-cli export 128 --scope all             # 所有格式/音轨，打成一个 zip
bookorbit-cli cover 128 -o /tmp/cover.jpg
bookorbit-cli cover 128 --medium audio --size display
```

- `download` 只下一个文件；有多个内容文件（如有声书分轨）时会提示总文件数，可用 `--file` 选指定文件，或用 `export` 打包整本书。
- 下载类命令需要账号有“下载书籍”权限；服务器返回 403 时如实告诉用户。

**修改元数据**

```bash
bookorbit-cli update 128 --title "Dune" --series-name "Dune Chronicles" --series-index 1
bookorbit-cli update 128 --authors "Frank Herbert" --genres "Science Fiction" --tags "Classic,SF"
bookorbit-cli update 128 --description "" --published-year ""   # 空字符串清除标量字段
bookorbit-cli update 128 --tags ""                              # 空列表清除列表字段
```

- 先 `get` 看当前值。`--authors`、`--genres`、`--tags` 是**整表替换**，不是追加：改一个标签时要把原有其他名称一并带上，避免误删。
- 标量字段传空字符串即清空；`--authors ""` 这类列表传空串即清空整个列表。数字字段必须可解析为整数。
- 元数据被锁定时服务器会拒绝修改；不要擅自解锁，向用户说明。

**阅读状态、进度、评分、笔记**

```bash
bookorbit-cli status 128 --status reading --started 2026-01-10
bookorbit-cli status 128 --status read --finished 2026-02-01
bookorbit-cli status 128 --finished ""          # 清空日期
```

- 合法状态：`unread`, `want_to_read`, `reading`, `on_hold`, `rereading`, `read`, `skimmed`, `abandoned`。
- `--started` / `--finished` 是 `YYYY-MM-DD`，不能是未来日期。

```bash
bookorbit-cli progress 128                      # 查看各文件进度
bookorbit-cli progress 128 --percent 42 --page 120
bookorbit-cli progress 128 --percent 42 --file 457 --cfi "epubcfi(...)"
bookorbit-cli progress 128 --percent 63 --kind narration --seconds 3600
```

- 进度写的是某个文件（默认主文件）。文本位置用 `--cfi`/`--page`，有声书用 `--seconds` 和 `--kind narration`。
- 保存进度可能触发服务器自动推导阅读状态（取决于书库阈值）；要明确状态还是用 `status`。

```bash
bookorbit-cli rate 128 4.5                      # 个人评分：0.5-5，半分粒度
bookorbit-cli rate 128 clear
bookorbit-cli note 128                          # 查看个人笔记
bookorbit-cli note 128 "读完了，结尾很喜欢"
bookorbit-cli note 128 --clear
```

**书单 / 合集**

```bash
bookorbit-cli collections
bookorbit-cli collections --book-ids 128,129    # 这两本书分别在哪些书单里
bookorbit-cli collection 7 --size 20            # 书单 #7 里的书
bookorbit-cli collection-create "2026 待读" --icon BookOpen --description "今年计划"
bookorbit-cli collection-add 7 --books 128,129
bookorbit-cli collection-add 7 --query-json '{"q":"dune"}'
bookorbit-cli collection-remove 7 --books 128
bookorbit-cli collection-delete 7 --yes
```

- 创建书单时 `--icon` 用 Web UI 里的图标名（如 `FolderOpen`、`BookOpen`、`Star`、`Rocket`）或 `custom:<slug>`，默认 `FolderOpen`。
- `--query-json` 是批量选择条件（`q`、`libraryId`、`filter`、`sort`、`collapseLinked`），不是完整 BookQuery；不确定就直接用 `--books` 传明确的 ID。
- 删除书单不可恢复，必须显式加 `--yes`。

**上传**

```bash
bookorbit-cli upload ~/Books/new.epub --library 1
bookorbit-cli upload ~/Books/new.epub --library 1 --folder 3
bookorbit-cli upload ~/Books/extra.pdf --book 128
```

- 四个参数组合：`--library` 上传为新书（可带 `--folder` 文件夹 id），`--book` 给已有书添加文件。文件流式 multipart 上传，不会整文件读进内存。
- 上传成功后立刻返回 `bookId`，元数据提取和封面处理在后台异步进行；稍后用 `get <bookId>` 看结果。
- 需要“上传书籍”权限；服务器有最大上传大小限制（默认 4GB，管理员可改），超限会返回 413/UPLOAD_TOO_LARGE。

**查词表**

```bash
bookorbit-cli tags "科幻" --limit 20
bookorbit-cli genres --limit 30
bookorbit-cli authors "Herbert" --limit 10
bookorbit-cli series "Dune" --limit 10
```

## 汇报与边界

- 回答涉及具体书时带上书名和 `#id`，区分书里写的元数据和你的推断；不要捏造缺失的元数据。
- 写操作完成后总结改了什么（书名/字段/状态/进度/书单变化）。批量操作先小范围验证，不要一次改几十上百本。
- 未明确要求不要修改或上传。CLI 不提供删除书籍的命令：用户要删除书时，让他们在 BookOrbit Web 界面操作。
- 403 通常表示权限、书库访问范围或只读 API key 限制；404 是 ID 不存在或无权访问。读 stderr 的错误信息调整参数或转达用户，不要循环重试同一个失败请求。
- 需要自己拼 curl、查端点、过滤规则结构或状态码时看 `references/api.md`。
