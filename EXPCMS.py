# RELATIONAL_GUID:  0f8112f4-ddb0-4b94-a950-02a23fb89b09
# VERSION: v3.11.0
# CREDITS: Elton Boehnen (github.com/boehnenelton)
# FILE: EXPCMS.py
# DATE: 2026-08-18
# CHANGE (2026-08-18): pkg29 audit-fix pass, Phase 1 (security). NEW-H2:
#   preview server (/srv/start) was hardcoded to bind "" (0.0.0.0) - H1
#   (pkg25) locked the admin app to loopback but missed this one, which
#   serves the built site + hosted apps with no auth. Now env-driven via
#   EXPCMS_PREVIEW_HOST, loopback default, warns loudly if overridden.
#   NEW-H3: /apps zip-import entry_file was accepted from the form with
#   no validation against the zip's actual contents, then interpolated
#   raw into an unescaped iframe src on every built app page (fixed on
#   the builder side too, see EXPCMS_Builder.py changelog). Now run
#   through secure_filename() and required to exist in the extracted
#   zip, or the import is rejected.
# CHANGE (2026-08-18): pkg28 audit-fix pass, Phase 0 (NEW-C1 regression
#   fix). preview_page()'s page_data.get("page_slug") or ...get("slug")
#   fallback removed - "page_slug" was never a real field, it only
#   existed because of the same M6 bug fixed in
#   lib_bejson_ExpCMS_cms_mfdb.py this pass. Now reads "slug" directly.
# CHANGE (2026-08-12): pkg27 audit-fix pass, part 3 (L1-L14 from the full
#   audit, all now addressed except L12/L13 which the audit itself flagged
#   as informational-only, no fix needed). L1: hardcoded Flask secret_key
#   replaced with env-var/random fallback. L2: malformed source_files_json
#   now flashes an error instead of a raw 500. L3: zip-import folder
#   labels sanitized. L4: /preview/<uuid> computes its built path directly
#   instead of scanning every built HTML file per request. L5:
#   static_folder no longer points at templates/ (was serving raw Jinja
#   source at /static/*.html). L6: removed the dead /assets/<path> route.
#   L7: hardcoded stale "v3.1" strings replaced with a live
#   expcms_version pulled from .bejson_project.json. L11:
#   categories()/pages() now resolve entity file paths via the manifest
#   instead of hardcoded 'data/category.bejson'/'data/page.bejson'.
#   See EXPCMS_Builder.py changelog for L8/L9/L10.
# CHANGE (2026-08-12): pkg26 audit-fix pass, part 2 (M2-M9 from the full
#   audit; C1/C2/H1-H6/M1 were pkg25). M2: backup/restore now target the
#   real MFDB workspace instead of the built site (see chunker_wrapper.py
#   changelog); /backup/restore now re-mounts and rebuilds automatically
#   on success. M4: factory_reset and repack converted to POST-only routes
#   with form-submit buttons (was GET links, CSRF-triggerable via <img>).
#   See templates/*.html and lib_bejson_ExpCMS_cms_mfdb.py changelogs for
#   M3/M6/M7/M8/M9/M4 (other 8 routes)/H2-followup-original_name fixes.
# CHANGE (2026-08-11): pkg25 audit-fix pass (see docs/security-notes.md
#   for the full audit trace). C1: /apps zip import now routes through
#   safe_extract_zip (per-member bejson_safe_join check) plus a member
#   count/size guard, instead of raw zipfile.extractall(). H1: app.run()
#   now defaults to 127.0.0.1 with debug off; host/port/debug are
#   env-driven (EXPCMS_HOST/EXPCMS_PORT/EXPCMS_DEBUG). H3: /apps route
#   reads request.form.get('category') to match the actual form field
#   name (was reading 'category_fk', always None).
# CHANGE (2026-08-08): pkg24 library reconciliation against updated
#   libraries.zip. Dropped "CMS" from the Lib_PY family sys.path list and
#   switched the MFDB_CMS_Manager import from lib_bejson_CMS_cms_mfdb (CMS
#   family - belongs to a different CMS product) to lib_bejson_ExpCMS_cms_mfdb
#   (ExpCMS family - relocated file, same class/logic). Experimental CMS no
#   longer depends on the CMS family at all.
# CHANGE (2026-08-05): pkg23 database audit. Removed the separate
#   cms.initialize_system() call before mount_system() at startup -
#   mount_system() now needs to see whether the manifest existed BEFORE
#   it ran, to tell a true fresh install apart from live data. Calling
#   both in sequence made every boot look like "live data already
#   exists," which (combined with the pkg21 mount_system() rewrite)
#   silently skipped creating the initial backup archive on fresh
#   installs. mount_system() calls initialize_system() internally at
#   the correct point now - see lib_bejson_CMS_cms_mfdb.py.

"""
Experimental CMS v3.1 — Unified Administrative Dashboard
Description: Flask-based admin dashboard and MFDB content manager for the ExpCMS static site engine.
             Built on the canonical Lib_PY family libraries (Core, HTML, ExpCMS),
             replacing the retired Lib_EXPCMS frozen isolation copies as of 2026-07-31.
"""
import os
import sys
import uuid
import shutil
import collections
import threading
import http.server
import socketserver
import json
import re
import hmac
import secrets
import logging
from pathlib import Path
from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory, session, abort
from werkzeug.utils import secure_filename

# Add Lib to path — migrated off the frozen Lib_EXPCMS isolation copies onto
# the canonical Lib_PY family folders per APP_LIBRARY_PUSH_LIST.md (2026-07-31)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LIB_PY_DIR = os.path.join(BASE_DIR, "Lib_PY")
for _family in ("Core", "HTML", "ExpCMS"):
    _family_dir = os.path.join(LIB_PY_DIR, _family)
    if _family_dir not in sys.path:
        sys.path.append(_family_dir)

