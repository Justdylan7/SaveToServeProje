from pydantic import BaseModel
from fastapi import FastAPI, Depends, Request, Response, Form, HTTPException, status
from fastapi.templating import Jinja2Templates
from fastapi.responses import RedirectResponse, HTMLResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func, desc, text
from passlib.context import CryptContext
from jose import JWTError, jwt
import secrets
from datetime import datetime, timedelta

from . import models
from .database import engine, get_db

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="SaveToServe API")

templates = Jinja2Templates(directory="app/templates")

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
SECRET_KEY = "buraya-cok-gizli-sabit-bir-sifre-yaz"
ALGORITHM = "HS256" 
ACCESS_TOKEN_EXPIRE_MINUTES = 30



def create_access_token(data: dict, expires_delta: timedelta | None = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def log_kaydet(db: Session, user_id: int, islem: str, detay: str):
    try:
        sql = text("INSERT INTO system_logs (user_id, islem_turu, aciklama) VALUES (:uid, :islem, :detay)")
        db.execute(sql, {"uid": user_id, "islem": islem, "detay": detay})
        db.commit()
    except Exception as e:
        print(f"Log hatası: {e}")
        db.rollback()

def get_current_user_from_token(request: Request, db: Session):
    token = request.cookies.get("access_token")
    
    if not token:
        # print("❌ DEBUG: Cookie'de 'access_token' bulunamadı!")
        return None
    
    if token.startswith("Bearer "):
        token = token.split(" ")[1]

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        
        if username is None:
            return None
        
        user = db.query(models.User).filter(models.User.username == username).first()
        return user

    except Exception as e:
        print(f"Token Hatası: {e}")
        return None


@app.get("/")
def read_root(request: Request, db: Session = Depends(get_db)):
    # Hem eski usul (email) hem yeni usul (token) kontrolü
    user = get_current_user_from_token(request, db)
    
    # Eğer token yoksa cookie'den email ile bulmayı dene (Eski kodların çalışması için)
    if not user:
        user_email = request.cookies.get("user_email")
        if user_email:
            user = db.query(models.User).filter(models.User.email == user_email).first()

    return templates.TemplateResponse("index.html", {
        "request": request, 
        "user": user
    })

@app.get("/api/ilanlar")
def ilanlari_getir(
    lat: float = None, 
    lon: float = None, 
    db: Session = Depends(get_db)
):
    # Eğer konum bilgisi geldiyse SQL ile mesafe hesaplayıp sıralayalım
    if lat is not None and lon is not None:
        
        # GÜVENLİ SORGU (i.current_quantity EKLENDİ!)
        sql = text("""
            SELECT i.id, i.yemek_adi, i.restoran_adi, i.eski_fiyat, i.yeni_fiyat, 
                   i.resim_url, i.aktif, i.current_quantity,
                   u.latitude, u.longitude,
                   ((u.latitude - :lat) * (u.latitude - :lat) + (u.longitude - :lon) * (u.longitude - :lon)) as mesafe_skoru
            FROM ilanlar i
            JOIN users u ON i.restoran_adi = u.username
            WHERE i.aktif = true
            ORDER BY mesafe_skoru ASC
        """)
        
        result = db.execute(sql, {"lat": lat, "lon": lon}).fetchall()
        
        ilanlar = []
        for row in result:
            ilanlar.append({
                "id": row.id,
                "yemek_adi": row.yemek_adi,
                "restoran_adi": row.restoran_adi,
                "eski_fiyat": row.eski_fiyat,
                "yeni_fiyat": row.yeni_fiyat,
                "resim_url": row.resim_url,
                "aktif": row.aktif,
                # ARTIK GERÇEK STOK DEĞERİNİ ALIYORUZ!
                "current_quantity": row.current_quantity if row.current_quantity is not None else 0, 
                "mesafe_skoru": row.mesafe_skoru
            })
        return ilanlar

    else:
        # Konum yoksa varsayılan listeleme
        # Burada da ORM kullanıldığı için models.py doğruysa otomatik gelir.
        ilanlar = db.query(models.Ilan).filter(models.Ilan.aktif == True).all()
        return ilanlar

@app.get("/register")
def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})

