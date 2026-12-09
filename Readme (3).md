# Experimental_CMS

Local-first static site generator and Flask administration console backed by **BEJSON 104** and **MFDB v1.31** (Multi-File Database). Designed for deterministic, zero-SQL content management, incremental static site compilation, and isolated standalone web app hosting.

- **Version**: `3.11.0` (`Package_Version: 36`)
- **Library Baseline**: `libraries_104` `v5.7.3` (`Package_Version: 26`, Release 300)
- **Runtime**: Python 3.10+, Flask 3.0+, Jinja2 3.1+, Werkzeug 3.0+, BeautifulSoup4 4.12+
- **Author**: Elton Boehnen
- **License**: PolyForm Noncommercial License 1.0.0

## 1. Architecture Overview

Experimental_CMS splits runtime administration from public delivery so production sites ship as pure static files with zero server-side attack surface:

1. **Admin Plane (`EXPCMS.py`)**: A hardened Flask application exposing CRUD views, media management, HTML import, standalone app ingestion, backup/restore, build triggering, and a loopback static preview server. Exposes `create_app()` for WSGI deployment (Gunicorn or Waitress).
2. **Persistence Plane (`Lib_PY/ExpCMS` + `Lib_PY/Core`)**: All structured state is stored in columnar BEJSON 104 entity tables organized into two MFDB v1.31 databases (`db_content` and `db_global`) under `Data/workspace/`, paired with portable `.mfdb.zip` master archives under `Data/`. Mutations are serialized through thread-safe single write-owner modules (`PageOwningWriter`, `CategoryOwningWriter`, `AuthorOwningWriter`, `MediaOwningWriter`) and `MFDB_CMS_Manager` using atomic file replacement.
3. **Compilation Plane (`EXPCMS_Builder.py`)**: An Incremental Static Regeneration (ISR) compiler that preloads all MFDB entities once per build, renders Jinja2 skeletons and body components in parallel (`ThreadPoolExecutor` guarded by `threading.Lock`), writes output files only on SHA-256 content diff (`_write_if_changed()`), prunes orphaned `.html` files (`_prune_stale_html()`), copies media/apps/CSS, and emits a streaming XML-escaped `sitemap.xml`.
4. **Presentation Plane (`templates/`, `HTML_Skeletons/`, `Components/`)**: Admin templates use `templates/admin_base.html` and `templates/_admin_sidebar.html` (zero inline HTML in Python view code). Exported sites compile against `HTML_Skeletons/` and `Components/body/` card layouts.

## 2. Directory Layout

```text
Experimental_CMS/
├── EXPCMS.py                     # Flask admin console, WSGI factory create_app(), security middleware
├── EXPCMS_Builder.py             # Parallel ISR static site generator and sitemap compiler
├── requirements.txt              # Python package dependencies
├── bejson_project.json           # BEJSON 104a root package tracker (Version, Package_Version, UUID)
├── Data/
│   ├── schema_registry.104a.bejson   # Canonical POL-002 entity schema & write-owner registry
│   ├── content_master.mfdb.zip       # Packed archive of workspace/db_content
│   ├── global_master.mfdb.zip        # Packed archive of workspace/db_global
│   ├── assets/                       # Uploaded media binaries (confined via bejson_safe_join)
│   ├── apps/                         # Extracted standalone HTML/JS app packages
│   ├── backups/                      # Full timestamped ZIP snapshots
│   └── workspace/
│       ├── db_content/               # Mounted content MFDB (4 BEJSON 104 entities + manifest)
│       └── db_global/                # Mounted global MFDB (7 BEJSON 104 entities + manifest)
├── Lib_PY/
│   ├── Core/                     # 26 BEJSON 104 / MFDB core, path-guard, and validation modules
│   ├── ExpCMS/                   # 9 CMS manager, owning writers, chunker, HTML, and widget modules
│   └── HTML/                     # 31 BECSS / HTML3 utility modules synced with libraries_104
├── HTML_Skeletons/               # Global_Skeleton.html, Category_Feed_Skeleton.html, Article_Skeleton.html
├── Components/body/              # Feed card templates (Blog, News, Product, Masonry) & Hero section
├── templates/                    # 20 Jinja2 admin templates including _admin_sidebar.html
├── static/                       # Static admin assets
├── dev/                          # Internal change-log.md and developer tracking records
└── docs/                         # Supplemental technical reference documents
```