from lib_bejson_ExpCMS_cms_mfdb import MFDB_CMS_Manager
from lib_bejson_ExpCMS_widgets import WIDGETS, render_widget
from lib_bejson_ExpCMS_html import COLOR, CSS_CORE
from lib_bejson_ExpCMS_html import html_card, html_stats_bar, html_code_box, html_brutal_table
from lib_bejson_ExpCMS_html import html_table
from lib_bejson_ExpCMS_html import html_widget, html_info_box
from lib_bejson_ExpCMS_chunker_wrapper import CMS_Chunker_Wrapper
from lib_bejson_ExpCMS_mfdb_chunker_v6 import safe_extract_zip
import lib_bejson_Core_mfdb_core as MFDBCore
from lib_bejson_Core_bejson_path_guard import bejson_safe_join

logger = logging.getLogger(__name__)

# --- Flask App Initialization ---
import mimetypes
mimetypes.add_type('text/css', '.css')
mimetypes.add_type('application/javascript', '.js')

app = Flask(__name__,
            # BUGFIX (2026-08-12, audit L5): this pointed static_folder
            # directly at templates/, so every raw .html template (Jinja
            # source, admin-only markup/logic) was servable verbatim at
            # /static/<name>.html - nothing in this app actually
            # references /static/ at all, so it was pure unintended
            # exposure. Points at a real (currently empty) static/ dir.
            static_folder=os.path.join(BASE_DIR, "static"),
            static_url_path='/static')
# BUGFIX (2026-08-12, audit L1): hardcoded secret_key means every
# install shares the same Flask session-signing key, which lets anyone
# who reads this source forge session cookies against any deployment.
# Falls back to a random per-process key if EXPCMS_SECRET_KEY isn't set,
# so flash messages/sessions still work out of the box, but a real
# deployment should set the env var to something persistent.
app.secret_key = os.environ.get("EXPCMS_SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("EXPCMS_MAX_UPLOAD_MB", "50")) * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("EXPCMS_COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes")
app.jinja_env.add_extension('jinja2.ext.do')

ALLOWED_MEDIA_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico",
    ".mp4", ".webm", ".mp3", ".wav", ".ogg",
    ".pdf", ".txt", ".json", ".bejson", ".csv", ".md"
}
MAX_MEDIA_ZIP_MEMBERS = 500
MAX_MEDIA_ZIP_UNCOMPRESSED = 100 * 1024 * 1024  # 100MB

def _is_safe_url(raw_url: str) -> bool:
    if not raw_url:
        return True
    norm = re.sub(r"[\x00-\x20]+", "", raw_url).lower()
    if norm.startswith(("javascript:", "vbscript:", "data:")):
        return False
    return True

def _get_expcms_version() -> str:
    for fname in ("bejson_project.json", ".bejson_project.json"):
        p = os.path.join(BASE_DIR, fname)
        if os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as _f:
                    return json.load(_f).get("Project_Version", "unknown")
            except Exception:
                pass
    return "unknown"

EXPCMS_VERSION = _get_expcms_version()
_BECSS_CSS_CACHE = CSS_CORE.format(**COLOR)

def generate_csrf_token() -> str:
    tok = session.get("_csrf_token")
    if not tok:
        tok = secrets.token_hex(32)
        session["_csrf_token"] = tok
    return tok

@app.before_request
def _security_gates():
    # Optional / fail-closed admin token auth when EXPCMS_ADMIN_TOKEN is configured
    admin_token = os.environ.get("EXPCMS_ADMIN_TOKEN", "").strip()
    if admin_token and request.endpoint not in ("login", "static"):
        hdr_tok = request.headers.get("X-Admin-Token", "")
        if not session.get("_admin_authed") and not (hdr_tok and hmac.compare_digest(hdr_tok, admin_token)):
            if request.method == "GET":
                return redirect(url_for("login"))
            abort(403)

    # Mandatory CSRF validation on all state-mutating requests
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        expected = session.get("_csrf_token", "")
        supplied = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
        if not expected or not supplied or not hmac.compare_digest(str(supplied), str(expected)):
            abort(403)

@app.route('/login', methods=['GET', 'POST'])
def login():
    admin_token = os.environ.get("EXPCMS_ADMIN_TOKEN", "").strip()
    if not admin_token:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        supplied = request.form.get("token", "").strip()
        if supplied and hmac.compare_digest(supplied, admin_token):
            session.clear()
            session["_admin_authed"] = True
            session["_csrf_token"] = secrets.token_hex(32)
            flash("Authenticated.")
            return redirect(url_for('dashboard'))
        flash("Invalid access token.", "error")
    tok = generate_csrf_token()
    return (
        '<!doctype html><html><body style="background:#000;color:#fff;font-family:monospace;padding:40px;">'
        '<h2>EXPCMS Admin Login</h2>'
        '<form method="POST">'
        f'<input type="hidden" name="csrf_token" value="{tok}">'
        '<input type="password" name="token" placeholder="Admin Token" required style="padding:8px;">'
        '<button type="submit" style="padding:8px 16px;background:#DE2626;color:#fff;border:none;">LOGIN</button>'
        '</form></body></html>'
    )

@app.route('/logout', methods=['POST'])
def logout():
    session.pop("_admin_authed", None)
    return redirect(url_for('login'))

@app.after_request
def _add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Cache-Control", "no-store")
    return response

@app.errorhandler(403)
def handle_403(err):
    return "Forbidden (CSRF or authentication check failed)", 403

@app.errorhandler(404)
def handle_404(err):
    return "Not Found", 404