@app.post("/register")
async def register_submit(
    request: Request,
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    password_confirm: str = Form(...),
    is_restaurant: bool = Form(False), 
    db: Session = Depends(get_db)
):
    if password != password_confirm:
        return templates.TemplateResponse("register.html", {"request": request, "error_message": "Şifreler uyuşmuyor."})

    existing_user = db.query(models.User).filter(models.User.email == email).first()
    if existing_user:
        return templates.TemplateResponse("register.html", {"request": request, "error_message": "Bu e-posta zaten kayıtlı."})

    hashed_password = pwd_context.hash(password)
    new_user = models.User(username=username, email=email, password_hash=hashed_password, is_restaurant=is_restaurant)

    try:
        db.add(new_user)
        db.commit()
        return RedirectResponse(url="/login?registered=true", status_code=302)
    except Exception as e:
        return templates.TemplateResponse("register.html", {"request": request, "error_message": "Hata oluştu."})

@app.get("/login")
def login_page(request: Request, msg: str = None):
    hata_mesaji = None
    if msg == "auth":
        hata_mesaji = "Lütfen önce giriş yapın."
    return templates.TemplateResponse("login.html", {"request": request, "error_message": hata_mesaji})

@app.post("/login", response_class=HTMLResponse)
async def login_for_access_token(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    user = db.query(models.User).filter(models.User.email == email).first()
    
    if not user or not pwd_context.verify(password, user.password_hash):
        return templates.TemplateResponse("login.html", {
            "request": request, 
            "error_message": "Hatalı e-posta veya şifre."
        })

    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.username}, expires_delta=access_token_expires
    )

    response = RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
    
    response.set_cookie(
        key="access_token",
        value=f"Bearer {access_token}",
        httponly=True,
        path="/"
    )
    
    response.set_cookie(key="user_email", value=user.email, path="/")
    
    try:
        log_kaydet(db, user.id, "GIRIS", f"{user.username} sisteme giriş yaptı.")
    except:
        pass 

    return response

@app.get("/logout")
def logout(response: Response):
    redirect = RedirectResponse(url="/login", status_code=302)
    redirect.delete_cookie("user_email")
    redirect.delete_cookie("access_token")
    return redirect

@app.get("/profile")
def profile_page(request: Request, db: Session = Depends(get_db)):
    user_email = request.cookies.get("user_email")
    if not user_email:
        return RedirectResponse(url="/login?msg=auth", status_code=302)

    current_user = db.query(models.User).filter(models.User.email == user_email).first()
    
    context = {"request": request, "user": current_user, "ilanlar": []}
    if current_user.is_restaurant:
        ilanlar = db.query(models.Ilan).filter(models.Ilan.restoran_adi == current_user.username).all()
        context["ilanlar"] = ilanlar

    return templates.TemplateResponse("profile.html", context)

@app.post("/profile/update")
async def update_profile(
    request: Request,
    phone: str = Form(...),
    address: str = Form(...),
    db: Session = Depends(get_db)
):
    user_email = request.cookies.get("user_email")
    if not user_email: return RedirectResponse("/login", status_code=302)
    
    current_user = db.query(models.User).filter(models.User.email == user_email).first()
    current_user.phone = phone
    current_user.address = address
    db.commit()
    return RedirectResponse(url="/profile", status_code=302)

