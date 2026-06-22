import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")  # 保留以備用
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = "gemini-3.5-flash"
GEMINI_VISION_MODEL = "gemini-3.5-flash"
GOOGLE_SHEETS_ID = os.getenv("GOOGLE_SHEETS_ID")
GOOGLE_DRIVE_ROOT_FOLDER_ID = os.getenv("GOOGLE_DRIVE_ROOT_FOLDER_ID")
GOOGLE_CREDENTIALS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
WKHTMLTOPDF_PATH = os.getenv("WKHTMLTOPDF_PATH", "/usr/local/bin/wkhtmltopdf")
LOGO_PATH = os.getenv("LOGO_PATH", "assets/logo.png")

_allowed_ids = os.getenv("ALLOWED_TELEGRAM_USER_IDS", "")
ALLOWED_TELEGRAM_USER_IDS = [int(x.strip()) for x in _allowed_ids.split(",") if x.strip()]

_owner_ids = os.getenv("OWNER_IDS", "")
OWNER_IDS = [int(x.strip()) for x in _owner_ids.split(",") if x.strip()]


FIXED_PARTNERS = [
    {
        "org": "W4 Production Limited",
        "phone": "63422289",
        "contact": "Wendy Hui",
        "address": "",
        "email": "",
    },
    {
        "org": "Explore Nature",
        "phone": "46222780",
        "contact": "Stephanie Shum",
        "address": "Unit C 4/F 760 Cheung Sha Wan Road Kowloon Hong Kong",
        "email": "explorenature.hk@gmail.com",
    },
    {
        "org": "Kids Playdate Explore",
        "phone": "60847942",
        "contact": "Agnes Chow",
        "address": "",
        "email": "",
    },
    {
        "org": "童樂園",
        "phone": "69008083",
        "contact": "Kiki",
        "address": "",
        "email": "ceo_kiki@ymail.com",
    },
    {
        "org": "Gogokids Limited",
        "phone": "61811716",
        "contact": "Oliver Chow",
        "address": "",
        "email": "oliver@gogokidshk.com",
    },
]

COMPANY_ZH = "海泓龍舟用品有限公司"
COMPANY_EN = "Hywind Watersport Limited"
COMPANY_PHONE = "6300 1401"
COMPANY_DIRECTOR = "易穎童 執行董事"
COMPANY_ADDRESS = "香港新界荃灣半山街 10-16號, 富華工業大廈 10樓B127室"
COMPANY_EMAIL = "hywind.watersport@gmail.com"
COMPANY_BANK_NAME = "星展016"
COMPANY_BANK_ACCOUNT = "478001740715"
COMPANY_FPS = "116113655"
COMPANY_BANK_HOLDER = "HYWIND WATERSPORT LIMITED"
COMPANY_REG = "2769613"

DOC_PREFIX_WING_QT = "QTWY"
DOC_PREFIX_WING_INV = "INVWY"
DOC_PREFIX_WING_RC = "RECPWY"
DOC_PREFIX_KUEN_QT = "QTKN"
DOC_PREFIX_KUEN_INV = "INVKN"
DOC_PREFIX_KUEN_RC = "RECPKN"

STATUS_PENCIL = "PENCIL"
STATUS_CONFIRMED = "CONFIRMED"
STATUS_DEPOSIT_PAID = "DEPOSIT_PAID"
STATUS_FULLY_PAID = "FULLY_PAID"
STATUS_CANCELLED = "CANCELLED"

STATUS_COLORS = {
    STATUS_PENCIL: "#FFF9C4",
    STATUS_CONFIRMED: "#C8E6C9",
    STATUS_DEPOSIT_PAID: "#FFB74D",
    STATUS_FULLY_PAID: "#388E3C",
    STATUS_CANCELLED: "#9E9E9E",
}

STATUS_LABELS = {
    STATUS_PENCIL: "報價中",
    STATUS_CONFIRMED: "已確認",
    STATUS_DEPOSIT_PAID: "已付訂金",
    STATUS_FULLY_PAID: "已全數付款",
    STATUS_CANCELLED: "已取消",
}

DEFAULT_LOCATION = "沙田體育會水上活動中心, 沙田城門河旁"

DEPOSIT_RATIO = 0.6

