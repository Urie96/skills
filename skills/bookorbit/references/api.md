# BookOrbit API 参考（本 skill 用到的部分）

所有接口都在 `/api/v1` 下，响应为普通 JSON（没有 `{code,data}` 包装）。错误响应由全局异常过滤器统一输出：

```json
{"statusCode": 403, "message": "Missing permission: library_download", "errorCode": "API_KEY_READ_ONLY", "path": "/api/v1/...", "requestId": "..."}
```

`message` 有时是字符串数组（DTO 校验失败）。`errorCode` 是稳定错误码，`errorMeta` 带参数。

## 认证

两种凭据：

1. **API key（推荐）**：在 BookOrbit 的 Settings > You > API keys 创建（需要 `api_keys` 权限）；管理员可在 Settings > Users 给他人签发。key 以 `bok_` 开头，只显示一次，服务端只存 hash。默认 90 天过期，创建可选 30/90/365 天或永不过期（管理员可设最大期限上限），最多 25 个活跃 key，可随时撤销。请求头二选一：
   - `X-Api-Key: <key>`
   - `Authorization: Bearer <key>`
   同时带两个不一致的凭据会 401。query string 里的 key 被忽略。只读 key 只能调用 GET/HEAD/OPTIONS 以及标注 `@KeyReadSafe()` 的只读 POST（如 `/books/query`、`/libraries/:id/books`、`/collections/:id/books/query`），否则 403 `API_KEY_READ_ONLY`。标注 `@InteractiveOnly()` 的路由（登录、改密码、创建/管理 API key、会话管理、修改用户权限、`/jobs` 列表等）拒绝所有 API key，返回 403 `API_KEY_ROUTE_FORBIDDEN`。key 能力实时受 owner 权限限制；owner 被停用、删除或失去 `api_keys` 权限时 key 失效。
2. **会话（用户名密码）**：`POST /auth/login`，body `{username, password, clientKind: "native", deviceLabel}`。`native` 时响应返回 `accessToken`（HS256 JWT，默认 15 分钟）、`accessTokenExpiresAt`、`refreshToken`（32 字节 hex）和 `user`。刷新：`POST /auth/refresh`，body `{refreshToken}`，返回新的 access token 和 refresh token（轮换并带宽限链）。`POST /auth/logout` body `{refreshToken}` 撤销会话。刷新令牌过期时间由 `JWT_REFRESH_EXPIRES_IN` 决定。

CLI 的 `login` 使用 native 会话并自动刷新；`setup` 保存 API key，两者都会写入 `~/.config/bookorbit-cli/config.json`（权限 600），可用 `BOOKORBIT_CONFIG` 改路径。环境变量优先：`BOOKORBIT_URL`、`BOOKORBIT_API_KEY`、`BOOKORBIT_API_KEY_FILE`。

## 端点（CLI 用到的）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/auth/me` | 当前用户、权限、认证方式 |
| POST | `/auth/login` / `/auth/refresh` / `/auth/logout` | 会话登录/刷新/登出 |
| GET | `/libraries` | 可访问书库列表（含 accessLevel、folders、bookCount） |
| POST | `/libraries/:id/books` | 在指定书库内查询图书，body 为 BookQuery |
| POST | `/books/query` | 跨可访问书库查询图书，body 为 BookQuery |
| GET | `/search?q=&limit=&libraryId=` | 全局搜索，返回 `{query, books:{items,total}, authors:{...}, series:{...}}`；`q` 长度 2-200，`limit` 1-10 |
| GET | `/books/:id` | 书籍详情（含 files、collections、readStatus、personalNote、audioMetadata 等） |
| GET | `/books/files/:fileId/download` | 下载单个文件（需要 `library_download`） |
| GET | `/books/export/download?bookIds=1,2&scope=primary\|all\|audio` | 多本书打成 zip |
| GET | `/books/:id/cover?medium=ebook\|audio&size=display` | 封面图（桌面/音频封面） |
| PATCH | `/books/:id/metadata` | 修改元数据（需要 `library_edit_metadata`） |
| PATCH | `/books/:id/status` | 设置阅读状态/开始/完成日期 |
| GET | `/reading-progress?bookId=` 或 `?fileId=` | 查看进度，返回 `{items: ReadingProgressEntry[]}` |
| PUT | `/reading-progress` | 批量保存进度，body `{writes:[...]}` |
| PATCH | `/books/:id/personal-rating` | 设置个人评分，body `{rating: 0.5..5 \| null}` |
| GET | `/books/:id/personal-note` | 返回 `{personalNote}` |
| PATCH | `/books/:id/personal-note` | body `{note: string \| null}`；返回完整 BookDetail |
| GET | `/collections?bookIds=1,2` | 列出书单；带 `bookIds` 时返回这些书的书单归属 |
| POST | `/collections` | 创建书单，body `{name, icon, description?, isPublic?, coverAspectRatio?, syncToKobo?}`；`icon` 必填 |
| GET | `/collections/:id` | 书单详情 |
| GET | `/collections/:id/books?page=&size=&q=` | 书单里的书（BooksPage）；`size` 1-100 |
| POST / DELETE | `/collections/:id/books` | 添加/移除图书，body 为 BulkSelection（`{bookIds}` 或 `{query}`） |
| DELETE | `/collections/:id` | 删除书单（204） |
| POST | `/libraries/:id/upload?folderId=` | multipart 上传新书，字段名 `file`；返回 `{bookId, filename, format, sizeBytes}` |
| POST | `/books/:id/files` | multipart 给已有书加文件，字段名 `file` |
| GET | `/tags` `/genres` `/authors` `/series` | 词表列表，支持 `q`、`page`、`size`、`sort`、`order` |