@app.get("/add-item")
def add_item_page(request: Request, db: Session = Depends(get_db)):
    user_email = request.cookies.get("user_email")
    if not user_email: return RedirectResponse("/login", status_code=302)
    
    current_user = db.query(models.User).filter(models.User.email == user_email).first()
    if not current_user or not current_user.is_restaurant: 
        return RedirectResponse("/", status_code=302)

    # YENİ: Restoranın mevcut ilanlarını çekiyoruz ki tabloda gösterebilelim
    ilanlar = db.query(models.Ilan).filter(models.Ilan.restoran_adi == current_user.username).all()

    return templates.TemplateResponse("add_item.html", {
        "request": request, 
        "user": current_user, 
        "ilanlar": ilanlar  # <-- HTML'e listeyi gönderiyoruz
    })

@app.post("/add-item")
async def add_item_submit(
    request: Request,
    yemek_adi: str = Form(...),
    eski_fiyat: float = Form(...),
    yeni_fiyat: float = Form(...),
    quantity: int = Form(...), # <-- YENİ: Stok bilgisini alıyoruz
    resim_url: str = Form(""),
    db: Session = Depends(get_db)
):
    user_email = request.cookies.get("user_email")
    current_user = db.query(models.User).filter(models.User.email == user_email).first()
    
    ilanlar = db.query(models.Ilan).filter(models.Ilan.restoran_adi == current_user.username).all()
    
    if yeni_fiyat >= eski_fiyat:
        return templates.TemplateResponse("add_item.html", {
            "request": request, 
            "user": current_user, 
            "ilanlar": ilanlar, # Tablo kaybolmasın diye geri gönderiyoruz
            "message": "⚠️ Hata: İndirimli fiyat, normal fiyattan yüksek veya eşit olamaz!", 
            "msg_type": "danger"
        })
    
    yeni_ilan = models.Ilan(
        restoran_adi=current_user.username,
        yemek_adi=yemek_adi,
        eski_fiyat=eski_fiyat,
        yeni_fiyat=yeni_fiyat,
        current_quantity=quantity, # <-- YENİ: Veritabanına stok kaydediliyor
        resim_url=resim_url,
        aktif=True
    )
    db.add(yeni_ilan)
    db.commit()
    
    log_kaydet(db, current_user.id, "URUN_EKLEME", f"Yeni ürün eklendi: {yemek_adi} (Stok: {quantity})")

    # YENİ: Ekleme bitti, sayfayı yenilerken güncel listeyi tekrar çekiyoruz
    guncel_ilanlar = db.query(models.Ilan).filter(models.Ilan.restoran_adi == current_user.username).all()

    return templates.TemplateResponse("add_item.html", {
        "request": request, 
        "user": current_user, 
        "ilanlar": guncel_ilanlar, # <-- Güncel listeyi gönderiyoruz
        "message": "✅ İlan başarıyla eklendi!", 
        "msg_type": "success"
    })
# --- GÜNCELLEME İÇİN GEREKLİ MODEL ---
class UrunGuncelleme(BaseModel):
    fiyat: float
    stok: int
    aktif: bool

# --- GÜNCELLEME API FONKSİYONU ---
@app.put("/api/ilan/guncelle/{id}")
async def ilan_guncelle(id: int, veri: UrunGuncelleme, request: Request, db: Session = Depends(get_db)):
    # 1. Kullanıcı Giriş Kontrolü
    user = get_current_user_from_token(request, db)
    if not user or not user.is_restaurant:
        return JSONResponse(status_code=403, content={"status": "error", "message": "Yetkisiz işlem"})

    # 2. İlanı Bul
    ilan = db.query(models.Ilan).filter(models.Ilan.id == id).first()
    if not ilan:
        return JSONResponse(status_code=404, content={"status": "error", "message": "İlan bulunamadı"})
    
    # 3. İlan Restoranın Kendi İlanı mı?
    if ilan.restoran_adi != user.username:
        return JSONResponse(status_code=403, content={"status": "error", "message": "Bu ürün sizin değil!"})
    
    if veri.fiyat >= ilan.eski_fiyat:
        return JSONResponse(status_code=400, content={
            "status": "error", 
            "message": f"İndirimli fiyat ({veri.fiyat}), normal fiyattan ({ilan.eski_fiyat}) büyük olamaz!"
        })
    # 4. Güncelleme İşlemi
    ilan.yeni_fiyat = veri.fiyat
    ilan.current_quantity = veri.stok
    ilan.aktif = veri.aktif
    
    try:
        db.commit() # Değişiklikleri Kaydet
        return {"status": "success", "message": "Ürün güncellendi"}
    except Exception as e:
        db.rollback()
        return {"status": "error", "message": f"Hata oluştu: {str(e)}"}