@app.errorhandler(413)
def handle_413(err):
    flash("Upload rejected: file exceeds maximum allowed size.", "error")
    return redirect(url_for('dashboard'))

@app.errorhandler(500)
def handle_500(err):
    app.logger.exception("Unhandled server error")
    return "Internal Server Error", 500

@app.context_processor
def inject_html3():
    return dict(
        becss_css=_BECSS_CSS_CACHE,
        html_card=html_card,
        html_stats_bar=html_stats_bar,
        html_code_box=html_code_box,
        html_brutal_table=html_brutal_table,
        html_table=html_table,
        html_widget=html_widget,
        html_info_box=html_info_box,
        expcms_version=EXPCMS_VERSION,
        csrf_token=generate_csrf_token
    )

# BUGFIX (2026-08-12, audit L6): removed serve_assets()/'/assets/<path>' -
# it pointed at BASE_DIR/Assets, a directory that is never created by any
# code path here and isn't referenced by any template. The built site's
# own "assets/" folder (referenced by EXPCMS_Builder's "../assets/{...}"
# URLs) is populated from MediaAsset records via _copy_assets() into
# Processing/www/assets/, and is served by the preview server, not this
# admin app - this route was dead on arrival, not a stale duplicate of
# something still in use.
DATA_ROOT = os.path.join(BASE_DIR, "Data")
WWW_ROOT = os.path.join(BASE_DIR, "Processing", "www")
cms = MFDB_CMS_Manager(DATA_ROOT)
chunker = CMS_Chunker_Wrapper(cms)

# Mount the workspace at startup: creates the schema on a true fresh
# install, extracts from a .mfdb.zip if only an archive exists, or simply
# ensures a lock session exists if live data is already on disk. Calls
# initialize_system() internally at the correct point - do not call it
# separately here, or mount_system() can no longer tell a fresh install
# apart from live data that was just initialized moments ago, and skips
# creating the initial backup archive.
with app.app_context():
    cms.mount_system()

# --- Preview Server State ---
_preview_lock = threading.Lock()
_preview_srv = {
    "thread": None,
    "httpd": None,
    "port": 8080,
    "running": False
}

@app.route('/')
def dashboard():
    global_stats = MFDBCore.mfdb_core_get_stats(cms.global_manifest)
    content_stats = MFDBCore.mfdb_core_get_stats(cms.content_manifest)
    return render_template("dashboard.html", g_stats=global_stats, c_stats=content_stats)

@app.route('/about')
def about():
    return render_template("about.html")

@app.route('/landing_editor', methods=['GET', 'POST'])
def landing_editor():
    if request.method == 'POST':
        cms.add_global_config("landing_mode", request.form.get('landing_mode'))
        raw_landing = request.form.get('landing_html') or ""
        cms.add_global_config("landing_html", MFDB_CMS_Manager._sanitize_imported_html(raw_landing) if raw_landing else "")
        cms.add_global_config("landing_image", request.form.get('landing_image'))
        flash('Landing page configuration updated')
        return redirect(url_for('landing_editor'))
    
    configs = cms.get_global_configs()
    assets = cms.get_assets()
    return render_template("landing_editor.html", configs=configs, assets=assets)

ALLOWED_CONFIG_KEYS = {"site_title", "site_tagline", "base_url"}

@app.route('/config', methods=['GET', 'POST'])
def config():
    if request.method == 'POST':
        for key, value in request.form.items():
            if key not in ALLOWED_CONFIG_KEYS:
                continue
            if key == "base_url" and value and not _is_safe_url(value):
                flash('Rejected unsafe base_url scheme.', 'error')
                return redirect(url_for('config'))
            cms.add_global_config(key, value)
        flash('Configuration updated')
        return redirect(url_for('config'))
    
    configs = cms.get_global_configs()
    return render_template("config.html", configs=configs)

@app.route('/factory_reset', methods=['POST'])
def reset_system():
    cms.factory_reset()
    cms.initialize_system()
    flash("System has been factory reset.")
    return redirect(url_for('dashboard'))

@app.route('/repack', methods=['POST'])
def repack_system():
    cms.repack_system()
    flash("System repacked and changes committed.")
    return redirect(url_for('dashboard'))

# =============================================================================
# MEDIA LIBRARY
# =============================================================================

@app.route('/media')
def media_library():
    all_assets = cms.get_assets()
    grouped = collections.defaultdict(list)
    for a in all_assets:
        folder = a.get('folder') or 'Root'
        grouped[folder].append(a)
    
    sorted_groups = sorted(grouped.items())
    videos = cms.get_video_assets()
    return render_template("media_library.html", groups=sorted_groups, videos=videos)

@app.route('/media/video/add', methods=['POST'])
def media_video_add():
    url = request.form.get('video_url', '').strip()
    title = request.form.get('video_title', '').strip()
    if not url:
        flash("Please enter a YouTube URL.")
        return redirect(url_for('media_library'))
    result = cms.add_video_asset(url, title)
    if result:
        flash("Video added to library.")
    else:
        flash("Couldn't parse that as a YouTube URL. Supported formats: youtube.com/watch?v=..., youtu.be/..., youtube.com/shorts/...")
    return redirect(url_for('media_library'))

@app.route('/media/video/delete/<video_uuid>', methods=['POST'])
def media_video_delete(video_uuid):
    if cms.delete_video_asset(video_uuid):
        flash("Video removed from library.")
    return redirect(url_for('media_library'))