## 3. Quick Start & Deployment

### Prerequisites

- Python `3.10+`
- `pip install -r requirements.txt` (`Flask>=3.0`, `Jinja2>=3.1`, `Werkzeug>=3.0`, `beautifulsoup4>=4.12`)
- Optional: `Pillow` for image inspection during media ingestion

### Local Development (Loopback Only)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 EXPCMS.py
```

By default, `EXPCMS.py` binds to `127.0.0.1:5005`. On loopback hosts, `EXPCMS_ADMIN_TOKEN` is optional unless you want to enforce login locally.

### Production WSGI Deployment (Network-Exposed)

Non-loopback bindings enforce a **fail-closed authentication policy**: starting on any host other than `127.0.0.1`, `localhost`, or `::1` without `EXPCMS_ADMIN_TOKEN` raises `RuntimeError`, and combining a non-loopback host with `EXPCMS_DEBUG=1` is explicitly blocked to prevent Werkzeug debugger exposure.

```bash
export EXPCMS_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export EXPCMS_ADMIN_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export EXPCMS_COOKIE_SECURE=1
export EXPCMS_HOST=0.0.0.0
export EXPCMS_PORT=5005

gunicorn -w 2 -b 0.0.0.0:5005 "EXPCMS:create_app()"
```

### Standalone CLI Site Build

Run the static compiler directly without starting Flask:

```bash
python3 EXPCMS_Builder.py
```

This reads `Data/`, compiles against `HTML_Skeletons/` and `Components/body/`, and writes the static site to `Processing/www/`.

## 4. Environment Variables

| Variable | Default | Purpose & Policy |
| :--- | :--- | :--- |
| `EXPCMS_HOST` | `127.0.0.1` | Bind address for `EXPCMS.py`. Non-loopback requires `EXPCMS_ADMIN_TOKEN`. |
| `EXPCMS_PORT` | `5005` | TCP port for the Flask admin server. |
| `EXPCMS_DEBUG` | Auto (`True` on loopback) | Enables Werkzeug reloader/debugger. Blocked on non-loopback hosts. |
| `EXPCMS_SECRET_KEY` | Ephemeral CSPRNG | Flask session signing key. Set a persistent 32-byte hex secret in production. |
| `EXPCMS_ADMIN_TOKEN` | Unset | Shared admin bearer/login token. Mandatory for non-loopback access. |
| `EXPCMS_COOKIE_SECURE` | `0` | Set to `1` behind HTTPS to mark session cookies `Secure`. |
| `EXPCMS_MAX_UPLOAD_MB` | `50` | Flask `MAX_CONTENT_LENGTH` request body cap in megabytes. |
| `EXPCMS_PREVIEW_HOST` | `127.0.0.1` | Hostname used when constructing local preview server links. |

## 5. Data Model & MFDB Storage Architecture

Experimental_CMS stores all records in **BEJSON 104** tabular files (columnar `Fields` definitions paired with positional `Values` rows) managed under two MFDB v1.31 manifests. `Data/schema_registry.104a.bejson` complies with **POL-002** (primitive-only `104a` cell values) and maps every entity to a single owning writer.

### Content Database (`Data/workspace/db_content/` -> `Data/content_master.mfdb.zip`)

| Entity File | Columns | Schema Fields |
| :--- | :--- | :--- |
| `category.bejson` | 7 | `category_uuid`, `category_name`, `category_slug`, `category_description`, `category_feed_type`, `category_created_at`, `category_updated_at` |
| `page.bejson` | 9 | `page_uuid`, `category_fk`, `author_fk`, `page_featured_asset_fk`, `page_title`, `page_slug`, `page_type`, `page_created_at`, `page_updated_at` |
| `pagecontent.bejson` | 8 | `content_uuid`, `page_fk`, `content_html_body`, `content_markdown_body`, `content_source_files`, `content_video_url`, `content_pdf_url`, `content_updated_at` |
| `standaloneapp.bejson` | 8 | `app_uuid`, `app_category_fk`, `app_icon_asset_fk`, `app_name`, `app_slug`, `app_entry_file`, `app_description`, `app_created_at` |

### Global Database (`Data/workspace/db_global/` -> `Data/global_master.mfdb.zip`)

| Entity File | Columns | Schema Fields |
| :--- | :--- | :--- |
| `siteconfig.bejson` | 3 | `config_key`, `config_value`, `description` |
| `mediaasset.bejson` | 7 | `filename`, `original_name`, `file_hash`, `file_size`, `mime_type`, `uploaded_at`, `folder` |
| `videoasset.bejson` | 7 | `video_uuid`, `url`, `video_id`, `provider`, `title`, `thumbnail_url`, `added_at` |
| `authorprofile.bejson` | 4 | `author_uuid`, `name`, `bio`, `image_url` |
| `navlink.bejson` | 5 | `nav_uuid`, `nav_label`, `nav_url`, `nav_sort_order`, `nav_created_at` |
| `sociallink.bejson` | 5 | `social_uuid`, `social_platform`, `social_url`, `social_icon_key`, `social_sort_order` |
| `adunit.bejson` | 6 | `ad_uuid`, `name`, `image_url`, `link_url`, `zone`, `active` |

### Supported Page & Feed Types

- **Page Types (`page_type`)**: `article` (standard HTML body), `video` (validated `video_url`), `pdf-viewer` (validated `pdf_url`), `source-code` (JSON array of `source_files` with safe parse validation), and `app` (iframe-hosted standalone application).
- **Category Feed Types (`category_feed_type`)**: `blog` / `article` (`Template-Feed-Item-Blog.html`), `news` (`Template-Feed-Item-News.html`), `products` (`Template-Feed-Item-Product.html`), `masonry` / `gallery` (`Template-Feed-Item-Masonry.html`), and `app`.
- **Default Category**: `uncategorized` is protected from deletion; pages saved with a blank `category_fk` automatically fall back to `uncategorized` so no page is orphaned from category feeds.

## 6. Library Ecosystem & Python API Reference

All embedded Python libraries under `Lib_PY/` maintain **100% SHA-256 parity** with `libraries_104` `v5.7.3` (PKG 26):

- **`Lib_PY/Core/` (26 modules)**: Atomic BEJSON 104 I/O (`bejson_core_atomic_write`), `field_map` O(1) column indexing, MFDB manifest resolution (`lib_bejson_Core_mfdb_core.py`), structural validation (`lib_bejson_Core_mfdb_validator.py`), and path/ZIP confinement (`lib_bejson_Core_bejson_path_guard.py`).
- **`Lib_PY/HTML/` (31 modules)**: BECSS tri-color stylesheet and HTML3 text/layout builders.
- **`Lib_PY/ExpCMS/` (9 modules)**: CMS facade, 4 single write-owner classes, widget renderer (`_sanitize_widget_url()`), HTML utilities, and MFDB chunker/wrapper (`CMS_Chunker_Wrapper`, `lib_bejson_ExpCMS_mfdb_chunker_v6.py`).

### Programmatic API (`MFDB_CMS_Manager` & Owning Writers)

| Class / Module | Key Public Methods | Concurrency & Invariants |
| :--- | :--- | :--- |
| `MFDB_CMS_Manager` (`lib_bejson_ExpCMS_cms_mfdb.py`) | `mount_system`, `repack_system`, `factory_reset`, `get_global_configs`, `add_global_config`, `get_pages`, `get_pages_in_category`, `get_full_page_data`, `create_page`, `update_page`, `delete_page`, `get_categories`, `add_category`, `update_category`, `delete_category`, `get_assets`, `add_asset`, `delete_asset`, `get_apps`, `create_app`, `delete_app`, `import_html_as_page`, `create_site_backup`, `restore_site_backup` | Guarded by re-entrant `self._lock` (`RLock`), caches entity reads in `self._entity_cache`, sanitizes imported HTML, and holds lock during physical `delete_app()` cleanup. |
| `PageOwningWriter` (`lib_bejson_ExpCMS_page_writer.py`) | `get_all_pages`, `get_full_page_data`, `create_page`, `update_page`, `delete_page` | Single write-owner for `Page` and `PageContent`; atomic writes + manifest record count updates. |
| `CategoryOwningWriter` (`lib_bejson_ExpCMS_category_writer.py`) | `get_all_categories`, `get_category_by_slug`, `get_category_by_uuid`, `create_category`, `update_category`, `delete_category` | Single write-owner for `Category`; protects `uncategorized` default record. |
| `AuthorOwningWriter` (`lib_bejson_ExpCMS_author_writer.py`) | `get_all_authors`, `get_author_by_uuid`, `create_author`, `update_author`, `delete_author` | Single write-owner for `AuthorProfile`. |
| `MediaOwningWriter` (`lib_bejson_ExpCMS_media_writer.py`) | `get_all_assets`, `add_media_asset`, `delete_media_asset` | Guarded by `_WRITER_LOCK`; confines physical deletion to `assets_dir` via `bejson_safe_join()`; supports both `asset_uuid` and `filename`/`file_size`/`file_hash` schemas. |

## 7. HTTP Route & Endpoint Reference

All state-changing endpoints require `POST` and a valid CSRF token (`csrf_token` form field or `X-CSRF-Token` header).

### Authentication & Session

| Route | Methods | Description |
| :--- | :--- | :--- |
| `/login` | `GET`, `POST` | Authenticates via `EXPCMS_ADMIN_TOKEN`; clears and rotates session on success. |
| `/logout` | `POST` | Clears authenticated admin session. |

### Content, Pages & Categories

| Route | Methods | Description |
| :--- | :--- | :--- |
| `/` | `GET` | Admin dashboard with entity counts and quick actions. |
| `/pages` | `GET` | Indexed list of all CMS pages with category resolution. |
| `/new` | `GET` | Opens blank page editor. |
| `/edit/<uuid>` | `GET` | Opens page editor for an existing page UUID. |
| `/save` | `POST` | Creates or updates a page; validates non-empty title, JSON `source_files`, and safe `video_url`/`pdf_url`. |
| `/pages/delete/<uuid>` | `POST` | Deletes a page and its paired `PageContent` row. |
| `/categories` | `GET`, `POST` | Lists, creates, or updates categories; enforces strict slug sanitization and blocks reserved folder names. |
| `/categories/delete/<slug>` | `POST` | Deletes a category (rejects deletion of `uncategorized`). |
| `/landing_editor` | `GET`, `POST` | Configures homepage `landing_mode` (`feed`, `html`, `image`), `landing_html`, and `landing_image`. |
| `/import` | `GET`, `POST` | Imports external `.html` files into CMS pages with HTML sanitization and guaranteed temp-file cleanup. |
| `/widgets/picker` | `GET` | Returns available widget picker metadata. |
| `/widgets/render/<widget_key>` | `POST` | Renders a sanitized widget snippet for editor insertion. |

### Media & Standalone Apps

| Route | Methods | Description |
| :--- | :--- | :--- |
| `/media` | `GET` | Media library grid and video embed registry. |
| `/media/upload` | `POST` | Uploads media assets (enforces `ALLOWED_MEDIA_EXTS` and ZIP bomb limits: 500 entries / 100 MB). |
| `/media/serve/<path:filename>` | `GET` | Serves uploaded media confined to `Data/assets/` without file-existence oracle leakage. |
| `/media/delete/<filename>` | `POST` | Removes media record and bounded physical file via `MediaOwningWriter`. |
| `/media/video/add` | `POST` | Registers a remote video asset record. |
| `/media/video/delete/<video_uuid>` | `POST` | Removes a video asset record. |
| `/apps` | `GET`, `POST` | Lists or ingests standalone HTML/JS app ZIP archives with strict validation and UUID alignment. |
| `/apps/delete/<uuid>` | `POST` | Deletes standalone app metadata and removes its physical directory under lock. |

### Site Management

| Route | Methods | Description |
| :--- | :--- | :--- |
| `/navigation` | `GET`, `POST` | Manages header/sidebar navigation links. |
| `/navigation/delete/<label>` | `POST` | Removes a navigation link. |
| `/authors` | `GET`, `POST` | Manages author profiles. |
| `/authors/delete/<uuid>` | `POST` | Removes an author profile. |
| `/ads` | `GET`, `POST` | Manages ad rotator units. |
| `/ads/delete/<uuid>` | `POST` | Removes an ad unit. |
| `/config` | `GET`, `POST` | Updates global config keys strictly restricted to `ALLOWED_CONFIG_KEYS` (`site_title`, `site_tagline`, `base_url`). |
| `/about` | `GET` | Displays system version and build metadata. |

### System, Build, Preview & Backups

| Route | Methods | Description |
| :--- | :--- | :--- |
| `/system` | `GET` | System tools console (build trigger, repack, factory reset). |
| `/build` | `POST` | Executes `EXPCMS_Builder.build_site()` incremental static compilation. |
| `/preview/<uuid>` | `GET` | Resolves page UUID to compiled slug path for previewing. |
| `/preview_srv` | `GET` | Local static preview server control panel (uses `EXPCMS_PREVIEW_HOST`, no Host header reflection). |
| `/srv/start` | `POST` | Starts `_HardenedPreviewHandler` static HTTP server on loopback. |
| `/srv/stop` | `POST` | Stops the background preview server. |
| `/repack` | `POST` | Repacks `Data/workspace/` into `content_master.mfdb.zip` and `global_master.mfdb.zip`. |
| `/factory_reset` | `POST` | Resets workspace state back to clean defaults. |
| `/backups` | `GET` | Lists stored ZIP backups under `Data/backups/`. |
| `/backup/create` | `POST` | Creates a timestamped full backup archive. |
| `/backup/restore` | `POST` | Restores a backup archive via hardened `safe_extract_zip()`. |
| `/backup/download/<filename>` | `GET` | Downloads a specific backup archive confined to `Data/backups/`. |

## 8. Templates, Skeletons & Static Build Pipeline

### Exported Site Skeletons & Body Components

| Path | Role | Key Template Context Variables |
| :--- | :--- | :--- |
| `HTML_Skeletons/Global_Skeleton.html` | Master outer HTML shell | `site_title`, `page_title`, `main_content`, `sidebar_block`, `footer_block`, `rel_prefix`, `expcms_version`, `shared_component_css` |
| `HTML_Skeletons/Category_Feed_Skeleton.html` | Category index wrapper | `category_name`, `category_description`, `feed_type`, `content_items` |
| `HTML_Skeletons/Article_Skeleton.html` | Individual page/app layout | `title`, `html_body`, `author`, `created_at`, `page_type`, `video_url`, `pdf_url`, `source_files` |
| `Components/body/Template-Standard-Hero-Section-body-component.html` | Default homepage hero | `site_title`, `hero_sub`, `categories` |
| `Components/body/Template-Feed-Item-*.html` | Feed cards (`Blog`, `News`, `Product`, `Masonry`) | `title`, `slug`, `excerpt`, `featured_img`, `img_url`, `category_name`, `created_at` |

### Admin Console Templates (`templates/`)

- **Shell & Partials**: `admin_base.html` (base layout + global `fetch()` CSRF header wrapper), `_admin_sidebar.html` (collapsible navigation groups + inline SVG icon macro), `_widget_picker.html`.
- **Views**: `dashboard.html`, `editor_list.html`, `editor_main.html`, `import_html.html`, `categories.html`, `landing_editor.html`, `media_library.html`, `apps.html`, `navigation.html`, `authors.html`, `ads.html`, `config.html`, `backups.html`, `preview_manager.html`, `system.html`, `about.html`.

### ISR Build Pipeline (`EXPCMS_Builder.build_site()`)

1. **Asset & CSS Synchronization**: Copies `Data/apps/` to `<output>/apps/`, syncs CSS to `<output>/css/`, and copies `Data/assets/` into `<output>/assets/` using `bejson_safe_join()`.
2. **Single-Pass Entity Preloading**: Loads `Category`, `SocialLink`, `AuthorProfile`, `PageContent`, `Page`, and `StandaloneApp` once into indexed dictionaries (`_authors_by_uuid`, `_contents_by_page_fk`, `_pages_by_cat`, `_apps_by_cat`), eliminating $O(N^2)$ disk re-reads.
3. **Homepage Rendering**: Renders `index.html` according to `landing_mode` (`html`, `image`, or `feed` hero fallback) with escaped attributes and version stamping from `bejson_project.json`.
4. **Parallel Category & Page Compilation**: Emits `<cat_slug>/index.html` and renders multi-page categories concurrently with `ThreadPoolExecutor(max_workers=min(4, len(pages)))`. Shared `_written_files` and `_tpl_cache` state is guarded by `threading.Lock`. Standalone apps are embedded in `<iframe sandbox="allow-scripts allow-forms">` (without `allow-same-origin`).
5. **SHA-256 Incremental Writes (`_write_if_changed`)**: Computes the SHA-256 digest of rendered UTF-8 output and skips disk writes when the target file already matches.
6. **Sitemap & Stale HTML Pruning**: Streams an XML-escaped `sitemap.xml` and runs `_prune_stale_html()` to delete any orphaned `.html` files in `<output>` not emitted in the current build while preserving `apps/` and `assets/`.

## 9. Security Model & Hardening Controls

Experimental_CMS PKG 36 has been hardened across both red-team and cohesion audit passes (100/100 Flask Adversarial score):

- **CSRF Defense**: Every mutating route verifies a constant-time token (`hmac.compare_digest`). `templates/admin_base.html` injects a global `fetch()` wrapper that attaches `X-CSRF-Token` to same-origin requests, and all 25 HTML `POST` forms include a hidden `csrf_token` input.
- **Authentication & Session Hygiene**: Fail-closed `EXPCMS_ADMIN_TOKEN` gate on non-loopback hosts, `session.clear()` rotation on `/login` to block session fixation, and `EXPCMS_COOKIE_SECURE` support for HTTPS deployments.
- **Input & Config Boundaries**: `/config` strictly enforces `ALLOWED_CONFIG_KEYS = {"site_title", "site_tagline", "base_url"}`, blocking arbitrary key injection (such as persisting `csrf_token` or bypassing landing HTML checks). `/categories` strips non-slug characters and blocks reserved output directories (`apps`, `assets`, `css`, `static`, `templates`). `/save` requires a non-empty title and validates `video_url` and `pdf_url` via `_is_safe_url()`.
- **Upload & Archive Hardening**: Global request cap (`EXPCMS_MAX_UPLOAD_MB`, default 50 MB), strict `ALLOWED_MEDIA_EXTS` extension allowlist (`.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.avif`, `.ico`, `.mp4`, `.webm`, `.mp3`, `.wav`, `.ogg`, `.pdf`, `.txt`, `.json`, `.bejson`, `.csv`, `.md`), ZIP bomb limits (max 500 entries / 100 MB uncompressed), and rejection of ZIP symlinks, FIFOs, sockets, and device nodes in `safe_extract_zip()` across both `Lib_PY/Core` and `Lib_PY/ExpCMS`.
- **XSS, Path Traversal & Header Hardening**: `_sanitize_imported_html()` strips executable markup, `_sanitize_widget_url()` and builder navigation guards block `javascript:`, `vbscript:`, and `data:` schemes, all physical path joins use `bejson_safe_join()`, `@app.after_request` sets defensive HTTP security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options`, `Referrer-Policy`, CSP), and `_HardenedPreviewHandler` disables directory listings and sets `X-Content-Type-Options: nosniff`.
- **Open Redirect & Oracle Elimination**: HTTP 413 error handling avoids untrusted `Referer` redirects, `/preview_srv` avoids `Host` header reflection, and `/media/serve` returns uniform 404 responses without leaking filesystem existence.