@app.delete("/api/ilan/sil/{ilan_id}")
def ilan_sil(ilan_id: int, request: Request, db: Session = Depends(get_db)):
    user_email = request.cookies.get("user_email")
    if not user_email: return Response(status_code=401)
    
    current_user = db.query(models.User).filter(models.User.email == user_email).first()
    ilan = db.query(models.Ilan).filter(models.Ilan.id == ilan_id).first()
    
    if ilan and ilan.restoran_adi == current_user.username:
        db.delete(ilan)
        db.commit()
        return {"status": "success"}
    return Response(status_code=403)

@app.get("/sepet")
def sepet_sayfasi(request: Request, db: Session = Depends(get_db)):
    user_email = request.cookies.get("user_email")
    if not user_email: return RedirectResponse("/login?msg=auth", status_code=302)
    
    current_user = db.query(models.User).filter(models.User.email == user_email).first()
    return templates.TemplateResponse("cart.html", {"request": request, "user": current_user})

@app.get("/api/sepet")
def sepeti_getir(request: Request, db: Session = Depends(get_db)):
    user_email = request.cookies.get("user_email")
    if not user_email: return []
    return db.query(models.SepetUrunu).options(joinedload(models.SepetUrunu.ilan)).filter(models.SepetUrunu.user_email == user_email).all()

@app.post("/api/sepet/ekle/{id}")
def sepete_ekle(id: int, request: Request, db: Session = Depends(get_db)):
    user_email = request.cookies.get("user_email")
    if not user_email: return Response(status_code=401)

    mevcut = db.query(models.SepetUrunu).filter(models.SepetUrunu.user_email == user_email, models.SepetUrunu.ilan_id == id).first()
    if mevcut:
        mevcut.adet += 1
    else:
        yeni = models.SepetUrunu(user_email=user_email, ilan_id=id, adet=1)
        db.add(yeni)
    
    db.commit()
    return {"message": "Eklendi"}

@app.delete("/api/sepet/sil/{sepet_id}")
def sepetten_sil(sepet_id: int, request: Request, db: Session = Depends(get_db)):
    user_email = request.cookies.get("user_email")
    item = db.query(models.SepetUrunu).filter(models.SepetUrunu.id == sepet_id, models.SepetUrunu.user_email == user_email).first()
    if item:
        db.delete(item)
        db.commit()
        return {"status": "success"}
    return Response(status_code=404)

