import os
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv
from pathlib import Path

# -------------------------------------------------------------
# 1. Bağlantı URL'sini Direkt Olarak Tanımla
# Kullanıcı adı: postgres
# Veritabanı adı: savetoserve
# -------------------------------------------------------------

# !!! BURAYI KESİNLİKLE KENDİ ŞİFRENİZLE DEĞİŞTİRİNİZ !!!
REAL_DATABASE_URL = "postgresql://postgres:1234@localhost/savetoserve"

# 2. Hata Kontrolü (Gerekli kütüphane yüklü mü?)
if "BURAYA_SENIN_POSTGRES_SIFREN" in REAL_DATABASE_URL:
    print("------------------------------------------------------------------")
    print("FATAL HATA: Lütfen database.py dosyasındaki şifreyi (BURAYA_SENIN_POSTGRES_SIFREN) değiştirin!")
    print("------------------------------------------------------------------")
    exit()

# 3. Motoru (Engine) oluştur
engine = create_engine(REAL_DATABASE_URL)

# 4. Oturum (Session) oluşturucu
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 5. Veritabanı modelleri için temel sınıf
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()