## BookQuery（`/books/query` 与 `/libraries/:id/books`）

```json
{
  "q": "optional text",
  "filter": {"type": "group", "join": "AND", "rules": [ ... ]},
  "sort": [{"field": "title", "dir": "asc"}],
  "pagination": {"page": 0, "size": 25},
  "collapseSeries": false,
  "collapseLinked": false
}
```

- `pagination.page >= 0`，`size` 1-200；`page * size` 不能超过服务器上限（`MAX_BOOK_QUERY_OFFSET_ROWS`）。
- `sort` 最多 5 项；常用字段：`relevance`、`title`、`author`、`series`、`seriesIndex`、`addedAt`、`updatedAt`、`publishedDate`、`publishedYear`、`pageCount`、`rating`、`readProgress`、`readStatus`、`lastReadAt`、`startedAt`、`finishedAt`、`format`、`fileSize`、`publisher`、`language`、`metadataScore`、`random`。`collectionOrder` 只能在书单查询里用。
- 过滤规则是递归 group（最多 5 层）和 rule：

```json
{"type":"rule","field":"readStatus","operator":"includesAny","value":["reading","on_hold"]}
{"type":"rule","field":"author","operator":"includesAny","value":["Frank Herbert"]}
{"type":"rule","field":"tag","operator":"includesAny","value":["科幻"]}
{"type":"rule","field":"series","operator":"contains","value":"Dune"}
{"type":"rule","field":"format","operator":"includesAny","value":["epub","pdf"]}
{"type":"rule","field":"collection","operator":"includesAny","value":["2026 待读"]}
{"type":"rule","field":"readProgress","operator":"isUnread"}
{"type":"rule","field":"pageCount","operator":"gt","value":400}
{"type":"rule","field":"publishedDate","operator":"after","value":"2020-01-01"}
```

常用字段与运算符：
- 文本：`title`、`publisher`、`series`、`description` 等：`contains`, `notContains`, `startsWith`, `endsWith`, `eq`, `notEq`, `isEmpty`, `isNotEmpty`。
- 集合（值为名称数组）：`author`, `narrator`, `genre`, `tag`, `collection`, `format`, `library`：`includesAny`, `includesAll`（部分字段）, `excludesAll`, `isEmpty`, `isNotEmpty`。
- 阅读：`readStatus`（`includesAny`/`excludesAll`，值来自那 8 个状态）；`readProgress`（`isUnread`/`isInProgress`/`isFinished`）；`startedAt`/`finishedAt`/`addedAt`（`before`/`after`/`between`/`withinLast`/`moreThanAgo`）。
- 数字：`pageCount`, `publishedYear`, `seriesIndex`, `rating`, `metadataScore`：`eq`, `notEq`, `gt`, `gte`, `lt`, `lte`, `between`。
- 布尔/状态：`cover`, `audioCover`, `lockStatus`, `fileAvailability`, `seriesStatus`（`isMissing`/`isPresent`、`isLocked`/`isUnlocked` 等）。
- 精确字段清单以服务器校验为准，未知字段/运算符会 400。

`BooksPage` 返回 `{items: BookCard[], total, page, size}`。`BookCard.id` 是书籍 id，`files` 里有文件 id/format/role/sizeBytes，`readStatus` 为 null 时表示未读。`BookDetail.files[].id` 用于下载接口。

## 阅读状态和进度

- `READ_STATUSES`：`unread`, `want_to_read`, `reading`, `on_hold`, `rereading`, `read`, `skimmed`, `abandoned`。
- `PATCH /books/:id/status` body 至少包含 `status` / `startedAt` / `finishedAt` 之一；日期是 `YYYY-MM-DD` 或 ISO，不能是未来；传 `null` 清空；返回 `{status, source, startedAt, finishedAt, updatedAt}`。
- 进度条是按文件存储的：
  - `GET /reading-progress?bookId=ID` 返回 `{items: [{fileId, percentage, updatedAt, text:{cfi,page,updatedAt}, narration:{seconds,fragment,sectionIndex,percentage,updatedAt}, kobo:{...}, koreader}]}`。
  - `PUT /reading-progress` body：`{"writes":[{"fileId": 457, "percentage": 42, "kind": "text"|"narration", "text":{"cfi":"...","page":120}, "narration":{"seconds":3600}, "editedAt":"ISO"}]}`；最多 25 条，每个文件一次。返回 `{results:[{fileId, status:"saved"|"superseded", progress:{...}}]}`。
  - `DELETE /reading-progress/:fileId` 清除某文件进度。

## 元数据更新（`PATCH /books/:id/metadata`）