@app.route('/media/upload', methods=['POST'])
def media_upload():
    import zipfile
    files = request.files.getlist('files')
    uploaded = 0
    skipped = 0
    errors = []

    def process_file(data: bytes, original_filename: str, content_type: str, folder: str = "") -> bool:
        """Process a single file into the media asset registry. Returns True on success."""
        nonlocal uploaded, skipped

        if not original_filename:
            skipped += 1
            return False

        # Normalise content_type — browser often sends None or '' for bulk dir uploads
        if not content_type:
            content_type = mimetypes.guess_type(original_filename)[0] or 'application/octet-stream'

        # Deduplication by SHA-256 hash
        file_hash = cms.get_file_hash(data)
        if cms.get_asset_by_hash(file_hash):
            skipped += 1
            return False

        ext_check = os.path.splitext(original_filename)[-1].lower()
        if ext_check not in ALLOWED_MEDIA_EXTS:
            errors.append(f"{original_filename}: file type '{ext_check}' not permitted")
            return False

        # Safe filename - handle unicode/special-char filenames from mobile
        safe_name = secure_filename(original_filename)
        if not safe_name:
            # secure_filename strips everything if name is all non-ASCII;
            # fall back to hash-based name with extension preserved
            ext = os.path.splitext(original_filename)[-1].lower() or '.bin'
            safe_name = f"asset_{file_hash[:8]}{ext}"

        # Avoid collisions on disk
        if os.path.exists(os.path.join(cms.assets_dir, safe_name)):
            base, ext = os.path.splitext(safe_name)
            safe_name = f"{base}_{uuid.uuid4().hex[:4]}{ext}"

        with open(os.path.join(cms.assets_dir, safe_name), "wb") as wf:
            wf.write(data)

        cms.add_asset(safe_name, original_filename, file_hash, len(data), content_type, folder)
        uploaded += 1
        return True

    def _sanitize_folder_label(raw_folder: str) -> str:
        """BUGFIX (2026-08-12, audit L3): folder is stored purely as a
        UI grouping label (never used in filesystem path construction -
        files are always written under assets_dir using safe_name), so
        this was flagged as hygiene rather than a path-traversal bug.
        Still worth normalizing: strips '..' components and leading
        slashes so a crafted zip member name like '../../etc/whatever'
        doesn't end up displayed/stored as a folder label verbatim."""
        parts = [p for p in raw_folder.replace("\\", "/").split("/") if p not in ("", ".", "..")]
        return "/".join(parts)

    for f in files:
        if not f or not f.filename:
            continue
        try:
            if f.filename.endswith('.zip'):
                # Zip bundle import with zip-bomb bounds (SEC-C3)
                with zipfile.ZipFile(f, 'r') as z:
                    infos = z.infolist()
                    if len(infos) > MAX_MEDIA_ZIP_MEMBERS:
                        raise ValueError(f"Media zip exceeds max entries ({len(infos)} > {MAX_MEDIA_ZIP_MEMBERS})")
                    total_uncompressed = sum(i.file_size for i in infos)
                    if total_uncompressed > MAX_MEDIA_ZIP_UNCOMPRESSED:
                        raise ValueError(f"Media zip exceeds max uncompressed size ({total_uncompressed} bytes)")
                    for info in infos:
                        name = info.filename
                        if name.startswith('__MACOSX') or name.endswith('/'):
                            continue
                        folder = _sanitize_folder_label(os.path.dirname(name))
                        data = z.read(name)
                        ct = mimetypes.guess_type(name)[0] or 'application/octet-stream'
                        process_file(data, os.path.basename(name), ct, folder)
            else:
                # Single file or webkitdirectory bulk upload
                # Browser sends full relative path in f.filename for dir uploads
                folder = _sanitize_folder_label(os.path.dirname(f.filename))
                base_name = os.path.basename(f.filename)
                # content_type from browser is unreliable for bulk dir uploads — always supplement
                ct = f.content_type or mimetypes.guess_type(f.filename)[0] or 'application/octet-stream'
                process_file(f.read(), base_name, ct, folder)
        except Exception as exc:
            errors.append(f"{f.filename}: {exc}")

    msg = f"Uploaded {uploaded}"
    if skipped:
        msg += f", {skipped} skipped (duplicates)"
    if errors:
        msg += f", {len(errors)} failed"
        for e in errors:
            flash(e, 'error')
    flash(msg)
    return redirect(url_for('media_library'))

@app.route('/media/serve/<path:filename>')
def serve_media(filename):
    try:
        candidate = bejson_safe_join(cms.assets_dir, filename)
    except ValueError:
        abort(404)
    if os.path.isfile(candidate):
        rel = os.path.relpath(candidate, cms.assets_dir)
        return send_from_directory(cms.assets_dir, rel)
    base = secure_filename(os.path.basename(filename))
    if not base:
        abort(404)
    return send_from_directory(cms.assets_dir, base)

@app.route('/media/delete/<filename>', methods=['POST'])
def media_delete(filename):
    if cms.delete_asset(filename):
        flash("Asset deleted")
    return redirect(url_for('media_library'))

# =============================================================================
# CONTENT & CATEGORIES
# =============================================================================

# BUGFIX (2026-08-12, audit L11): categories()/pages() hardcoded
# 'data/category.bejson'/'data/page.bejson' instead of resolving the
# actual current file_path from the manifest - if an entity's on-disk
# filename ever changed (manifest reorganization, schema migration),
# these two routes would silently read a stale/nonexistent file while
# every other route (which goes through MFDBCore.mfdb_core_load_entity)
# would keep working correctly.
def _load_entity_doc_via_manifest(manifest_path: str, entity_name: str) -> dict:
    manifest_rows = MFDBCore.mfdb_core_load_manifest(manifest_path)
    entry = next((r for r in manifest_rows if r["entity_name"] == entity_name), None)
    if not entry:
        raise ValueError(f"Entity '{entity_name}' not found in manifest: {manifest_path}")
    entity_path = os.path.normpath(os.path.join(os.path.dirname(manifest_path), entry["file_path"]))
    return MFDBCore.bejson_core_load_file(entity_path)