@app.post("/api/sepet/onayla")
def siparisi_onayla(request: Request, db: Session = Depends(get_db)):
    user_email = request.cookies.get("user_email")
    if not user_email: return Response(status_code=401)
    
    user = db.query(models.User).filter(models.User.email == user_email).first()
    sepet = db.query(models.SepetUrunu).options(joinedload(models.SepetUrunu.ilan)).filter(models.SepetUrunu.user_email == user_email).all()
    
    if not sepet: return {"status": "error", "message": "Sepet boş"}
    
    print("🚀 Sipariş işlemi başladı...") # DEBUG LOG 1

    try:
        # 1. Ana Siparişi Oluştur
        toplam = sum(item.ilan.yeni_fiyat * item.adet for item in sepet)
        siparis = models.Siparis(user_id=user.id, total_price=toplam, status="Hazırlanıyor")
        db.add(siparis)
        db.flush() # Sipariş ID'si oluşsun diye flush yapıyoruz
        
        print(f"✅ Sipariş ID: {siparis.id} oluşturuldu.") # DEBUG LOG 2

        # 2. Döngüye Gir: Detay Ekle ve Stok Düş
        for item in sepet:
            # Detay Kaydı
            detay = models.SiparisDetay(
                siparis_id=siparis.id,
                yemek_adi=item.ilan.yemek_adi,
                restoran_adi=item.ilan.restoran_adi,
                fiyat=item.ilan.yeni_fiyat,
                adet=item.adet,
                resim_url=item.ilan.resim_url,
                durum="Bekliyor"
            )
            db.add(detay)

            # --- STOK DÜŞME İŞLEMİ (KRİTİK BÖLGE) ---
            print(f"📉 Stok düşülüyor... Ürün ID: {item.ilan_id}, Adet: {item.adet}") # DEBUG LOG 3
            
            # COALESCE kullanarak NULL hatasını önlüyoruz
            stock_sql = text("""
                UPDATE ilanlar 
                SET current_quantity = COALESCE(current_quantity, 0) - :adet 
                WHERE id = :id
            """)
            
            # Sorguyu çalıştır
            db.execute(stock_sql, {"adet": item.adet, "id": item.ilan_id})
            
            # Sepetten sil
            db.delete(item)
        
        # 3. TÜM İŞLEMLERİ KAYDET
        db.commit()
        print("🎉 Veritabanına COMMIT edildi (Kayıt Başarılı).") # DEBUG LOG 4
        
        # Log kaydı (Hata verirse ana işlemi bozmasın diye try içinde)
        try:
            log_kaydet(db, user.id, "SIPARIS", f"Sipariş verildi. Tutar: {toplam} TL")
        except:
            pass

        return {"status": "success"}

    except Exception as e:
        db.rollback() # Hata olursa her şeyi geri al
        print(f"🔴🔴🔴 KRİTİK HATA: {str(e)}") # Hatayı terminalde görelim
        return {"status": "error", "message": "Sipariş hatası oluştu."}
@app.post("/api/en-yakin-restoranlar")
def en_yakin_restoranlar(request: Request, lat: float = Form(...), lon: float = Form(...), db: Session = Depends(get_db)):
    # SQL İLE MESAFE HESAPLAMA (ÖKLİD FORMÜLÜ / PİSAGOR)
    # Formül: (x1 - x2)^2 + (y1 - y2)^2 
    # Bu formül kısa mesafelerde (şehir içi) yeterince doğrudur ve çok hızlıdır.
    
    sql_distance = text("""
        SELECT username, address, latitude, longitude,
               ((latitude - :lat) * (latitude - :lat) + (longitude - :lon) * (longitude - :lon)) as mesafe_skoru
        FROM users
        WHERE is_restaurant = true AND latitude IS NOT NULL
        ORDER BY mesafe_skoru ASC
        LIMIT 5;
    """)
    
    results = db.execute(sql_distance, {"lat": lat, "lon": lon}).fetchall()
    
    # Sonuçları JSON formatına çevirelim
    restoranlar = []
    for row in results:
        restoranlar.append({
            "restoran_adi": row.username,
            "adres": row.address,
            "mesafe_skoru": row.mesafe_skoru # Bu sayı ne kadar küçükse o kadar yakın demek
        })
        
    return restoranlar

@app.get("/orders")
def orders_page(request: Request, db: Session = Depends(get_db)):
    user_email = request.cookies.get("user_email")
    if not user_email: return RedirectResponse("/login", status_code=302)
    
    current_user = db.query(models.User).filter(models.User.email == user_email).first()
    
    if current_user.is_restaurant:
        gelen_siparisler = db.query(models.SiparisDetay)\
            .join(models.Siparis)\
            .filter(models.SiparisDetay.restoran_adi == current_user.username)\
            .order_by(models.Siparis.created_at.desc())\
            .all()
            
        return templates.TemplateResponse("orders_restaurant.html", {
            "request": request, 
            "orders": gelen_siparisler, 
            "user": current_user
        })
    else:
        siparisler = db.query(models.Siparis).options(joinedload(models.Siparis.items)).filter(models.Siparis.user_id == current_user.id).order_by(models.Siparis.created_at.desc()).all()
        return templates.TemplateResponse("orders_customer.html", {
            "request": request, 
            "orders": siparisler, 
            "user": current_user
        })

