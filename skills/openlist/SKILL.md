---
name: openlist
description: 浏览 OpenList 文件，下载网盘文件到本地（/local），以及复制、移动、删除。当用户提到 OpenList、网盘里的某个文件、夸克/Baidu/PikPak 挂载、要把网盘文件下载下来，或者要整理网盘文件时使用。
---

# OpenList 文件浏览与搬运

一个 CLI 覆盖全部操作：`scripts/openlist.py`（纯标准库，无需安装依赖）。

## 环境

| 变量 | 说明 | 默认 |
|---|---|---|
| `OPENLIST_TOKEN` | API token，必须已在环境里；权限位不足时写操作会 403 | 无（必需） |
| `OPENLIST_URL` | 服务器地址 | `https://openlist.lubui.com:8443` |
| `OPENLIST_LOCAL_ROOT` | copy/move 允许写入的根，防止误往网盘写 | `/local` |

命令都在 skill 目录下跑：

```bash
cd ~/.agents/skills/openlist
python3 scripts/openlist.py doctor     # 每次开始前跑一次，确认 token、挂载和磁盘映射
```

`doctor` 除了校验 token，还会把 `OPENLIST_LOCAL_ROOT` 对应的**服务器磁盘路径**打出来（读 `/api/admin/storage/list` 的 `root_folder_path`）。所以当用户问「/local 里的文件在机器上哪个目录」时，答案就是 `doctor` / `mounts` 输出的那一行，不需要登录机器去看。

## 命令

| 命令 | 用途 |
|---|---|
| `ls PATH [--filter kw] [--refresh] [--sort name\|size\|time] [--dirs-first]` | 浏览目录；一次拉全量，保持服务端顺序（与 web ui 一致） |
| `search KEYWORD [--parent DIR] [--scope 0\|1\|2] [--page N] [--size N]` | 按文件名搜索（服务端 `search_index` 必须开启，且索引已建） |
| `stat PATH` | 单文件详情，含可直接访问的 `raw_url` |
| `mounts` | 所有挂载点、驱动、状态、磁盘根目录（admin） |
| `copy SRC... --to DIR` | 复制；`--watch` 顺带看进度 |
| `move SRC... --to DIR` | 移动；同存储内通常秒完成，不产生任务 |
| `rm PATH... --yes` | 永久删除；不加 `--yes` 只打印将要删的内容 |
| `tasks [--watch] [--quiet]` | 任务列表 / 进度条 |
| `cancel TID` / `retry TID` / `clear-done` | 任务控制 |

`copy`/`move` 的开关：`--skip-existing`（保留旧文件）、`--overwrite`（覆盖）、`--merge`（目录合并）、`--mkdir`（目标目录不存在时创建）、`--dry-run`、`--allow-any-dst`（写入 `/local` 之外，慎用）。加 `--json` 得到结构化输出。

## 三个典型流程

**看东西**

```bash
python3 scripts/openlist.py ls /kk/电影 --filter 4k
python3 scripts/openlist.py stat "/kk/电影/xxx.mkv"
```

**搬东西到本地**

```bash
python3 scripts/openlist.py copy "/kk/我的扫描件/其他" --to /local/下载 --mkdir --watch
```

大文件或整个目录用 `--watch` 会一直阻塞到传完；如果用户只是想「先排上队，我一会儿看」，就不加 `--watch`，只把任务 id 报回来。目录会拆成每个文件一个子任务，`tasks` 里出现多条是正常的。

**查进度**

```bash
python3 scripts/openlist.py tasks              # 快照
python3 scripts/openlist.py tasks --watch      # 跟到全部结束
```

进度条长这样，含速度、ETA、当前阶段：

```
copy  [############--------]  61.4%  1.2GB/1.9GB  38.4MB/s  eta 18s  uploading  copy [/kk](/电影/a.mkv) to [/local](/下载)
```

`--watch` 退出码：全部成功 0，有失败/取消 1，超时 1。成功后会打印每个任务的终态、总字节数和耗时。

## 汇报时带上这些

- 源和目标的完整路径（`/kk/...` → `/local/...`）
- 任务 id，以及终态（`succeeded` / `failed` 及 error）
- 实际传输大小和耗时
- 失败时：如果是夸克，先 `retry` 一次（服务端会重新取直链，直链几分钟过期很常见），仍失败再报给用户

## 坑

- **列表顺序就是服务端顺序，别在客户端重排**：`/api/fs/list` 只接受 `page`/`per_page`，没有排序参数，顺序由存储配置的 `order_by`/`order_direction` 决定——`mounts` 的 ORDER 列显示它，`driver default` 表示用网盘自己的顺序（夸克下是「保存到网盘的时间倒序」，所以最新保存的排最前）。`ls` 默认原样输出，要按名字/大小/时间排才显式加 `--sort`，要目录置顶加 `--dirs-first`。用户说「跟 web ui 对不上」时，先怀疑是不是自己重排了。
- **同名文件默认 403 `file exists`**：脚本会提示二选一，别猜用户想覆盖还是保留。
- **任务只在内存里**：OpenList 重启后 `tasks` 清空，跑一半的传输也不会续，要重新发起。`tasks` 突然变空不一定是脚本问题。
- **`progress` 会到 100.01**：服务端浮点累加的正常现象，不是异常。
- **删除不可恢复**：`rm --yes` 直接调 `fs/remove`，没有回收站（部分网盘驱动内部有，但不要指望）。目录必须先删空再删目录，脚本不会递归。
- **写 `/local` 之外要显式放行**：默认护栏会拦下，这是有意的——往夸克这类网盘写既慢又可能触发风控。
- **网盘限速与风控**：夸克非会员很慢，大文件偶发断流；一次别塞太多并发大文件。
- **token 只在环境变量里**：不要 `echo $OPENLIST_TOKEN`，也不要写进命令历史或输出。

需要手搓 curl、查端点细节或状态码映射时看 `references/api.md`。
