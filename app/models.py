from sqlalchemy import Column, Integer, String, Boolean, Float, ForeignKey, DateTime
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    email = Column(String, unique=True, index=True)
    password_hash = Column(String)
    is_restaurant = Column(Boolean, default=False)
    phone = Column(String, nullable=True)
    address = Column(String, nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)

    items = relationship("FoodItem", back_populates="owner")
    orders = relationship("Siparis", back_populates="customer")


class FoodItem(Base):
    __tablename__ = "food_items"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, index=True)
    description = Column(String)
    price = Column(Float)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    owner_id = Column(Integer, ForeignKey("users.id"))
    owner = relationship("User", back_populates="items")

class Ilan(Base):
    __tablename__ = "ilanlar"

    id = Column(Integer, primary_key=True, index=True)
    restoran_adi = Column(String)
    yemek_adi = Column(String)
    eski_fiyat = Column(Float)
    yeni_fiyat = Column(Float)
    resim_url = Column(String, nullable=True)
    aktif = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    current_quantity = Column(Integer, default=10)
class SepetUrunu(Base):
    __tablename__ = "sepet_urunleri"

    id = Column(Integer, primary_key=True, index=True)
    user_email = Column(String)
    ilan_id = Column(Integer, ForeignKey("ilanlar.id"))
    adet = Column(Integer, default=1)
    ilan = relationship("Ilan")

class Siparis(Base):
    __tablename__ = "siparisler"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    total_price = Column(Float)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    status = Column(String, default="Hazırlanıyor") # Hazırlanıyor, Yolda, Teslim Edildi

    customer = relationship("User", back_populates="orders")
    items = relationship("SiparisDetay", back_populates="order")

class SiparisDetay(Base):
    __tablename__ = "siparis_detaylari"

    id = Column(Integer, primary_key=True, index=True)
    siparis_id = Column(Integer, ForeignKey("siparisler.id"))
    yemek_adi = Column(String)     # İlan silinse bile sipariş geçmişinde adı kalsın
    restoran_adi = Column(String)  # Restoran adı kalsın
    fiyat = Column(Float)          # O anki fiyatı kalsın (Zam gelirse etkilenmesin)
    adet = Column(Integer)
    resim_url = Column(String)
    durum = Column(String, default= "Bekliyor")

    order = relationship("Siparis", back_populates="items")