@app.route('/categories', methods=['GET', 'POST'])
def categories():
    if request.method == 'POST':
        name = (request.form.get('name') or '').strip()
        raw_slug = (request.form.get('slug') or '').strip().lower()
        slug = re.sub(r'[^a-z0-9_-]+', '-', raw_slug).strip('-')
        desc = (request.form.get('description') or '').strip()
        feed = (request.form.get('feed_type') or 'blog').strip()

        if not name or not slug or slug in ('apps', 'assets', 'css', 'static', 'templates'):
            flash('Invalid category name or reserved/empty slug.')
            return redirect(url_for('categories'))

        existing = MFDBCore.mfdb_core_load_entity(cms.content_manifest, "Category")
        is_update = any(c["category_slug"] == slug for c in existing)

        if is_update:
            cms.update_category(slug, name, desc, feed)
            flash('Category updated')
        else:
            cms.add_category(name, slug, desc, feed)
            flash('Category added successfully')
        return redirect(url_for('categories'))

    cats_doc = _load_entity_doc_via_manifest(cms.content_manifest, "Category")
    f_map = {f["name"].strip(): i for i, f in enumerate(cats_doc.get("Fields", []))}
    return render_template("categories.html", cats_doc=cats_doc, f_map=f_map)

@app.route('/categories/delete/<slug>', methods=['POST'])
def category_delete(slug):
    if slug == "uncategorized":
        flash('Cannot delete the default category.')
    else:
        cms.delete_category(slug)
        flash('Category deleted')
    return redirect(url_for('categories'))

@app.route('/pages')
def pages():
    pages_doc = _load_entity_doc_via_manifest(cms.content_manifest, "Page")
    f_map = {f["name"].strip(): i for i, f in enumerate(pages_doc.get("Fields", []))}
    cats = MFDBCore.mfdb_core_load_entity(cms.content_manifest, "Category")
    cat_lookup = {}
    for c in cats:
        c_uuid = c.get("category_uuid") or ""
        c_slug = c.get("category_slug") or ""
        c_name = c.get("category_name") or ""
        if c_uuid: cat_lookup[c_uuid] = c_name
        if c_slug: cat_lookup[c_slug] = c_name
    return render_template("editor_list.html", pages_doc=pages_doc, f_map=f_map, cat_lookup=cat_lookup)

@app.route('/new')
def new_page():
    p = {
        "page_uuid": "", "title": "", "page_type": "article", 
        "category_fk": "uncategorized", "author_fk": "", 
        "featured_img": "", "html_body": "", "video_url": "", 
        "pdf_url": "", "source_files": []
    }
    return edit_page_view(p)

@app.route('/edit/<uuid>')
def edit_page(uuid):
    page_data = cms.get_full_page_data(uuid)
    if not page_data: return "Page not found", 404
    return edit_page_view(page_data)

@app.route('/widgets/picker')
def widgets_picker():
    """Returns the widget picker modal contents as an HTML fragment for the editor."""
    return render_template("_widget_picker.html", widgets=WIDGETS)

@app.route('/widgets/render/<widget_key>', methods=['POST'])
def widgets_render(widget_key):
    """Renders a widget with submitted form params and returns raw HTML snippet
    (not JSON — the editor JS inserts this directly as text into the textarea)."""
    html = render_widget(widget_key, request.form.to_dict())
    return html, 200, {'Content-Type': 'text/plain; charset=utf-8'}

@app.route('/import', methods=['GET'])
def import_html_index():
    cats = MFDBCore.mfdb_core_load_entity(cms.content_manifest, "Category")
    authors = cms.get_authors()
    return render_template("import_html.html", cats=cats, authors=authors)

@app.route('/import', methods=['POST'])
def import_html_submit():
    import tempfile
    files = request.files.getlist('html_files')
    category = request.form.get('category', '').strip() or 'uncategorized'
    author_uuid = request.form.get('author_uuid', '').strip()

    if not files or not files[0].filename:
        flash('Please select at least one HTML file.')
        return redirect(url_for('import_html_index'))

    success = 0
    errors = []
    for f in files:
        if not f.filename:
            continue
        fname = secure_filename(f.filename)
        if not fname.lower().endswith(('.html', '.htm')):
            errors.append(f"{f.filename}: not an HTML file, skipped")
            continue
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix='.html', delete=False) as tmp:
                tmp.write(f.read())
                tmp_path = tmp.name
            fallback_title = os.path.splitext(fname)[0].replace('_', ' ').replace('-', ' ').strip()
            result = cms.import_html_as_page(tmp_path, category=category, author_uuid=author_uuid, fallback_title=fallback_title)
            if result:
                success += 1
            else:
                errors.append(f"{f.filename}: import failed")
        except Exception as exc:
            errors.append(f"{f.filename}: {exc}")
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    msg = f"Imported {success} page(s)."
    if errors:
        msg += f" {len(errors)} failed."
        for e in errors:
            flash(e)
    flash(msg)
    return redirect(url_for('pages'))

def edit_page_view(p):
    cats = MFDBCore.mfdb_core_load_entity(cms.content_manifest, "Category")
    authors = cms.get_authors()
    assets = cms.get_assets()
    return render_template("editor_main.html", p=p, cats=cats, authors=authors, assets=assets)

