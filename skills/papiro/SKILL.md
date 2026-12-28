---
name: papiro
description: 在用户的 Papiro 文档归档中搜索、阅读、查看、上传和整理文档（扫描邮件、发票、收据、合同、医疗报告、证明、说明书、纸质材料照片）。只要用户提到 Papiro，想查找或查看某个文档、收据、发票、合同、报告或扫描件，想知道某份材料写了什么，想附上文档图片，或者要把资料上传、打标签、重命名、总结、归档到文档库时都应使用本 skill，即使没有明确指出 Papiro。
---

# Papiro

Papiro 是用户的文档归档：OCR 文本、元数据（往来方、文档类型、标签、文件夹、日期、摘要、备注）、页面图片和原始文件，全部通过 REST API 提供。捆绑的 CLI 直接调用该 API，因此不依赖 MCP。

命令都用完整路径执行：

```
<skill-dir>/scripts/papiro-cli <command> [options]
```

下面的 `papiro-cli` 即指这个可执行脚本。CLI 自己处理连接配置：直接跑就行。如果某条命令在 stderr 提示尚未配置，这条消息会说明怎么用 `setup` 命令。**不要读取或打印配置文件和 token 文件。**

脚本只使用 Python 3 标准库。默认向 stdout 输出紧凑的 Markdown（在任意位置加 `--json` 可得到原始 JSON），错误信息以人类可读形式写到 stderr（非零退出）。对输出做总结；如果简短回答就够了，不要把大量结果直接倒进对话。有些连接是只读的，或只能访问特定文件夹；服务器会用 403 拒绝写操作，不要试图绕过。

## 如何与归档配合

1. **先了解现有词表。** 调用 `metadata` 查看标签、往来方、文档类型、文件夹及其数量；探索目录树时用 `browse`。按不存在的名称搜索会失败并列出有效名称，所以先查一下可以少走弯路。
2. **先搜索再回答。** `search` 会匹配标题、OCR 内容以及标签、往来方、文档类型和文件夹名称，支持按标签、往来方、文档类型、文件夹（含子文件夹）、日期范围和收件箱过滤。省略查询词时按日期列出文档。搜索结果为文本命中时，会带一行 Match 摘要片段。
3. **读实际文档。** `get <id>` 返回元数据、摘要、备注和完整 OCR 文本。回答要基于文本和元数据，不能只看标题。
4. **文本不够时查看页面。** OCR 会漏掉版面、手写、印章、签名、表格、复选框和照片。用 `page <id> <page>` 把某一页渲染成磁盘上的 JPEG，再用你的图片查看工具读取该图片路径。要获取整个文件，用 `file <id>`（`--variant archive` 返回带 OCR 文本层的 PDF，`--variant original` 返回上传的原始文件）。
5. **只在被要求时写入。** `upload` 通过 multipart 添加本地文件（不要用 JSON + base64）。`update` 修改元数据或追加备注。`create-folder` 创建嵌套文件夹路径。没有删除命令：如果用户想移入回收站或永久删除文档，让他们在 Papiro 的 Web 界面操作。
6. **清晰汇报。** 提到用到的文档 ID 和标题，并区分文档本身写的内容和你的推断。不要编造数字、日期、名称或合计。

## 命令

```
papiro-cli status
papiro-cli metadata
papiro-cli search [QUERY] [--tags A,B] [--correspondent NAME] [--document-type NAME]
                   [--folder PATH] [--from YYYY-MM-DD] [--to YYYY-MM-DD]
                   [--inbox] [--trash] [--sort relevance|created|added|modified|title]
                   [--order asc|desc] [--limit 20] [--offset 0]
papiro-cli browse [FOLDER] [--limit 50] [--offset 0]
papiro-cli get ID
papiro-cli file ID [--variant original|archive] [-o PATH]
papiro-cli page ID [PAGE] [-o PATH]
papiro-cli create-folder PATH
papiro-cli upload FILE... [--title TEXT] [--date YYYY-MM-DD]
                   [--correspondent NAME] [--document-type NAME]
                   [--folder PATH] [--tags A,B] [--private] [--no-wait]
papiro-cli update ID [--title TEXT] [--date YYYY-MM-DD]
                   [--correspondent NAME] [--document-type NAME]
                   [--folder PATH] [--add-tags A,B] [--remove-tags A,B]
                   [--summary TEXT] [--note TEXT] [--private|--public]
```

