from pathlib import Path
from collections.abc import Generator

from sqlalchemy import URL, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

# 1. تحديد مسار مجلد backend
BACKEND_DIR = Path(__file__).resolve().parents[2]

# 2. تحديد مكان حفظ قاعدة البيانات
DATA_DIR = BACKEND_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "payflow.db"

# 3. إعداد رابط الاتصال بـ SQLite
DATABASE_URL = URL.create(
    drivername="sqlite",
    database=str(DB_PATH)
)

# 4. إنشاء محرك الاتصال
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False
)

# 5. تفعيل التحقق من Foreign Keys
@event.listens_for(engine, "connect")
def enable_foreign_keys(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

# 6. إنشاء مصنع جلسات قاعدة البيانات
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False
)

# 7. توفير جلسة لكل طلب يحتاج قاعدة البيانات
def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()