@app.route('/save', methods=['POST'])
def save_page():
    uuid_val = (request.form.get('page_uuid') or '').strip()
    title = (request.form.get('title') or '').strip()
    if not title:
        flash("Page title is required.")
        return redirect(url_for('edit_page', uuid=uuid_val) if uuid_val else url_for('new_page'))
    # BUGFIX: an unselected/blank category previously saved as category_fk=""
    # which matches no Category record, silently dropping the page from every
    # feed on the exported site. Fall back to 'uncategorized' like /import does.
    cat = request.form.get('category_fk', '').strip() or 'uncategorized'
    ptype = (request.form.get('page_type') or 'article').strip()
    html_body = request.form.get('html_body')
    if html_body:
        html_body = MFDB_CMS_Manager._sanitize_imported_html(html_body)
    
    content_data = {"html_body": html_body}
    if ptype == 'video':
        v_url = (request.form.get('video_url') or '').strip()
        if v_url and not _is_safe_url(v_url):
            flash("Invalid video URL scheme; page not saved.")
            return redirect(url_for('edit_page', uuid=uuid_val) if uuid_val else url_for('new_page'))
        content_data["video_url"] = v_url
    elif ptype == 'pdf-viewer':
        p_url = (request.form.get('pdf_url') or '').strip()
        if p_url and not _is_safe_url(p_url):
            flash("Invalid PDF URL scheme; page not saved.")
            return redirect(url_for('edit_page', uuid=uuid_val) if uuid_val else url_for('new_page'))
        content_data["pdf_url"] = p_url
    elif ptype == 'source-code':
        source_files_json = request.form.get('source_files_json')
        if source_files_json:
            # BUGFIX (2026-08-12, audit L2): malformed JSON here (e.g. a
            # stray edit to the textarea) previously raised
            # json.JSONDecodeError straight out of the view, returning a
            # raw 500 instead of a usable error.
            try:
                content_data["source_files"] = json.loads(source_files_json)
            except json.JSONDecodeError as exc:
                flash(f"Source Files field is not valid JSON ({exc}); page not saved.")
                return redirect(url_for('edit_page', uuid=uuid_val) if uuid_val else url_for('new_page'))
        else:
            content_data["source_files"] = []
            
    content_data["author_fk"] = request.form.get('author_fk')
    content_data["featured_img"] = request.form.get('featured_img')

    if uuid_val:
        cms.update_page(uuid_val, title, cat, ptype, content_data)
        flash("Page updated successfully")
    else:
        cms.create_page(title, cat, ptype, content_data)
        flash("New page created")
        
    return redirect(url_for('pages'))

@app.route('/pages/delete/<uuid>', methods=['POST'])
def page_delete(uuid):
    cms.delete_page(uuid)
    flash("Page deleted")
    return redirect(url_for('pages'))

# =============================================================================
# APPS & NAVIGATION
# =============================================================================

@app.route('/apps', methods=['GET', 'POST'])
def apps():
    import zipfile
    if request.method == 'POST':
        name = request.form.get('name')
        desc = request.form.get('description')
        cat = request.form.get('category')
        feat_img = request.form.get('featured_img')
        entry = request.form.get('entry_file', 'index.html')
        
        app_file = request.files.get('app_file')
        app_uuid = str(uuid.uuid4())
        app_dir = os.path.join(cms.apps_dir, app_uuid)
        os.makedirs(app_dir, exist_ok=True)

        entry = secure_filename(entry) or 'index.html'
        if not app_file or not app_file.filename:
            shutil.rmtree(app_dir, ignore_errors=True)
            flash("App import rejected: no file uploaded.", "error")
            return redirect(url_for('apps'))
        if app_file:
            fname = secure_filename(app_file.filename)
            if not fname:
                shutil.rmtree(app_dir, ignore_errors=True)
                flash("App import rejected: invalid filename.", "error")
                return redirect(url_for('apps'))
            fpath = os.path.join(app_dir, fname)
            app_file.save(fpath)
            
            if fname.lower().endswith('.zip'):
                MAX_APP_ZIP_MEMBERS = 2000
                MAX_APP_ZIP_UNCOMPRESSED = 200 * 1024 * 1024  # 200MB
                try:
                    with zipfile.ZipFile(fpath, 'r') as z:
                        infos = z.infolist()
                        if len(infos) > MAX_APP_ZIP_MEMBERS:
                            raise ValueError(f"App zip has too many entries ({len(infos)})")
                        total_size = sum(i.file_size for i in infos)
                        if total_size > MAX_APP_ZIP_UNCOMPRESSED:
                            raise ValueError(f"App zip is too large uncompressed ({total_size} bytes)")
                        # LIB-CH-H2 pattern: extract via safe_extract_zip, never raw
                        # extractall() - guards every member against path traversal.
                        safe_extract_zip(z, Path(app_dir))
                    os.remove(fpath)
                    # BUGFIX (2026-08-18, audit NEW-H3): entry_file (line 567)
                    # came straight from the form and was never checked against
                    # what the zip actually contained, then got interpolated raw
                    # into an unescaped iframe src in EXPCMS_Builder.py - a value
                    # like '" onload="alert(1)' or '../../index.html' injects
                    # attributes/paths into every built app page. secure_filename
                    # strips path-traversal/quote characters, and requiring the
                    # result to actually exist in the extracted zip means an
                    # attacker can't point the iframe at an arbitrary path.
                    entry = secure_filename(entry) or "index.html"
                    if not (Path(app_dir) / entry).is_file():
                        os.remove(fpath) if os.path.exists(fpath) else None
                        shutil.rmtree(app_dir, ignore_errors=True)
                        flash(f"App import rejected: entry file '{entry}' not found in zip")
                        return redirect(url_for('apps'))
                except (ValueError, zipfile.BadZipFile) as exc:
                    os.remove(fpath)
                    flash(f"App import rejected: {exc}")
                    return redirect(url_for('apps'))
            else:
                entry = fname
                
        cms.create_app(name, desc, cat, feat_img, entry, app_uuid=app_uuid)
        flash("App imported successfully")
        return redirect(url_for('apps'))

    apps_list = cms.get_apps()
    cats = MFDBCore.mfdb_core_load_entity(cms.content_manifest, "Category")
    assets = cms.get_assets()
    return render_template("apps.html", apps=apps_list, cats=cats, assets=assets)