## 10. Operational Workflows, Verification & Troubleshooting

### BEJSON 104 & MFDB Wire Format Contract

Every entity file under `Data/workspace/db_*/data/*.bejson` uses the columnar **BEJSON 104** envelope. Unlike standard JSON arrays of objects, column names are declared once in `Fields` and rows are stored positionally in `Values`, reducing storage overhead and enabling O(1) index resolution via `field_map`.

```json
{
  "Format": "BEJSON",
  "Format_Version": "104",
  "Fields": [
    {"name": "category_uuid", "type": "string"},
    {"name": "category_name", "type": "string"},
    {"name": "category_slug", "type": "string"}
  ],
  "Values": [
    ["a1b2c3d4-...", "Uncategorized", "uncategorized"]
  ]
}
```

- **Format 104 (Entity Tables)**: Every row in `Values` MUST match `len(Fields)` exactly. Writes go through `bejson_core_atomic_write()` (write-to-temp + `os.replace`) so partial writes never corrupt a table.
- **Format 104a (Manifests & Trackers)**: Used by `bejson_project.json`, `schema_registry.104a.bejson`, and MFDB manifests. Enforces **POL-002**: every cell in `Values` MUST be a primitive (`string`, `number`, `boolean`, or `null`); nested arrays or objects are forbidden.
- **Manifest Record Synchronization**: After every insert or delete, owning writers call `MFDBCore._update_manifest_record_count()` to keep the parent MFDB manifest in sync with actual table row counts.

