import os
from datetime import date
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseUpload
from google.oauth2.service_account import Credentials
from config import (
    GOOGLE_CREDENTIALS_FILE,
    GOOGLE_DRIVE_ROOT_FOLDER_ID,
    DRIVE_ROOT_NAME,
    DRIVE_FOLDER_QUOTATIONS,
    DRIVE_FOLDER_INVOICES,
    DRIVE_FOLDER_RECEIPTS,
    DRIVE_EXPENSE_RECEIPTS_FOLDER_ID,
)

SCOPES = ["https://www.googleapis.com/auth/drive"]


def _get_service():
    creds = Credentials.from_service_account_file(GOOGLE_CREDENTIALS_FILE, scopes=SCOPES)
    return build("drive", "v3", credentials=creds)


def _find_or_create_folder(service, name: str, parent_id: str) -> str:
    query = (
        f"name='{name}' and mimeType='application/vnd.google-apps.folder' "
        f"and '{parent_id}' in parents and trashed=false"
    )
    results = service.files().list(q=query, fields="files(id)").execute()
    files = results.get("files", [])
    if files:
        return files[0]["id"]

    metadata = {
        "name": name,
        "mimeType": "application/vnd.google-apps.folder",
        "parents": [parent_id],
    }
    folder = service.files().create(body=metadata, fields="id").execute()
    return folder["id"]


def _get_doc_folder(service, doc_type: str) -> str:
    year = str(date.today().year)
    type_map = {
        "QT": DRIVE_FOLDER_QUOTATIONS,
        "INV": DRIVE_FOLDER_INVOICES,
        "RC": DRIVE_FOLDER_RECEIPTS,
    }
    type_folder_name = type_map.get(doc_type, doc_type)

    root_id = GOOGLE_DRIVE_ROOT_FOLDER_ID
    type_folder_id = _find_or_create_folder(service, type_folder_name, root_id)
    year_folder_id = _find_or_create_folder(service, year, type_folder_id)
    return year_folder_id


def upload_pdf(local_path: str, filename: str, doc_type: str) -> str:
    service = _get_service()
    folder_id = _get_doc_folder(service, doc_type)

    file_metadata = {
        "name": filename,
        "parents": [folder_id],
    }
    media = MediaFileUpload(local_path, mimetype="application/pdf")
    uploaded = service.files().create(
        body=file_metadata,
        media_body=media,
        fields="id,webViewLink",
    ).execute()

    service.permissions().create(
        fileId=uploaded["id"],
        body={"type": "anyone", "role": "reader"},
    ).execute()

    return uploaded.get("webViewLink", "")


def get_folder_link(doc_type: str) -> str:
    service = _get_service()
    folder_id = _get_doc_folder(service, doc_type)
    return f"https://drive.google.com/drive/folders/{folder_id}"


def upload_schedule_html(html_content: str, file_id: str = "") -> str:
    """Upload/overwrite the schedule HTML file. Returns webViewLink.

    Provide file_id (a Drive file pre-created by the user's own account) to avoid
    the service-account storage quota limitation on personal Google Drive.
    """
    import io
    service = _get_service()
    media = MediaIoBaseUpload(io.BytesIO(html_content.encode("utf-8")), mimetype="text/html")

    if file_id:
        # Update an existing user-owned file — quota is charged to the file owner, not the SA
        updated = service.files().update(
            fileId=file_id,
            media_body=media,
            fields="id,webViewLink",
        ).execute()
        try:
            service.permissions().create(
                fileId=file_id,
                body={"type": "anyone", "role": "reader"},
            ).execute()
        except Exception:
            pass
        return updated.get("webViewLink", f"https://drive.google.com/file/d/{file_id}/view")

    # No pre-created file: try create (will fail on personal Drive due to SA quota)
    filename = "海泓龍舟_活動時間表.html"
    query = f"name='{filename}' and '{GOOGLE_DRIVE_ROOT_FOLDER_ID}' in parents and trashed=false"
    results = service.files().list(q=query, fields="files(id)").execute()
    existing = results.get("files", [])
    if existing:
        fid = existing[0]["id"]
        updated = service.files().update(fileId=fid, media_body=media, fields="id,webViewLink").execute()
        return updated.get("webViewLink", "")
    metadata = {"name": filename, "parents": [GOOGLE_DRIVE_ROOT_FOLDER_ID]}
    uploaded = service.files().create(body=metadata, media_body=media, fields="id,webViewLink").execute()
    service.permissions().create(fileId=uploaded["id"], body={"type": "anyone", "role": "reader"}).execute()
    return uploaded.get("webViewLink", "")


def upload_expense_receipt(local_path: str, filename: str) -> str:
    """Upload expense receipt image to 支出單據 folder. Returns webViewLink."""
    service = _get_service()

    folder_id = DRIVE_EXPENSE_RECEIPTS_FOLDER_ID
    if not folder_id:
        # Fall back: create/find a subfolder under the root
        folder_id = _find_or_create_folder(service, "支出單據 Expense Receipts", GOOGLE_DRIVE_ROOT_FOLDER_ID)

    ext = os.path.splitext(filename)[1].lower()
    mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif"}
    mimetype = mime_map.get(ext, "image/jpeg")

    file_metadata = {
        "name": filename,
        "parents": [folder_id],
    }
    media = MediaFileUpload(local_path, mimetype=mimetype)
    uploaded = service.files().create(
        body=file_metadata,
        media_body=media,
        fields="id,webViewLink",
    ).execute()

    service.permissions().create(
        fileId=uploaded["id"],
        body={"type": "anyone", "role": "reader"},
    ).execute()

    return uploaded.get("webViewLink", "")