@app.route('/apps/delete/<uuid>', methods=['POST'])
def app_delete(uuid):
    cms.delete_app(uuid)
    flash("App deleted")
    return redirect(url_for('apps'))

@app.route('/navigation', methods=['GET', 'POST'])
def navigation():
    if request.method == 'POST':
        label = request.form.get('label')
        url = request.form.get('url', '').strip()
        if not _is_safe_url(url):
            flash('Rejected unsafe URL scheme.', 'error')
            return redirect(url_for('navigation'))
        cms.add_nav_link(label, url)
        flash('Navigation link added')
        return redirect(url_for('navigation'))
    
    links = cms.get_nav_links()
    return render_template("navigation.html", links=links)

@app.route('/navigation/delete/<label>', methods=['POST'])
def navigation_delete(label):
    cms.delete_nav_link(label)
    return redirect(url_for('navigation'))

# =============================================================================
# AUTHORS & ADS
# =============================================================================

@app.route('/authors', methods=['GET', 'POST'])
def authors():
    if request.method == 'POST':
        name = request.form.get('name')
        bio = request.form.get('bio')
        img = request.form.get('image_url')
        uuid_val = request.form.get('author_uuid')
        
        if uuid_val:
            cms.update_author(uuid_val, name, bio, img)
            flash('Author updated')
        else:
            cms.add_author(name, bio, img)
            flash('Author added')
        return redirect(url_for('authors'))
    
    authors_list = cms.get_authors()
    assets = cms.get_assets()
    return render_template("authors.html", authors=authors_list, assets=assets)

@app.route('/authors/delete/<uuid>', methods=['POST'])
def author_delete(uuid):
    cms.delete_author(uuid)
    flash("Author deleted")
    return redirect(url_for('authors'))

@app.route('/ads', methods=['GET', 'POST'])
def ads():
    if request.method == 'POST':
        name = request.form.get('name')
        img = request.form.get('image_url')
        link = request.form.get('link_url', '').strip()
        if not _is_safe_url(link):
            flash('Rejected unsafe ad URL scheme.', 'error')
            return redirect(url_for('ads'))
        zone = request.form.get('zone')
        uuid_val = request.form.get('ad_uuid')
        active = request.form.get('active') == 'true'
        
        if uuid_val:
            cms.update_ad(uuid_val, name, img, link, zone, active)
            flash('Ad updated')
        else:
            cms.add_ad(name, img, link, zone, active)
            flash('Ad added')
        return redirect(url_for('ads'))

    ads_list = cms.get_ads()
    assets = cms.get_assets()
    return render_template("ads.html", ads=ads_list, assets=assets)

@app.route('/ads/delete/<uuid>', methods=['POST'])
def ad_delete(uuid):
    cms.delete_ad(uuid)
    flash('Ad deleted')
    return redirect(url_for('ads'))

# =============================================================================
# BUILD & PREVIEW
# =============================================================================

@app.route('/system')
def system_tools():
    return render_template("system.html")

@app.route('/preview/<uuid>')
def preview_page(uuid):
    """Serve a preview of a specific page from the built site.

    BUGFIX (2026-08-12, audit L4): previously glob-scanned every *.html
    under WWW_ROOT and read each one fully into memory looking for a
    substring match on every single request - O(site size) per preview
    click. The page's own record already has everything needed to
    compute its built path directly (same convention EXPCMS_Builder
    uses in _build_page: <www_root>/<category_slug>/<page_slug>/)."""
    page_data = cms.get_full_page_data(uuid)
    if page_data:
        raw_cat = page_data.get("category_fk") or "uncategorized"
        cats = MFDBCore.mfdb_core_load_entity(cms.content_manifest, "Category")
        cat_rec = next((c for c in cats if c.get("category_uuid") == raw_cat or c.get("category_slug") == raw_cat), None)
        cat_slug = (cat_rec.get("category_slug") if cat_rec else raw_cat) or "uncategorized"
        page_slug = page_data.get("slug") or page_data.get("page_slug")
        if page_slug:
            try:
                page_path = bejson_safe_join(WWW_ROOT, cat_slug, page_slug, "index.html")
            except ValueError:
                abort(404)
            if os.path.exists(page_path):
                with open(page_path, encoding='utf-8', errors='replace') as pf:
                    return pf.read(), 200, {'Content-Type': 'text/html'}
    flash(f"Page {uuid} not yet built - run Build Site first.")
    return redirect(url_for('system_tools'))

def _stop_preview_server_internal():
    with _preview_lock:
        if _preview_srv["running"] and _preview_srv["httpd"]:
            _preview_srv["httpd"].shutdown()
            _preview_srv["httpd"].server_close()
            _preview_srv["httpd"] = None
            _preview_srv["running"] = False
            return True
    return False