### Standalone App Package Contract (`/apps`)

Standalone interactive web tools can be uploaded as `.zip` archives via `/apps` (`POST`) and published alongside static articles:

1. **Archive Validation**: The uploaded ZIP is inspected before extraction. Symlinks, FIFOs, sockets, device nodes, `..` traversal paths, archives exceeding 500 entries, and archives exceeding 100 MB uncompressed are rejected.
2. **Storage & Metadata**: Valid archives extract into `Data/apps/<app_uuid>/` and register a row in `standaloneapp.bejson` (`app_uuid`, `app_category_fk`, `app_icon_asset_fk`, `app_name`, `app_slug`, `app_entry_file`, `app_description`, `app_created_at`).
3. **Compilation & Isolation**: `EXPCMS_Builder._copy_apps()` mirrors `Data/apps/` to `<output>/apps/`, and `_build_app_page()` emits `<output>/<category_slug>/<app_slug>/index.html` wrapping the entry file in `<iframe sandbox="allow-scripts allow-forms">`. Omitting `allow-same-origin` prevents hosted app scripts from accessing parent-origin cookies, DOM, or admin sessions.
4. **Cleanup**: Deleting an app via `/apps/delete/<uuid>` (`POST`) removes the `StandaloneApp` row and deletes `Data/apps/<app_uuid>/` inside `MFDB_CMS_Manager._lock` so concurrent builds cannot read partially deleted directories.

