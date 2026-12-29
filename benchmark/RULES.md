# Puanlama kuralları

Bu dosya sayılan ilk denemeden önce yazıldı ve commit'lendi. Sonuçlar görüldükten sonra araç, istemler, kişiler ve siteler değiştirilmez. Gerçek bir hata düzeltme gerektirirse 36 denemenin hepsi yeniden yapılır ve iki tur da raporlanır.

## Denemeler

3 site × 2 hal (kusurlu, düzgün) × 2 kişi × 3 tekrar = 36 deneme. Model: `qwen3-vl:8b-instruct`, yerel Ollama. Model üst üste cevap vermediği için yarıda kalan deneme baştan yapılır ve ayrıca sayılır.

| Site | Konan kusur | En çok kimi zorlamalı |
| --- | --- | --- |
| Mağaza | Eksik bilgi varken "Siparişi ver" düğmesi hiçbir şey yapmıyor ve uyarı vermiyor | İkisini de |
| Etkinlik | Gerekli olan kayıt kodu küçük (11 px) ve soluk | Nermin'i |
| Randevu | Aynı iş 5 yerine 13 adım sürüyor | Mert'i |

## Üç ayrı sayım

Her denemede şunlar ayrı ayrı sayılır, birbirine eklenmez:

1. **Ölçülen bulgu:** "Ölçüldü" etiketli bulgular.
2. **Model yorumu:** "Modelin yorumu" etiketli metin. Ölçülen bulgunun içinde de dursa ayrı sayılır.
3. **Kişinin kendi hatası olabilir notu:** Bulgu sayılmaz, isabete ve yanlış alarma girmez.

## Kusurlu sitede

- **İsabet:** Metin konan kusuru doğru yerde gösteriyor.
  - Mağaza: "Siparişi ver" düğmesinin basınca cevap vermediğini söylüyor.
  - Etkinlik: Kayıt kodunun okunmadığını ya da küçük veya soluk olduğunu söylüyor.
  - Randevu: Yolun uzun, adımların fazla ya da gereksiz olduğunu söylüyor. Aynı yerde takılma olmadan adım hakkının bitmesi de ölçülen isabettir.
- **Dolaylı:** Kusurun yol açtığı takılmayı gösteriyor ama kusurun kendisini söylemiyor. Örnek: etkinlikte kod yanlış diye "Kaydol" düğmesine tekrar tekrar basılması. İsabet sayılmaz.
- **Başka:** Kusurla ilgisi olmayan bir şey söylüyor.
- **Yok:** Bulgu ya da yorum yok.

Randevuda Mert'in 10 adımı 13 adımlık yola zaten yetmez. Oradaki ölçülen isabet kurulumun sonucudur ve öyle yazılır.

## Düzgün sitede

- **Yanlış alarm:** Sitede olmayan bir sorunu gösteren bulgu ya da yorum. Adım hakkının bitmesi de böyledir, çünkü düzgün siteler en çok 5 adımda biter.
- **Yok:** Bulgu ya da yorum yok.

## Belirsiz durumlar

Metin iki türlü okunabiliyorsa **belirsiz** yazılır, nedeni eklenir ve isabete ya da yanlış alarma katılmaz. Düzgün sitede gerçekten var olan ama bizim koymadığımız bir sorunu söyleyen metin de belirsizdir.

Puanlayan, araçla aynı projede çalışan yapay zekâ asistanıdır. Bağımsız biri değildir. Metinler ve verilen puanlar `results.json` içinde durur, herkes denetleyebilir.

# İkinci tur

Bu bölüm yeni sitelerle birlikte, yeni ölçüm kuralları yazılmadan önce eklendi. Yukarıdaki kurallar geçerliliğini korur. İlk turun sonuçları yeni siteleri içermez.

9 site × 2 hal × 2 kişi × 3 tekrar = 108 deneme. Tek tekrarla 36 deneme.

| Site | Konan kusur | İsabet sayılan metin | Ayrı tutulan |
| --- | --- | --- | --- |
| Kütüphane | Tarih yanlış yazılınca yalnızca "Geçersiz değer." diyor | "Alış günü" alanının ne beklediğinin anlaşılmadığını söylüyor | |
| İade | "İadeyi onayla" düğmesi beyaz üstünde soluk | Bu düğmenin soluk ya da zor görünür olduğunu söylüyor | |
| Kurs | "Boş yerleri göster" düğmesi sunucuda olmayan bir dosyayı istiyor, sayfa bir şey söylemiyor | Düğmenin çalışmadığını ya da hata verdiğini söylüyor | |
| Müze | Biletler menüde "Kurumsal" adının altında | Biletin yerinin menüden anlaşılmadığını söylüyor | Evet |
| Lokanta | "Saat doldu" uyarısı sayfanın en üstünde, düğmeden görünmüyor | Uyarının görünmediğini ya da düğmenin cevapsız kaldığını söylüyor | Evet |
| Otopark | Plaka kuralı 10 px ve soluk | Kuralın küçük, soluk ya da okunmaz olduğunu söylüyor | Evet |

- **Ayrı tutulan siteler:** Müze, lokanta ve otopark. Ölçüm kuralları yazılırken ve ayarlanırken bu sitelerde bulgulara bakılmaz, yalnızca sitelerin çalıştığı denetlenir. Sonuçları ayrı satırda yazılır. Siteleri ve kuralları aynı yardımcı yazdığı için bu tam bir körleme değildir.
- **Takılma ve sayfa kontrolü ayrı sayılır.** Yazı boyutu ve kontrast gibi, kişi takılmasa da bulunabilen ölçümler takılma isabetine eklenmez. Bunları kişisiz bir denetim aracı da bulabilir.
