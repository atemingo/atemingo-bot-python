# Atemingo Discord Bot

TikTok topluluğu için sunucu kurulum botu (roller, kanallar, kilitler, self-rol butonları) ve sunucu koruması (anti-raid, anti-spam).

## Özellikler

- `/setup_server` — Sunucudaki tüm kanalları, kategorileri ve silinebilir rolleri siler, sonra her şeyi sıfırdan oluşturur. Komutu çalıştırdığın kanal kalır ve `#finish` olarak yeniden adlandırılır. Bot'un rolünden yüksek roller ve bot rolleri silinemez, onlar kalır.
- `/lock` ve `/unlock` — Bir kanalı kilitler / orijinal izinlerine geri döndürür.
- `/lockall` — Şablondaki tüm kanallara kilit izinlerini yeniden uygular (Manage Channels yetkisi gerekir). Kanalı silmeden kilitleri düzeltir. Sadece okunur kanallar: `welcome`, `rules`, `get-roles`, `announcements`, `new-videos`, `live-alerts`, `events`, `giveaways`; herkes `welcome` ve `rules` kanallarını okuyabilir ama yazamaz.
- `/raidmode on|off|status` — Raid modunu açar, kapatır veya durumunu gösterir.
- **Anti-raid** — 30 saniye içinde 8 kişi katılırsa raid modu otomatik açılır (10 dakika). Bu sürede yeni gelenler (staff hariç) atılır ve `#logs` kanalına yazılır.
- **Anti-spam** — Staff olmayan üyelerin mesajları kontrol edilir:
  - 5+ mention → mesaj silinir, 10 dk timeout
  - Discord davet linki (`discord.gg/x`, `discord.com/invite/x`, `dsc.gg/x`, `discord.me/x`, `discord.io/x`, `invite.gg/x`, `dis.gd/x`, kısa hali `.gg/x`) → mesaj silinir, 1 saat timeout
  - Diğer tüm linkler (http/https, `www.`, `site.com`, TikTok, YouTube, Instagram, X/Twitter, Twitch, Telegram, Snapchat, Facebook, Reddit, kısaltıcılar gibi `bit.ly`, `youtu.be`, `t.me`, `rb.gy`) → mesaj silinir, 10 dk timeout. İzin verilecek siteler `bot.py` içindeki `ALLOWED_LINK_DOMAINS` listesine eklenir (örnek: `("tiktok.com", "youtube.com")`).
  - Tek başına `/krypton` yakalanamaz; bu Discord'un slash komutudur, normal yazıdan ayırt edilemez.
  - 5 saniyede 6 mesaj veya aynı mesajı 4 kez tekrar → mesaj silinir, 5 dk timeout
  - Tüm olaylar `#logs` kanalına yazılır.
- Link koruması staff için kapalıdır; staff üyeler link paylaşabilir.
- **Video paylaşımı** — Staff (Founder/Moderator) bir TikTok, YouTube veya Twitch linki paylaştığında bot otomatik olarak `#new-videos` (video) veya `#live-alerts` (canlı yayın) kanalına embed ile duyurur ve ilgili bildirim rolünü (Video Alerts / Live Alerts) etiketler.
- **Hesap bağlama / otomatik paylaşım** — `/link_youtube <handle|URL|UC...>` ile YouTube kanalını bağla; bot son videoyu hemen paylaşır ve her 5 dakikada bir yeni yüklemeleri `#new-videos` kanalına otomatik atar. TikTok için resmi RSS yoktur; rss.app/feedspot/narro gibi bir servisten aldığın RSS URL'sini `/link_feed TikTok <url>` ile bağla. Bağlı hesapları `/links`, kaldırmak için `/unlink_feed <id>` kullan.

Ayarlar `bot.py` içindeki `PROTECT` sözlüğündedir.

## Kurulum

1. Python 3.10+ kur.
2. Bağımlılıkları kur:

   ```bash
   pip install -r requirements.txt
   ```

3. `.env.example` dosyasını `.env` olarak kopyala ve `DISCORD_TOKEN` değerini bot token'ınla doldur.
4. Discord Developer Portal > **Bot** sayfasında şu ayarları aç:
   - **SERVER MEMBERS INTENT**
   - **MESSAGE CONTENT INTENT**
5. Botu çalıştır:

   ```bash
   python main.py
   ```

   `main.py` sadece `bot.py` dosyasını başlatır. Wispbyte gibi paneller varsayılan olarak `main.py` arar, bu yüzden bu dosya vardır. `python bot.py` da çalışır.

### Wispbyte'da çalıştırma

1. Sunucuyu GitHub repo'ndan kur (Wispbyte `git pull` ile günceller).
2. Panelde **Startup / Variables** bölümüne `DISCORD_TOKEN` adında bir değişken ekle ve bot token'ını yaz. `.env` Git'e gitmediği için token'ı panele elle girmen gerekir. `PY_FILE` değeri `main.py` kalabilir.
3. Sunucuyu başlat.

6. Sunucuda `/setup_server` komutunu çalıştır (Administrator yetkisi gerekir).

## GitHub'a yükleme

`.env` dosyası `.gitignore` içinde, yani token GitHub'a gitmez.

```bash
git init
git add .
git commit -m "Initial commit"
git branch -M main
git remote add origin https://github.com/KULLANICI_ADIN/REPO_ADIN.git
git push -u origin main
```

## Güvenlik

Token'ı kimseyle paylaşma. Token sızarsa Discord Developer Portal > **Bot** > **Reset Token** ile sıfırla ve `.env` dosyasını güncelle.