### HTML Import & Sanitization Pipeline (`/import`)

External HTML documents uploaded via `/import` (`POST`) are converted into native CMS pages:

- **Sanitization**: `MFDB_CMS_Manager._sanitize_imported_html()` parses uploaded HTML with BeautifulSoup4 and strips executable elements (`<script>`, `<iframe>`, `<object>`, `<embed>`, `<form>`, `<style>`) and inline event-handler attributes (`on*`) as well as `javascript:`/`vbscript:`/`data:` URI schemes before persisting to `pagecontent.bejson`.
- **Category Fallback**: If no target category is selected, imported pages default to `uncategorized` so they remain reachable in compiled feeds and `sitemap.xml`.
- **Temporary File Hygiene**: Uploaded files are processed in a bounded `try`/`finally` block that guarantees temporary files are unlinked even if parsing or validation fails.

### Workspace-to-Archive Repacking

Edits made in the admin console mutate `Data/workspace/db_content/` and `Data/workspace/db_global/`. Trigger `/repack` (`POST`) from `/system` whenever you want to synchronize `Data/content_master.mfdb.zip` and `Data/global_master.mfdb.zip` to 0% drift before backing up or distributing the repository.

### Automated Verification Checks

Run the following script from the project root to verify Python syntax, BEJSON 104/104a structural integrity (including POL-002 primitive-only enforcement), and MFDB archive parity:

```bash
python3 - << 'EOF'
import ast, hashlib, json, os, zipfile

py_files = [os.path.join(r, f) for r, _, fs in os.walk(".") for f in fs if f.endswith(".py")]
for p in py_files:
    ast.parse(open(p, encoding="utf-8").read(), filename=p)
print(f"AST valid: {len(py_files)}/{len(py_files)}")

bj_files = [os.path.join(r, f) for r, _, fs in os.walk(".") for f in fs if f.endswith(".bejson") or f == "bejson_project.json"]
for p in bj_files:
    d = json.load(open(p, encoding="utf-8"))
    ncols = len(d["Fields"])
    for row in d["Values"]:
        assert len(row) == ncols, f"Width mismatch in {p}"
        if d.get("Format_Version") == "104a" or d.get("Format") == "104a":
            assert all(not isinstance(c, (dict, list)) for c in row), f"POL-002 error in {p}"
print(f"BEJSON valid: {len(bj_files)}/{len(bj_files)}")

for db, zname in [("db_content", "content_master.mfdb.zip"), ("db_global", "global_master.mfdb.zip")]:
    ws = os.path.join("Data", "workspace", db)
    ws_h = {os.path.relpath(os.path.join(r, f), ws): hashlib.sha256(open(os.path.join(r, f), "rb").read()).hexdigest()
            for r, _, fs in os.walk(ws) for f in fs}
    with zipfile.ZipFile(os.path.join("Data", zname)) as zf:
        z_h = {i.filename: hashlib.sha256(zf.read(i.filename)).hexdigest() for i in zf.infolist() if not i.is_dir()}
    assert ws_h == z_h, f"MFDB drift detected in {zname}"
print("MFDB archive parity: 0% drift")
EOF
```