可写字段（省略的字段保持不变，null/空串清空）：`title`, `subtitle`, `description`, `publisher`, `publishedDate`（`YYYY-MM-DD`）, `publishedYear`, `originalPublishedYear`, `editionName`, `language`, `pageCount`, `seriesName`, `seriesIndex`（字符串，支持小数/区间）, `isbn10`, `isbn13`, `authors`（字符串数组，整体替换）, `genres`（整体替换）, `tags`（整体替换），以及更复杂的 `seriesMemberships`、`customMetadata`、`audioMetadata`、`comicMetadata`、provider ids 等。

- 传 `publishedDate` 会同时推导 `publishedYear`；只传 `publishedYear` 会清空已有 `publishedDate`。
- `authors`/`genres`/`tags` 是替换语义；改名/加标签前先 `GET /books/:id` 拿到当前列表再合并。
- 被锁定的字段（`lockedFields`）不能通过该接口修改，会返回 400；解锁请走 Web UI 或专用接口。
- 更新默认异步写回文件；`?syncFileWrite=true` 同步写回（需要书库开启写回且账号有权限）。

## 书单与批量选择

`POST /collections` 的 `icon` 必填：Lucide 图标名（如 `FolderOpen`, `BookOpen`, `Star`, `Headphones`, `Rocket`）或 `custom:<slug>`。

`POST/DELETE /collections/:id/books` 的 body 是 `BulkSelectionDto`：

```json
{"bookIds": [128, 129]}
```

或按查询批量选择（注意这里不是 BookQuery，没有 pagination）：

```json
{"query": {"q": "dune", "libraryId": 1, "filter": {...}, "sort": [{"field": "title", "dir": "asc"}], "collapseLinked": false}}
```

返回更新后的 Collection（含 `bookCount`）。`DELETE /collections/:id` 返回 204。

## 上传

- `POST /libraries/:id/upload?folderId=<id>`：`multipart/form-data`，字段名 `file`，返回 `{bookId, filename, format, sizeBytes}`。`folderId` 必须在书库内。文件必须是书库 `allowedFormats` 支持的格式之一（epub、kepub、pdf、djvu、mobi、azw、azw3、cbz、cbr、cb7、fb2、m4b、m4a、mp3、opus、ogg、flac）。服务器保存后会异步抽取元数据/封面；需要等待时轮询 `GET /books/:bookId`。
- `POST /books/:id/files`：同上 multipart，把文件加到已有书（如给电子书补有声书），返回 `{id: fileId, format, role, sizeBytes, absolutePath, bookStatus, ...}`。
- 大文件（> 服务器 `maxUploadSizeMb`，默认 4096 MB）会失败；也可用分块会话接口 `POST /uploads` + `POST /uploads/:id/chunks`（`Upload-Offset` 头，multipart 字段 `chunk`）+ `POST /uploads/:id/complete`，CLI 未封装。
- 需要 `library_upload` 权限；用 API key 时还要求 key 有写权限。目的地文件已存在会 409（`UPLOAD_DESTINATION_CONFLICT`）。

## 权限与常见错误码

- 权限名常见值：`library_download`（下载书籍）、`library_upload`（上传）、`library_edit_metadata`（编辑元数据）、`library_delete_books`（删除）、`manage_libraries`、`manage_users`、`api_keys` 等。superuser 拥有全部权限；角色权限可在服务端按用户配置。
- 书库级访问级别：`viewer` < `editor`；跨用户访问返回 403/404。所有数据按用户隔离。
- API key 相关错误码：`API_KEYS_DISABLED`（全局关闭）、`API_KEY_READ_ONLY`（只读 key 做写操作）、`API_KEY_ROUTE_FORBIDDEN`（key 不能访问的交互式路由）、`API_KEY_LIMIT_REACHED`（超过 25 个活跃 key）、`API_KEY_SCOPE_EXCEEDS_OWNER`、`API_KEY_EXPIRY_EXCEEDS_CAP`、`API_KEY_ADMIN_WITH_LIBRARIES`、`API_KEY_OWNER_NOT_PERMITTED`。
- 上传错误码：`UPLOAD_TOO_LARGE`、`UPLOAD_EMPTY`、`UPLOAD_FORMAT_UNSUPPORTED`、`UPLOAD_FORMAT_NOT_ALLOWED`、`UPLOAD_CONTENT_INVALID`、`UPLOAD_DUPLICATE`、`UPLOAD_DESTINATION_CONFLICT`。
- 401 = 凭据无效/过期/被撤销；403 = 权限或书库范围不足；404 = 不存在或不可见；400 = DTO 校验失败（看 `message`）。

## 手动 curl 示例

```bash
curl -H "X-Api-Key: $BOOKORBIT_API_KEY" "$BOOKORBIT_URL/api/v1/auth/me"

curl -H "X-Api-Key: $BOOKORBIT_API_KEY" -H "Content-Type: application/json" \
  -X POST "$BOOKORBIT_URL/api/v1/books/query" \
  -d '{"q":"dune","sort":[{"field":"relevance","dir":"desc"}],"pagination":{"page":0,"size":10}}'
```
