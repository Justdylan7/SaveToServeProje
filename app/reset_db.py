from app.database import engine
from app import models

print("Veritabanı sıfırlanıyor...")

# 1. Mevcut tüm tabloları sil (Eski yapıyı temizle)
models.Base.metadata.drop_all(bind=engine)
print("Eski tablolar silindi.")

# 2. Yeni tabloları oluştur (Yeni sütunlarla beraber)
models.Base.metadata.create_all(bind=engine)
print("Yeni tablolar (Siparis, Adres sütunları vs.) oluşturuldu.")

print("İŞLEM TAMAM! Şimdi bu dosyayı kapatıp main.py'yi çalıştırabilirsin.")