### Troubleshooting & Failure Modes

| Symptom / Error | Root Cause | Resolution |
| :--- | :--- | :--- |
| `RuntimeError: Non-loopback EXPCMS_HOST requires EXPCMS_ADMIN_TOKEN` | Started `EXPCMS.py` on `0.0.0.0` or LAN IP without auth token. | Export `EXPCMS_ADMIN_TOKEN` before binding non-loopback, or use `127.0.0.1`. |
| `RuntimeError: EXPCMS_DEBUG=1 with non-loopback EXPCMS_HOST is BLOCKED` | Debugger enabled on network-exposed host. | Unset `EXPCMS_DEBUG` (or set `0`) and run behind Gunicorn/Waitress. |
| `403 Forbidden` on custom `POST` or JS `fetch()` | Missing or mismatched CSRF token. | Include hidden `csrf_token` in HTML forms or send `X-CSRF-Token` header. |
| `413 Request Entity Too Large` on upload | Payload exceeded `EXPCMS_MAX_UPLOAD_MB` (default `50`). | Increase `EXPCMS_MAX_UPLOAD_MB` or compress assets prior to upload. |
| ZIP import/restore rejected | Archive contains symlinks, special files, `..` paths, >500 entries, or >100 MB uncompressed data. | Repack a clean standard ZIP archive without symlinks or traversal entries. |
| Category rejected on `/categories` | Empty name/slug or reserved directory name (`apps`, `assets`, `css`, `static`, `templates`). | Choose a non-reserved alphanumeric/hyphen slug. |
| Page not saved on `/save` with `source-code` type | Invalid JSON in `source_files_json` or unsafe `video_url`/`pdf_url` scheme. | Fix JSON syntax or use `http://`, `https://`, or relative URLs. |