def _start_preview_server_internal():
    import functools
    with _preview_lock:
        if _preview_srv["running"]:
            return False
        os.makedirs(WWW_ROOT, exist_ok=True)
        class _HardenedPreviewHandler(http.server.SimpleHTTPRequestHandler):
            def end_headers(self):
                self.send_header("X-Content-Type-Options", "nosniff")
                super().end_headers()
            def list_directory(self, path):
                self.send_error(403, "Directory listing disabled")
                return None
        handler = functools.partial(_HardenedPreviewHandler, directory=WWW_ROOT)
        socketserver.TCPServer.allow_reuse_address = True
        preview_host = os.environ.get("EXPCMS_PREVIEW_HOST", "127.0.0.1")
        if preview_host not in ("127.0.0.1", "localhost", "::1"):
            logger.warning(
                "EXPCMS_PREVIEW_HOST=%s exposes the preview server beyond loopback.",
                preview_host,
            )
        httpd = socketserver.TCPServer((preview_host, _preview_srv["port"]), handler)
        _preview_srv["httpd"] = httpd
        _preview_srv["thread"] = threading.Thread(target=httpd.serve_forever, daemon=True)
        _preview_srv["running"] = True
        _preview_srv["thread"].start()
        return True

@app.route('/build', methods=['POST'])
def build_site():
    try:
        from EXPCMS_Builder import EXPCMS_Builder
        builder = EXPCMS_Builder(
            data_root=os.path.join(BASE_DIR, "Data"),
            skel_dir=os.path.join(BASE_DIR, "HTML_Skeletons"),
            output_dir=WWW_ROOT
        )
        builder.build_site()
        flash("Site built successfully!")
        if _preview_srv["running"]:
            _stop_preview_server_internal()
            _start_preview_server_internal()
    except Exception:
        app.logger.exception("Site build failed")
        flash("Build failed - see server log for the full traceback.")
    return redirect(url_for('dashboard'))

@app.route('/preview_srv')
def preview_manager():
    status = _preview_srv["running"]
    _phost = os.environ.get('EXPCMS_PREVIEW_HOST', '127.0.0.1')
    url = f"http://{_phost}:{_preview_srv['port']}"
    return render_template("preview_manager.html", running=status, url=url)

@app.route('/srv/start', methods=['POST'])
def srv_start():
    try:
        if _start_preview_server_internal():
            flash("Preview server started")
    except OSError as exc:
        app.logger.exception("Preview server failed to bind")
        flash(f"Preview server failed to start: {exc}", "error")
    return redirect(url_for('preview_manager'))

@app.route('/srv/stop', methods=['POST'])
def srv_stop():
    if _stop_preview_server_internal():
        flash("Preview server stopped")
    return redirect(url_for('preview_manager'))


# =============================================================================
# BACKUP & CHUNKING
# =============================================================================

@app.route('/backups')
def backups():
    all_backups = chunker.list_backups()
    return render_template("backups.html", backups=all_backups)

@app.route('/backup/create', methods=['POST'])
def backup_create():
    changelog = request.form.get("changelog", "Manual Backup")
    result = chunker.backup_site(changelog=changelog)
    if result["success"]:
        flash(f"Backup created: {result['zip_path']}")
    else:
        flash(f"Backup failed: {result['error']}")
    return redirect(url_for('backups'))

@app.route('/backup/restore', methods=['POST'])
def backup_restore():
    filename = request.form.get("filename")
    result = chunker.restore_site(filename)
    if result["success"]:
        # BUGFIX (2026-08-11, audit M2 follow-up): restore_site() now
        # swaps in a whole new db_global/db_content workspace. Re-mount
        # so locks/in-memory manifests are current, then rebuild the
        # static site so it isn't left showing the pre-restore content.
        try:
            cms.mount_system(force=True)
            from EXPCMS_Builder import EXPCMS_Builder
            builder = EXPCMS_Builder(
                data_root=os.path.join(BASE_DIR, "Data"),
                skel_dir=os.path.join(BASE_DIR, "HTML_Skeletons"),
                output_dir=WWW_ROOT
            )
            builder.build_site()
            flash(result["message"] + " Site rebuilt.")
        except Exception as exc:
            flash(result["message"] + f" (rebuild after restore failed: {exc} - run Build Site manually)")
    else:
        flash(f"Restore failed: {result['error']}")
    return redirect(url_for('backups'))

@app.route('/backup/download/<filename>')
def backup_download(filename):
    return send_from_directory(chunker.backup_dir, filename, as_attachment=True)

def create_app():
    """WSGI application factory for production servers (gunicorn/waitress)."""
    return app

if __name__ == '__main__':
    # SECURITY (2026-08-11, audit finding H1): this app has no
    # authentication anywhere. Previously bound 0.0.0.0 with debug=True,
    # exposing the Werkzeug interactive debugger (arbitrary code
    # execution) to the whole LAN. Now config-driven, defaulting to
    # loopback-only with the debugger off; debug is only ever enabled
    # automatically when the host is loopback.
    _run_host = os.environ.get("EXPCMS_HOST", "127.0.0.1")
    _run_port = int(os.environ.get("EXPCMS_PORT", "5005"))
    _run_debug_env = os.environ.get("EXPCMS_DEBUG")
    if _run_debug_env is not None:
        _run_debug = _run_debug_env.strip().lower() in ("1", "true", "yes")
    else:
        _run_debug = _run_host in ("127.0.0.1", "localhost", "::1")
    if _run_host not in ("127.0.0.1", "localhost", "::1") and not os.environ.get("EXPCMS_ADMIN_TOKEN", "").strip():
        raise RuntimeError(
            "Non-loopback EXPCMS_HOST requires EXPCMS_ADMIN_TOKEN to be set (fail-closed auth policy)."
        )
    if _run_host not in ("127.0.0.1", "localhost", "::1") and _run_debug:
        raise RuntimeError(
            "EXPCMS_DEBUG=1 with non-loopback EXPCMS_HOST is BLOCKED. "
            "The Werkzeug debugger exposes arbitrary code execution to the network. "
            "Set EXPCMS_HOST to 127.0.0.1 or unset EXPCMS_DEBUG."
        )
    app.run(host=_run_host, port=_run_port, debug=_run_debug)