INSTRUCTOR_1 = {
    "title": "首席主教練",
    "name": "劉偉權",
    "qualification": "中國香港龍舟總會一級教練",
    "bio": "劉偉權教練為本公司聯合創辦人，2017-18年更代表香港出戰法國龍舟世界錦標賽、泰國龍舟世界錦標賽勇奪一銀兩銅，亦為2015年中文大學學生會龍舟會始創成員兼第二、三屆主席，至今已為本會任教及推廣龍舟至15000人次，包含企業客戶。",
}

INSTRUCTOR_2 = {
    "title": "行政及執行教練",
    "name": "易穎童",
    "qualification": "中國香港龍舟總會一級教練",
    "bio": "易穎童教練為本公司聯合創辦人，2015年中文大學學生會龍舟會始創成員兼第二屆隊長，為親子龍舟體驗班創辦人。",
}

TEAM_INTRO = (
    "由各大專院校龍舟隊及香港龍舟隊代表現役或退役運動員組成, "
    "擁有多年親子班、企業訓練教學經驗, 由海泓培訓, "
    "2023-24年破風成龍計劃更培訓20位合資格龍舟舵手, "
    "教練團隊總人數高達50人"
)

WEATHER_TERMS = [
    "如活動前一小時天文台發出一號風球或以上、黃色、紅色或黑色暴雨警告訊號仍然生效，所有訓練將會取消，並與委託人洽詢安排改期補課。",
    "如遇上雷暴警告、強烈季候風訊號，除非本會提早宣報活動取消，參加者仍需依時報到。如因本會決定提早宣報活動取消，則會安排改期補課。",
    "如非(1)或(2) 所包含之免費改期的安排（指定天氣問題），而委託人因任何原因希望改期，需以每艘龍舟$600之改期費用，改期費用將結算在尾數。",
    "除天文台警告／信號外，如訓練開始首30分鐘活動範圍 15 公里以內出現雷暴/ 城門河艇會因水流風速等原因舉上紅旗，當天活動會取消，並作改期。",
    "基於安全理由，於活動中途遇上任何情況或惡劣天氣，本會有權取消或立即暫停活動、岸上暫避直至安全情況再繼續。",
    "活動一旦進行超過30分鐘，如突然遇上必須暫停直至活動完結的惡劣天氣，本會恕不設退款，望見諒，但如情況許可本會可以順延活動並完成當日課堂。",
]

WEATHER_FOOTNOTES = (
    "*雷暴屬區域性發生，故此天文台發出雷暴警告不等於全港性所有地區出現雷暴／閃電。"
    "本會依據康文署泳池指引，跟據現場環境及天文台即時雷電分佈圖判斷：活動上空15公里有閃電，活動會立即中止並上水暫避或取消開始活動。"
    "**如活動已開始30分鐘，便定義為「活動進行當中」。 "
    "如對本活動詳情有任何爭議，海泓龍舟用品有限公司將保留最終決定權。"
    "基於安全理由，以上所有均是參考資料，海泓龍舟務必以參加者安全為準則作最後判斷。"
    "***任何有關改期之安排將以相方友善協商並獲得共識的情況下解決問題, "
    "本會會優先以改期安排, 而委託人無法改期的情況下要求取消活動, 本會將沒收訂金。"
)

INSURANCE_ITEMS = [
    {
        "title": "龍舟水上活動意外傷亡保險",
        "desc": "本活動受有關保險公司承保3歲至65歲參加者之意外傷亡保險,詳情請參閱附件(如需要可附上)。",
    },
    {
        "title": "第三者公眾責任保",
        "desc": "本活動受有關保險公司承保第三者公眾責任保（水上）, 詳情請參閱附件(如需要可附上)。",
    },
]

_WATER_LOCATION = (
    "沙田體育會水上活動中心 - 沙田安景街51號51E區（碧濤花園3期附近），"
    "提供場地儲物櫃、沖身設備、更衣室、廁所、小賣部等等。"
)

_SCHOOL_PROGRAM = (
    "每節流程如下：\n"
    "一、簡介端午節起源\n"
    "二、簡介龍舟運動文化習俗\n"
    "三、介紹盪槳池、龍舟划船動作\n"
    "四、教練示範\n"
    "五、小朋友試玩，教練指導\n"
    "六、幼兒比賽／小挑戰、拍照打卡"
)

