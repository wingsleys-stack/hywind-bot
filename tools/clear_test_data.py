"""
一次性工具：清除 Google Sheets 的所有測試資料（保留標題行）
執行：python tools/clear_test_data.py
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import gspread
from google.oauth2.service_account import Credentials
from config import GOOGLE_CREDENTIALS_FILE, GOOGLE_SHEETS_ID

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

SHEETS_TO_CLEAR = ["訂單", "付款"]


def clear_sheet(ws):
    all_values = ws.get_all_values()
    if len(all_values) <= 1:
        print(f"  [{ws.title}] 已是空的，略過。")
        return
    rows_to_delete = len(all_values) - 1
    ws.delete_rows(2, rows_to_delete + 1)
    print(f"  [{ws.title}] 已刪除 {rows_to_delete} 行記錄。")


def main():
    print("⚠️  將清除以下分頁的所有資料（標題行保留）：", SHEETS_TO_CLEAR)
    confirm = input("確認輸入 YES 繼續：").strip()
    if confirm != "YES":
        print("已取消。")
        return

    creds = Credentials.from_service_account_file(GOOGLE_CREDENTIALS_FILE, scopes=SCOPES)
    gc = gspread.authorize(creds)
    ss = gc.open_by_key(GOOGLE_SHEETS_ID)

    for sheet_name in SHEETS_TO_CLEAR:
        try:
            ws = ss.worksheet(sheet_name)
            clear_sheet(ws)
        except gspread.WorksheetNotFound:
            print(f"  [{sheet_name}] 分頁不存在，略過。")

    print("\n✅ 完成。可以開始新一輪測試。")


if __name__ == "__main__":
    main()