### Release Governance

- Project metadata and release history are tracked in `bejson_project.json` (root) and `dev/change-log.md`.
- Every packaged release increments `Package_Version` by `+1`, refreshes `Versioned_UUID` and modified-file `RELATIONAL_ID` fingerprints, excludes `__pycache__`/`.pyc`/`.git` artifacts, and maintains single-tier archive roots (`Experimental_CMS/`).
- Shared modules under `Lib_PY/Core/`, `Lib_PY/HTML/`, and `Lib_PY/ExpCMS/` are kept byte-identical with the upstream `libraries_104` repository.

### HTTP Security Headers & Preview Server Specification

Every response from `EXPCMS.py` passes through `@app.after_request` and emits defensive headers:

| Header | Value / Policy | Purpose |
| :--- | :--- | :--- |
| `X-Content-Type-Options` | `nosniff` | Prevents MIME-type sniffing across admin views and `/media/serve`. |
| `X-Frame-Options` | `SAMEORIGIN` | Blocks cross-origin clickjacking of the admin console. |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | Limits referrer leakage on outbound links. |
| `Content-Security-Policy` | Scoped default/frame/script policy | Restricts untrusted framing and active content execution. |

The integrated preview server (`/srv/start`, `/srv/stop`) runs `_HardenedPreviewHandler` on loopback using `EXPCMS_PREVIEW_HOST`. Directory listing generation is disabled (returns `403 Forbidden` on bare directory paths without `index.html`), and every static response includes `X-Content-Type-Options: nosniff`.

### Programmatic Scripting Example

Automate content creation, incremental site compilation, and MFDB archive synchronization without launching Flask:

```python
import os, sys

BASE = os.path.abspath(".")
for sub in ("Lib_PY/Core", "Lib_PY/ExpCMS", "Lib_PY/HTML"):
    sys.path.insert(0, os.path.join(BASE, sub))

from lib_bejson_ExpCMS_cms_mfdb import MFDB_CMS_Manager
from EXPCMS_Builder import EXPCMS_Builder

cms = MFDB_CMS_Manager(os.path.join(BASE, "Data"))
page_uuid = cms.create_page(
    title="Release Notes v3.11.0",
    category_slug="uncategorized",
    page_type="article",
    content_data={"html_body": "<p>Deterministic BEJSON 104 static build.</p>"}
)
cms.repack_system()

builder = EXPCMS_Builder(
    data_root=os.path.join(BASE, "Data"),
    skel_dir=os.path.join(BASE, "HTML_Skeletons"),
    output_dir=os.path.join(BASE, "Processing", "www")
)
builder.build_site()
```

## 11. License

Copyright (c) 2026 Elton Boehnen. Released under the **PolyForm Noncommercial License 1.0.0**. See `LICENSE` for full terms.
