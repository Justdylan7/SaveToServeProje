from app.database import SessionLocal
from app.models import Ilan

# 1. Veritabanı Oturumu Aç
db = SessionLocal()

# 2. Örnek Verileri Hazırla
ilan1 = Ilan(
    restoran_adi="Lezzet Dünyası",
    yemek_adi="Karışık Pizza (Büyük Boy)",
    eski_fiyat=250.0,
    yeni_fiyat=125.0,
    resim_url="pizza.jpg",
    aktif=True
)

ilan2 = Ilan(
    restoran_adi="Yeşil Bahçe",
    yemek_adi="Izgara Tavuk Salata",
    eski_fiyat=180.0,
    yeni_fiyat=90.0,
    resim_url="salata.jpg",
    aktif=True
)

ilan3 = Ilan(
    restoran_adi="Burger House",
    yemek_adi="Double Cheeseburger Menü",
    eski_fiyat=320.0,
    yeni_fiyat=160.0,
    resim_url="burger.jpg",
    aktif=True
)

# 3. Veritabanına Ekle ve Kaydet
try:
    db.add(ilan1)
    db.add(ilan2)
    db.add(ilan3)
    db.commit()
    print("✅ Başarılı: 3 adet ilan veritabanına eklendi!")
except Exception as e:
    print(f"❌ Hata oluştu: {e}")
    db.rollback()
finally:
    db.close()