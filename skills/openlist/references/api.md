# OpenList API 参考（本 skill 用到的部分）

所有请求都带 `Authorization: <token>`；POST/PUT 带 `Content-Type: application/json`。响应统一是
`{code, message, data}`，`code != 200` 即失败（HTTP 状态码有时仍是 200，所以必须看 `code`）。

## 端点

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/me` | 当前用户：`username`/`role`/`base_path`/`permission` |
| POST | `/api/fs/list` | `{path, page, per_page, refresh}` → `{content[], total, write, provider}` || GET | `/api/fs/get?path=` | 单个对象 + `raw_url`；文件不存在返回 500 `object not found` |
| POST | `/api/fs/mkdir` | `{path}` |
| POST | `/api/fs/copy` | `{src_dir, names[], dst_dir, overwrite, skip_existing, merge}` |
| POST | `/api/fs/move` | 同上 |
| POST | `/api/fs/remove` | `{dir, names[]}`，永久删除，不递归 |
| GET | `/api/admin/storage/list` | 所有存储（admin）；`addition` 内含 cookie / refresh_token |
| GET | `/api/task/{kind}/undone` | 未完成任务 |
| GET | `/api/task/{kind}/done` | 已完成（成功/失败/取消都在这里） |
| POST | `/api/task/{kind}/{cancel,retry,delete,info}` | body `{tid}` |
| POST | `/api/task/{kind}/clear_done` | 清掉已结束的任务 |

`kind` 取值：`upload`、`copy`、`move`、`offline_download`、`offline_download_transfer`、`decompress`、`decompress_upload`、`seed_generate`、`seed_save`。

## 分页

`fs/list` 形式上支持 `{page, per_page}` 和 `total`，但它是 **服务端内存切片**，不是远端分页：
驱动永远把整个目录列完（走缓存），再由 `pagination()` 切（`server/handles/fsread.go:215`）。
所以 `per_page` 只压缩响应体积，不会减少网盘请求，也不会让大目录变快。
本 skill 的 `ls` 直接发 `per_page=0`（服务端当成 `MaxInt`，即全部），一次请求拿完整个目录。
如果手动调 API：`per_page < 1` 也等于「全部」，页越界时 `content` 是 `null` 而不是 `[]`。

## 列表顺序

`fs/list` 没有排序参数（只有 `page`/`per_page`），服务端也不排序：顺序完全来自驱动，由存储配置的
`order_by` / `order_direction` 决定（`drivers/*/meta.go`）。`order_by=none` 时驱动不加 `_sort` 参数，
直接返回网盘自己的默认顺序，例如夸克是「保存到网盘时间倒序」。web ui 就是原样渲染这个顺序，
所以想在命令行里复现同一个顺序，就不要在客户端重排。

## 任务对象

```json
{"id":"qGy6uboETNFtmdsvatEIn",
 "name":"copy [/kk](/我的扫描件/其他/x.jpg) to [/local](/temp)",
 "state":2, "status":"uploading", "progress":100.01029362132974,
 "start_time":"...", "end_time":"...", "total_bytes":592661, "error":""}
```

`state` 是 tache 的数字状态码：

| 值 | 含义 | 归属 |
|---|---|---|
| 0 | pending | undone |
| 1 | running | undone |
| 2 | succeeded | done |
| 3 | canceling | undone |
| 4 | canceled | done |
| 5 | errored（会被自动重试） | undone |
| 6 | failing | undone |
| 7 | failed（重试用尽） | done |
| 8 | waiting_retry | undone |
| 9 | before_retry | undone |

`progress` 是百分比浮点，可能到 100.0x；字节进度要自己乘 `total_bytes`。没有速度字段，速度靠两次轮询的字节差分算。

## 拷贝行为

- `src_dir` + `names` 是**父目录 + 名字**，不是完整路径；`names` 不能含 `/`。
- 目标已存在同名对象且没给 `overwrite`/`skip_existing`/`merge` → 403 `file [x] exists`。
- 目录会拆成每个文件一个子任务，`copy` 请求只返回首批任务的 id。
- 跨存储（夸克 → Local）走服务端拉流：取源直链（带 Cookie/Referer/UA）→ seekable stream → 写目标，不落临时文件。
- 同存储且驱动支持原生复制时，可能**同步完成**，响应里没有 `tasks` 只有 `message`。

## 磁盘路径映射

`GET /api/admin/storage/list` 里 Local 驱动的 `addition.root_folder_path` 就是服务器上的真实目录，例如
`/local` → `/var/lib/openlist/local_files`。`/api/fs/get` 不返回这个字段；普通用户也读不到存储列表（403），所以只有 admin token 能回答「这个挂载点在磁盘哪里」。

注意该接口的 `addition` 会带出网盘 cookie、refresh_token，**不要整段打印或贴给用户**，只取需要的字段。

## 下载直链

`raw_url` 由 `/api/fs/get` 返回：代理型存储是 `/p/<path>?sign=<hmac>`，否则是上游直链。
`sign` 是服务端用配置里的 `token` 对 `path:expire` 做 HMAC-SHA256，客户端算不出来，过期（`link_expiration`）后要重新取。
`/d/`、`/p/` 只认 `sign`，不认 `Authorization`，所以「带 token 直接下文件」不存在，必须两步。

## 离线下载（本 skill 未使用）

`POST /api/fs/add_offline_download {urls[], path, tool, delete_policy}`，内置工具只有 `SimpleHttp` 时它只设 `User-Agent`。夸克直链需要 Cookie/Referer，用它会 403——搬夸克文件用 `fs/copy`。