### 搜索与浏览

- `search` 接受人类可读的名称作为标签、往来方、文档类型和文件夹；CLI 会把它们转换成 API 需要的 ID。
- `browse` 在顶层列出可见的根文件夹和未归档文档。传入文件夹时列出它的直接子文件夹和文件夹内直接包含的文档；有更多文档时底部会有提示。
- `--inbox` 只显示仍带收件箱标签（尚未归档）的文档；`--trash` 在回收站里搜索。
- 日期格式为 `YYYY-MM-DD`。查询词中的 `"带引号的短语"` 表示精确短语匹配。

### 阅读与下载

- `get` 输出包含元数据、摘要、备注、自定义字段和完整 OCR 文本。
- `file` 和 `page` 会把字节写到磁盘，并打印绝对路径、MIME 类型和大小。默认输出目录是 `/tmp/papiro/`；用 `-o` 指定路径。对于只有一页图片、没有归档 PDF 的文档，`page` 会回退到原始文件。
- 对扫描版 PDF 和照片，优先用 `page`（1400 px JPEG）做视觉查看；长文档先读 `get` 的文本，只渲染需要的页面。

### 上传

```
<skill-dir>/scripts/papiro-cli upload ~/Inbox/receipt.pdf \
  --folder "Home/Receipts" --tags "2026,Utilities" \
  --correspondent "Power Company" --document-type "Invoice"
```

- 上传使用 `multipart/form-data` 并从磁盘流式传输，因此 Papiro 接受任意大小的文件，不需要 base64 或消耗 token。
- 默认情况下命令会等待 OCR/处理完成，返回任务结果和规范化后的文档。任务状态为 `duplicate` 表示相同文件（SHA-256）已存在，并会指向已有文档；汇报这一点，不要重复上传。
- 标签、往来方、文档类型和文件夹不存在时会自动创建。受文件夹限制的 token 只能上传到允许的文件夹；未指定文件夹时服务器会选择第一个允许的文件夹，指定范围外的文件夹则会被拒绝。
- 只能上传本地文件；除非用户明确要求，不要把远程 URL 抓下来再上传。
- 多文件上传时不能指定 `--title`（标题默认使用文件名）。

### 编辑与归档

- `update` 只修改传入的字段。传入空字符串可清除往来方、文档类型、文件夹或摘要（`--folder ""`、`--correspondent ""`、`--summary ""`）。
- `--add-tags` 会自动创建不存在的标签；`--remove-tags` 会忽略不存在的名称。要标记文档为已归档，移除它的收件箱标签（通过 `metadata` 查看带 `(inbox)` 标记的标签）。
- `--note TEXT` 追加一条备注（不会替换已有备注）。
- `--private`/`--public` 只对文档所有者或管理员有效。
- `create-folder` 会创建所有缺失的路径层级，并且是幂等的。
- 做聚焦的修改。归档或重命名时，如果归档里已有合适的词表就沿用它们，并总结你应用的每一项变更。

## 常见任务

**回答关于某份材料的问题**

```
papiro-cli metadata
papiro-cli search "electricity bill" --correspondent "Power Company" --limit 5
papiro-cli get 42
```

**查看扫描件或表格**

```
papiro-cli get 42                       # 完整 OCR 文本
papiro-cli page 42 2                   # 返回一张 JPEG 的路径
```

**归档一份收件箱文档**

```
papiro-cli metadata                                    # 查找收件箱标签、文件夹路径、文档类型
papiro-cli get 42                                      # 阅读文本/摘要以选择元数据
papiro-cli update 42 --folder "Home/Utilities" --document-type "Invoice" \
  --add-tags "2026,Paid" --remove-tags "Inbox" --summary "…" --note "Filed from inbox"
```

**上传并分类一份新文档**

```
papiro-cli upload ~/Downloads/invoice.pdf --folder "Home/Receipts" \
  --correspondent "Power Company" --document-type "Invoice" --tags "2026,Utilities"
```

如果命令失败，先读 stderr 信息：未知名称会列出有效选项；权限或配置错误会说明用户需要做什么。修正参数或把信息转达给用户，不要反复用同样的参数重试。