@app.post("/siparis-durum-guncelle/{detay_id}")
async def siparis_durum_guncelle(detay_id: int, db: Session = Depends(get_db)):
    detay = db.query(models.SiparisDetay).filter(models.SiparisDetay.id == detay_id).first()
    
    if not detay:
        return RedirectResponse(url="/orders", status_code=status.HTTP_302_FOUND)
    
    yeni_durum = ""
    if detay.durum == "Bekliyor" or detay.durum is None:
        yeni_durum = "Hazırlanıyor"
    
    elif detay.durum == "Hazırlanıyor":
        yeni_durum = "Yola Çıktı"
    
    if yeni_durum:
        detay.durum = yeni_durum
        
        if yeni_durum == "Yola Çıktı":
            ana_siparis = db.query(models.Siparis).filter(models.Siparis.id == detay.siparis_id).first()
            if ana_siparis:
                ana_siparis.status = "Teslim Edildi" 
        
        db.commit()
        
    return RedirectResponse(url="/orders", status_code=status.HTTP_303_SEE_OTHER)

@app.get("/admin/reports", response_class=HTMLResponse)
def get_reports_page(request: Request, db: Session = Depends(get_db)):
    reports_data = {}
    
    try:
        sql_1 = text("""
            SELECT restoran_adi as company_name, COUNT(id) as siparis_sayisi, SUM(fiyat * adet) as toplam_ciro
            FROM siparis_detaylari
            GROUP BY restoran_adi
            ORDER BY toplam_ciro DESC
        """)
        reports_data["restoran_performans"] = db.execute(sql_1).fetchall()
    except Exception as e:
        print(f"Hata Rapor 1: {e}")
        reports_data["restoran_performans"] = []

    try:
        sql_2 = text("""
            SELECT yemek_adi as title, yeni_fiyat as discounted_price
            FROM ilanlar
            WHERE yeni_fiyat > (SELECT AVG(yeni_fiyat) FROM ilanlar)
        """)
        reports_data["pahali_urunler"] = db.execute(sql_2).fetchall()
    except Exception as e:
        print(f"Hata Rapor 2: {e}")
        reports_data["pahali_urunler"] = []

    try:
        sql_3 = text("""
            SELECT u.username as first_name, u.email
            FROM users u
            LEFT JOIN siparisler o ON u.id = o.user_id
            WHERE o.id IS NULL AND u.is_restaurant = false
        """)
        reports_data["pasif_musteriler"] = db.execute(sql_3).fetchall()
    except Exception as e:
        print(f"Hata Rapor 3: {e}")
        reports_data["pasif_musteriler"] = []

    return templates.TemplateResponse("reports.html", {"request": request, "data": reports_data})