COURSE_TYPES = {
    "親子龍舟體驗": {
        "label": "👨‍👩‍👧 親子龍舟體驗",
        "inclusions": (
            "*價錢包含裝備如兒童小木槳、助浮衣、舵、船租、龍頭、龍尾、鼓及文化導覽活動及保險\n\n"
            "*每艘龍舟均由3位教練（主教練、副教練、舵手）隨船教授\n\n"
            "*每艘龍舟最多坐20位參加者"
        ),
        "service_details": "",
        "default_location": _WATER_LOCATION,
        "weather_type": "standard",
        "show_insurance": True,
    },
    "企業龍舟體驗": {
        "label": "🏢 企業龍舟體驗",
        "inclusions": (
            "*價錢包含裝備如木槳、助浮衣、舵、船租、龍頭、龍尾、鼓及保險\n\n"
            "*每艘龍舟均由2位教練（主教練、舵手）隨船教授\n\n"
            "*每艘龍舟最多坐20位參加者"
        ),
        "service_details": "",
        "default_location": _WATER_LOCATION,
        "weather_type": "standard",
        "show_insurance": True,
    },
    "企業龍舟訓練": {
        "label": "🏢 企業龍舟訓練",
        "inclusions": (
            "*價錢包含裝備如木槳、助浮衣、舵、船租及保險\n\n"
            "*每艘龍舟均由2位教練（主教練、舵手）隨船教授\n\n"
            "*每艘龍舟最多坐20位參加者"
        ),
        "service_details": "",
        "default_location": _WATER_LOCATION,
        "weather_type": "standard",
        "show_insurance": True,
    },
    "青少年龍舟體驗": {
        "label": "🧒 青少年龍舟體驗",
        "inclusions": (
            "*價錢包含裝備如木槳、助浮衣、舵、船租及保險\n\n"
            "*每艘龍舟均由2位教練（主教練、舵手）隨船教授\n\n"
            "*每艘龍舟最多坐20位參加者"
        ),
        "service_details": "",
        "default_location": _WATER_LOCATION,
        "weather_type": "standard",
        "show_insurance": True,
    },
    "青少年龍舟訓練": {
        "label": "🧒 青少年龍舟訓練",
        "inclusions": (
            "*價錢包含裝備如木槳、助浮衣、舵、船租及保險\n\n"
            "*每艘龍舟均由2位教練（主教練、舵手）隨船教授\n\n"
            "*每艘龍舟最多坐20位參加者"
        ),
        "service_details": "",
        "default_location": _WATER_LOCATION,
        "weather_type": "standard",
        "show_insurance": True,
    },
    "到校盪槳池體驗": {
        "label": "🏫 到校盪槳池體驗",
        "inclusions": (
            "*價錢包含龍舟盪槳池、兒童木槳、抽水電揼、教練及所需運輸費用。\n"
            "需由校方提供出水龍頭及水源"
        ),
        "service_details": _SCHOOL_PROGRAM,
        "default_location": "貴校活動地點",
        "weather_type": "school",
        "show_insurance": False,
    },
}

SHEETS_ORDERS = "訂單"
SHEETS_PAYMENTS = "付款"
SHEETS_CLIENTS = "客戶"
SHEETS_SETTINGS = "設定"
SHEETS_SCHEDULE = "時間表"

DRIVE_FOLDER_QUOTATIONS = "報價單 Quotations"
DRIVE_FOLDER_INVOICES = "發票 Invoices"
DRIVE_FOLDER_RECEIPTS = "收據 Receipts"
DRIVE_ROOT_NAME = "海泓龍舟"

SHEETS_EXPENSES = "支出"

EXPENSE_CATEGORIES = [
    "保險", "倉租", "教練費", "龍舟租用",
    "行政費用", "器材耗材", "推廣費用", "其他"
]

EXPENSE_TYPES = ["公司支出", "報銷"]

EXPENSE_PAYERS = ["Wing", "Kuen", "其他"]

DRIVE_EXPENSE_RECEIPTS_FOLDER_ID = os.getenv("GOOGLE_DRIVE_EXPENSE_RECEIPTS", "")
GOOGLE_DRIVE_SCHEDULE_FILE_ID = os.getenv("GOOGLE_DRIVE_SCHEDULE_FILE_ID", "")

AUDITOR_CATEGORY_MAP = {
    "保險": "Administrative expense",
    "倉租": "Administrative expense",
    "教練費": "Service expense - Salary of coach",
    "龍舟租用": "Service expense - rental expense of dragon boat",
    "行政費用": "Administrative expense",
    "器材耗材": "Administrative expense",
    "推廣費用": "Promotion expense",
    "其他": "Administrative expense",
}
