---
name: papiro
description: Search, read, look at, upload and file documents in the user's Papiro document archive (scanned mail, invoices, receipts, contracts, medical reports, certificates, manuals, photos of paperwork). Use this skill whenever the user mentions Papiro, asks to find or look up a document, receipt, invoice, contract, report or scan, wants to know what a paper says, wants to attach an image of a document, or asks to upload, tag, rename, summarize or file papers in their archive — even if they do not say the word Papiro explicitly.
---

# Papiro

Papiro is the user's document archive: OCR'd text, metadata (correspondent, document type, tags, folders, dates, summaries, notes), page images and original files, all behind a REST API. The bundled CLI talks to that API directly, so it works without MCP.

Run commands with:

```
<skill-dir>/scripts/papiro-cli <command> [options]
```

`papiro-cli` below refers to that executable (call it by its full path). The CLI handles connection settings itself: just run it. If a command reports on stderr that it is not configured, that message shows how to use the `setup` command. Do not read or print the config or token files.

The script uses only the Python 3 standard library. It prints compact Markdown to stdout by default (add `--json` anywhere for raw JSON when you need exact fields), and human-readable errors to stderr (non-zero exit). Summarize outputs; do not dump huge results into the conversation when a short answer is enough. Some connections are read-only or limited to certain folders; the server rejects writes with 403, so do not try to work around it.

## How to work with the archive

1. **Learn the vocabulary first.** Call `metadata` (tags, correspondents, document types, folders with counts), or `browse` when exploring the folder tree. Searching by a name that does not exist fails with the list of valid names, so checking first avoids wasted calls.
2. **Search before answering.** `search` matches title, OCR content, and the names of tags, correspondents, document types and folders, with filters for tags, correspondent, document type, folder (including subfolders), date range and inbox. Omit the query to list documents by date. Search results include a Match line with highlighted snippets when the match is in the text.
3. **Read the actual document.** `get <id>` returns metadata, summary, notes and the full OCR text. Base answers on the text and metadata, not on the title alone.
4. **Look at the page when text is not enough.** OCR misses layout, handwriting, stamps, signatures, tables, checkboxes and photos. Use `page <id> <page>` to render a page as JPEG on disk, then inspect that image path with your image-reading tool. For the whole file, use `file <id>` (`--variant archive` gives the PDF with the OCR text layer, `--variant original` the uploaded file).
5. **Write only when asked.** `upload` adds local files via multipart (never base64 through JSON). `update` edits metadata or appends a note. `create-folder` creates nested folder paths. There is no delete command: if the user wants a document trashed or permanently deleted, tell them to do it in Papiro's web interface.
6. **Report back clearly.** Mention document IDs and titles used, and distinguish what the document says from your inference. Never invent numbers, dates, names or totals.

## Commands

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

### Search and browse

- `search` accepts human names for tags, correspondent, document type and folder; the CLI translates them to the IDs the API expects.
- `browse` on the top level lists the visible root folders and unfiled documents. Passing a folder lists its direct subfolders and documents directly inside it; a footer note says when more documents are available.
- `--inbox` restricts to documents still carrying an inbox tag (not yet filed); `--trash` searches the trash instead.
- Dates are `YYYY-MM-DD`. Use `"quoted phrases"` in the query for exact phrases.

### Reading and downloading

- `get` output includes metadata, summary, notes, custom fields and the full OCR text.
- `file` and `page` write bytes to disk and print the absolute path, MIME type and size. Default output directory is `/tmp/papiro/`; use `-o` to choose a path. `page` falls back to the original file for single-page images without an archive PDF.
- For scanned PDFs and photos, prefer `page` (1400 px JPEG) for visual inspection; for long documents read `get` text first and only render specific pages.

### Uploading

```
<skill-dir>/scripts/papiro-cli upload ~/Inbox/receipt.pdf \
  --folder "Home/Receipts" --tags "2026,Utilities" \
  --correspondent "Power Company" --document-type "Invoice"
```

- Uploads use `multipart/form-data` and stream from disk, so any file size Papiro accepts works without base64 or token cost.
- By default the command waits for OCR/processing and returns jobs plus the resulting normalized documents. A job status of `duplicate` means the same file (SHA-256) already exists and points at the existing document; report that instead of uploading again.
- Tags, correspondent, document type and folder are created if missing. A folder-limited token can only upload into its allowed folders; the server picks the first allowed folder if none is given or rejects an out-of-scope folder.
- Only local files can be uploaded; do not fetch remote URLs and re-upload them unless the user asks.
- With multiple files `--title` is not allowed (titles default to file names).

### Editing and filing

- `update` changes only the fields you pass. Passing an empty string clears correspondent, document type, folder or summary (`--folder ""`, `--correspondent ""`, `--summary ""`).
- `--add-tags` creates missing tags; `--remove-tags` ignores unknown names. To mark a document as filed, remove its inbox tag (find it via `metadata`: tags marked `(inbox)`).
- `--note TEXT` appends a note (does not replace existing notes).
- `--private`/`--public` only work for the document's owner or an administrator.
- `create-folder` creates every missing path segment and is idempotent.
- Make focused edits. When filing or retitling, use vocabulary already in the archive when it fits, and summarize every change you applied.

## Common tasks

**Answer a question about paperwork**

```
papiro-cli metadata
papiro-cli search "electricity bill" --correspondent "Power Company" --limit 5
papiro-cli get 42
```

**Inspect a scan or table**

```
papiro-cli get 42                       # full OCR text
papiro-cli page 42 2                   # returns a path to a JPEG
```

**File an inbox document**

```
papiro-cli metadata                                    # find inbox tag, folder paths, types
papiro-cli get 42                                      # read text/summary to choose metadata
papiro-cli update 42 --folder "Home/Utilities" --document-type "Invoice" \
  --add-tags "2026,Paid" --remove-tags "Inbox" --summary "…" --note "Filed from inbox"
```

**Upload and categorize a new document**

```
papiro-cli upload ~/Downloads/invoice.pdf --folder "Home/Receipts" \
  --correspondent "Power Company" --document-type "Invoice" --tags "2026,Utilities"
```

If a command fails, read the stderr message: unknown names list valid options; permission or configuration errors say what the user needs to do. Fix the arguments or relay the message to the user; do not loop retrying the same call.