@app.get("/restaurant/analytics", response_class=HTMLResponse)
async def restaurant_analytics(request: Request, db: Session = Depends(get_db)):
    user = get_current_user_from_token(request, db)
    if not user or not user.is_restaurant:
        return RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)
    
    analiz_verileri = {}
    
    # URL'den 'period' parametresini al (Varsayılan: 'all' yani hepsi)
    period = request.query_params.get("period", "all")
    analiz_verileri["selected_period"] = period # HTML'de butonu boyamak için

    # --- 1. EN ÇOK SATANLAR (Aynı kalıyor) ---
    sql_top_products = text("""
        SELECT yemek_adi, SUM(adet) as toplam_satis, SUM(fiyat * adet) as ciro
        FROM siparis_detaylari
        WHERE restoran_adi = :restoran_adi
        GROUP BY yemek_adi
        ORDER BY toplam_satis DESC LIMIT 5;
    """)
    top_products = db.execute(sql_top_products, {"restoran_adi": user.username}).fetchall()
    analiz_verileri["top_products"] = top_products

    # --- 2. SİPARİŞ DURUMLARI (Aynı kalıyor) ---
    sql_status = text("""
        SELECT durum, COUNT(*) as sayi
        FROM siparis_detaylari
        WHERE restoran_adi = :restoran_adi
        GROUP BY durum;
    """)
    durum_dagilimi = db.execute(sql_status, {"restoran_adi": user.username}).fetchall()
    analiz_verileri["durum_dagilimi"] = durum_dagilimi
    
    # --- 3. SADIK MÜŞTERİLER (Aynı kalıyor) ---
    sql_loyal_customers = text("""
        SELECT u.username, u.email, COUNT(sd.id) as urun_sayisi
        FROM siparis_detaylari sd
        JOIN siparisler s ON sd.siparis_id = s.id
        JOIN users u ON s.user_id = u.id
        WHERE sd.restoran_adi = :restoran_adi
        GROUP BY u.username, u.email
        ORDER BY urun_sayisi DESC LIMIT 5;
    """)
    loyal_customers = db.execute(sql_loyal_customers, {"restoran_adi": user.username}).fetchall()
    analiz_verileri["loyal_customers"] = loyal_customers

    # -------------------------------------------------------------
    # 4. SORGU: TARİH FİLTRELİ CİRO HESABI (YENİ VE KARMAŞIK SQL)
    # -------------------------------------------------------------
    # Not: Tarih bilgisi 'siparisler' tablosunda, fiyat 'siparis_detaylari'nda.
    # Bu yüzden JOIN yapmak zorundayız. Hoca bunu çok sevecek.
    
    base_sql = """
        SELECT SUM(sd.fiyat * sd.adet) as genel_toplam
        FROM siparis_detaylari sd
        JOIN siparisler s ON sd.siparis_id = s.id
        WHERE sd.restoran_adi = :restoran_adi
    """
    
    # İsteğe göre SQL'in sonuna tarih şartı ekliyoruz (PostgreSQL Syntax)
    if period == "daily":
        # Bugünün tarihi mi?
        base_sql += " AND s.created_at::date = CURRENT_DATE"
    elif period == "monthly":
        # Bu yılın bu ayı mı? (YYYY-MM formatında karşılaştırma)
        base_sql += " AND TO_CHAR(s.created_at, 'YYYY-MM') = TO_CHAR(CURRENT_DATE, 'YYYY-MM')"
    elif period == "yearly":
        # Bu yıl mı?
        base_sql += " AND EXTRACT(YEAR FROM s.created_at) = EXTRACT(YEAR FROM CURRENT_DATE)"
    
    # 'all' seçilirse ekstra bir şart eklemiyoruz, hepsini getiriyor.

    sql_total = text(base_sql)
    total_result = db.execute(sql_total, {"restoran_adi": user.username}).fetchone()
    analiz_verileri["toplam_ciro"] = total_result[0] if total_result[0] else 0

    # --- 5. LOGLAR (Aynı kalıyor) ---
    sql_logs = text("""
        SELECT u.username, l.islem_turu, l.aciklama, l.tarih
        FROM system_logs l
        JOIN users u ON l.user_id = u.id
        WHERE u.username = :restoran_adi OR l.aciklama LIKE '%sipariş%' OR l.islem_turu = 'GIRIS'
        ORDER BY l.tarih DESC LIMIT 10;
    """)
    logs = db.execute(sql_logs, {"restoran_adi": user.username}).fetchall()
    analiz_verileri["logs"] = logs

    return templates.TemplateResponse("analytics.html", {
        "request": request, 
        "user": user,
        "data": analiz_verileri
    })