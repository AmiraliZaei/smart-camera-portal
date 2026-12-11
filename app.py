import os
import uuid
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash
)

from werkzeug.security import check_password_hash
from supabase import create_client


app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "CHANGE_THIS_SECRET_BEFORE_DEPLOYING"
)

app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_SERVICE_ROLE_KEY = os.environ.get(
    "SUPABASE_SERVICE_ROLE_KEY", ""
)
SUPABASE_BUCKET = os.environ.get(
    "SUPABASE_BUCKET", "camera-photos"
)

ADMIN_PASSWORD_HASH = os.environ.get(
    "ADMIN_PASSWORD_HASH", ""
).strip()


supabase = None

if SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY:
    supabase = create_client(
        SUPABASE_URL,
        SUPABASE_SERVICE_ROLE_KEY
    )


ALLOWED_MIMES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp"
}


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin_logged_in"):
            return redirect(url_for("login"))

        return fn(*args, **kwargs)

    return wrapper


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = (
        "strict-origin-when-cross-origin"
    )
    response.headers["Permissions-Policy"] = "camera=(self)"

    return response


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/health")
def health():
    return {
        "status": "ok",
        "storage_configured": bool(supabase)
    }


@app.route("/upload", methods=["POST"])
def upload():

    if not supabase:
        return {
            "ok": False,
            "error": "فضای ذخیره‌سازی تنظیم نشده است."
        }, 503

    photo = request.files.get("photo")

    if not photo or not photo.filename:
        return {
            "ok": False,
            "error": "فایلی دریافت نشد."
        }, 400

    mime = photo.mimetype

    if mime not in ALLOWED_MIMES:
        return {
            "ok": False,
            "error": "فقط JPG، PNG و WEBP مجاز هستند."
        }, 415

    data = photo.read()

    if not data or len(data) > 8 * 1024 * 1024:
        return {
            "ok": False,
            "error": "حجم عکس نامعتبر است."
        }, 413

    signatures = {
        "image/jpeg": data.startswith(b"\xff\xd8\xff"),
        "image/png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/webp": (
            len(data) > 12
            and data[:4] == b"RIFF"
            and data[8:12] == b"WEBP"
        )
    }

    if not signatures.get(mime, False):
        return {
            "ok": False,
            "error": "محتوای فایل با نوع تصویر هم‌خوانی ندارد."
        }, 415

    object_name = (
        f"{uuid.uuid4().hex}{ALLOWED_MIMES[mime]}"
    )

    try:
        supabase.storage.from_(SUPABASE_BUCKET).upload(
            path=object_name,
            file=data,
            file_options={
                "content-type": mime,
                "upsert": "false"
            }
        )

    except Exception:
        app.logger.exception("Supabase upload failed")

        return {
            "ok": False,
            "error": "ذخیره عکس انجام نشد."
        }, 502

    return {
        "ok": True,
        "message": "عکس با موفقیت ذخیره شد."
    }


@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        password = request.form.get("password", "")

        configured = bool(ADMIN_PASSWORD_HASH)
        matched = False

        if configured:
            try:
                matched = check_password_hash(
                    ADMIN_PASSWORD_HASH,
                    password
                )

            except Exception:
                app.logger.exception(
                    "ADMIN_PASSWORD_HASH is invalid"
                )

        app.logger.info(
            "LOGIN DEBUG: configured=%s, matched=%s",
            configured,
            matched
        )

        if matched:
            session.clear()
            session["admin_logged_in"] = True

            return redirect(url_for("gallery"))

        flash("رمز عبور اشتباه است.")

    return render_template("login.html")


@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("index"))


@app.route("/gallery")
@admin_required
def gallery():

    if not supabase:
        flash("اتصال Supabase تنظیم نشده است.")

        return render_template(
            "gallery.html",
            photos=[]
        )

    try:
        items = supabase.storage.from_(SUPABASE_BUCKET).list()

        photos = []

        for item in sorted(
            items,
            key=lambda x: x.get("created_at", ""),
            reverse=True
        ):

            name = item.get("name")

            if not name or name.startswith("."):
                continue

            try:
                signed = supabase.storage.from_(
                    SUPABASE_BUCKET
                ).create_signed_url(name, 3600)

                url = (
                    signed.get("signedURL")
                    or signed.get("signedUrl")
                    or signed.get("signed_url")
                )

                if url:
                    photos.append({
                        "name": name,
                        "url": url
                    })

            except Exception:
                app.logger.exception(
                    "Could not sign image URL"
                )

        return render_template(
            "gallery.html",
            photos=photos
        )

    except Exception:
        app.logger.exception("Supabase list failed")

        flash("دریافت فهرست عکس‌ها ناموفق بود.")

        return render_template(
            "gallery.html",
            photos=[]
        )


@app.route(
    "/delete/<path:object_name>",
    methods=["POST"]
)
@admin_required
def delete_photo(object_name):

    if not supabase:
        flash("فضای ذخیره‌سازی در دسترس نیست.")

        return redirect(url_for("gallery"))

    try:
        supabase.storage.from_(
            SUPABASE_BUCKET
        ).remove([object_name])

        flash("عکس حذف شد.")

    except Exception:
        app.logger.exception("Delete failed")

        flash("حذف عکس انجام نشد.")

    return redirect(url_for("gallery"))


@app.errorhandler(413)
def too_large(_):

    return {
        "ok": False,
        "error": "حجم فایل بیشتر از ۸ مگابایت است."
    }, 413


if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
