# Stuckpoint tasarımı

Dec 24, 2026 · @Ömer Ünlü · Onaylandı (2026-12-24)

## Kısaca

Stuckpoint, yapay kişilere siteni gerçek bir tarayıcıda denetir ve nerede takıldıklarını gösterir. Siteyi yayınlamadan hemen önce kendi bilgisayarında çalıştırırsın. Bulguları okur, düzeltir ve yeniden denersin.

İlk sürümde iki kişi, tek görev ve tarayıcıda açılan yerel bir ekran var. Kullanması ücretsiz.

## Senin verdiğin kararlar

| Konu | Karar |
| --- | --- |
| Görev bitti mi? | Başarı işaretini sen yazarsın, araç sayfada arar |
| Kişiler | Nermin ve Mert. Lena sonraya kalıyor |
| Kullanım | Tarayıcıda açılan yerel ekran |
| Ölçüm | Bilerek kusur konan 3 küçük site |

Belgenin geri kalanı benim önerim. Onayın bunları da kapsar, istemediğini değiştirebiliriz.

## Nasıl kullanılır

1. Formu doldurursun: site adresi, görev (“1 mavi kupa sipariş et”) ve başarı işareti (“Siparişiniz alındı” yazısı ya da bir adres).
2. Nermin ve Mert siteyi sırayla dener. Ekranda tarayıcı görüntüsünü ve o anki düşüncelerini izlersin.
3. İkisi bitince denemeleri yan yana oynatır, bulguları okursun.
4. Siteyi düzeltir, aynı görevi tek düğmeyle yeniden çalıştırırsın.

Kişiler sırayla çalışır, çünkü bilgisayarında aynı anda tek model rahat çalışır.

## Yapay kişiler

| Kişi | Kim | Aracın uyguladığı sınır |
| --- | --- | --- |
| Nermin | 68 yaşında, az görüyor | Model ekran görüntüsünü bulanıklaştırılmış olarak alır |
| Mert | Aceleci öğrenci | Adım hakkı Nermin’inkinden azdır |

Sınırları modelden rica etmiyoruz, araç uyguluyor. Başlangıç değerleri Mert için 10, Nermin için 20 adım. Bulanıklık derecesini ve adım sayılarını ilk denemelerde ayarlayacağız.

Bu kişiler gerçek insanların yerini tutmaz. Rapor bunu açıkça yazacak.

## Neye araç, neye model karar verir

10 turluk denemede model her turda ödeme sayfasına ulaştı, ama siparişi yalnızca 3 turda tamamladı. Başarısız 7 turun hepsinde “tamamladım” dedi. Bu yüzden ölçülebilen her şeye araç karar verir.

| Araç ölçer | Model anlatır |
| --- | --- |
| Başarı işareti sayfada çıktı mı? | Şu an ne görüyor, ne düşünüyor? |
| Tıklamadan sonra sayfa değişti mi? | Neye tıklamak ya da ne yazmak istiyor? |
| Aynı yere kaç kez basıldı? | Neden zorlandı? |
| Adım hakkı bitti mi? | Ne düzeltilebilir? |

Başarı işareti görev başlamadan önce de sayfada varsa araç uyarır ve başka bir işaret ister.

## Bulgular

Her bulguda ekran görüntüsü, kişinin o anki düşüncesi, sorunun yeri ve bir düzeltme önerisi olur. Üstünde iki etiketten biri yazar:

- **Ölçüldü:** Aracın kendisinin gördüğü sorun. Örnek: “Siparişi tamamla düğmesine 3 kez basıldı, sayfa hiç değişmedi.”
- **Modelin yorumu:** Yalnızca modelin söylediği sorun. Yanlış olabilir.

Kişi bitirdiğini söylüyor ama başarı işareti yoksa bu da ölçülmüş bir bulgudur.

## Model seçimi

Varsayılan model Ollama’daki `qwen3-vl:8b`. Ücretsizdir ve ekran görüntüleri bilgisayarından çıkmaz.

İstersen kendi API anahtarını bağlarsın. [Ollama](https://docs.ollama.com/api/openai-compatibility) ve [Gemini](https://ai.google.dev/gemini-api/docs/openai), OpenAI ile aynı istek biçimini görüntüyle birlikte destekliyor. Bu yüzden tek bağlantı kodu üçüne de yetmeli. Claude’u sonraya bırakıyorum.

- Anahtar yalnızca bilgisayarındaki, Git’e eklenmeyen bir dosyada durur.
- Dış bir model seçilince araç, ekran görüntülerinin o şirkete gideceğini söyler.
- Denemediğimiz modellerin yanında “test edilmedi” yazar.

Denemede bir adım ortanca 15 saniye sürdü. Uzun düşünmeyen [`qwen3-vl:8b-instruct`](https://ollama.com/library/qwen3-vl:8b-instruct) sürümünü ilk iş olarak deneyeceğim. Daha hızlıysa ve en az o kadar iyi geziyorsa varsayılanı değiştirmeyi önereceğim.

## İsabet ölçümü

Üç küçük site yapacağım. Her birinin bir kusurlu, bir de düzgün hali olacak.

| Site | Bilerek konan kusur | En çok kimi zorlamalı |
| --- | --- | --- |
| Mağaza | Eksik bilgi varken düğme uyarı vermeden çalışmıyor | İkisini de |
| Etkinlik kaydı | Önemli bilgi soluk ve küçük yazılmış | Nermin’i |
| Randevu | Gereksiz uzun ve dolambaçlı adımlar | Mert’i |

- **İsabet:** Rapor, kusurlu sitede konan kusuru doğru yerde gösterdi.
- **Yanlış alarm:** Rapor, düzgün sitede olmayan bir sorun gösterdi.

Her kişi her hali 3 kez denerse toplam 36 tur eder. Tur başına 5 dakikayla yaklaşık 3 saat sürer. Sonuçları kötü çıksa da README’ye yazarız.

Üç site genel bir başarı iddiası için azdır. 10 site ve 5 arkadaşınla karşılaştırma sonraki aşamadır.

## Teknik yapı

- **Dil:** Python. Yerel sunucu için FastAPI, tarayıcı için Playwright.
- **Ekran:** FastAPI’nin sunduğu sade bir HTML ve JavaScript sayfası.
- **Kayıt:** Her deneme kendi klasöründe durur: ekran görüntüleri ve adımların yazıldığı bir JSON dosyası.
- **Testler:** Kaydedilmiş model cevaplarıyla çalışır. Böylece GitHub’da ücretsiz ve modelsiz koşar.

Kod dört parçaya ayrılır: tarayıcıyı süren, modele soran, ölçümleri yapan ve ekranı gösteren.

## Güvenlik sınırları

- Kişiler yalnızca girdiğin sitenin adresinde kalır, başka siteye geçemez.
- Formlara yalnızca sahte bilgi yazılır.
- Araç yalnızca kendi siten ya da denemeye iznin olan siteler içindir.

## İlk sürümde olmayanlar

- Lena ve başka kişiler
- Giriş yapılması gereken siteler ve gerçek ödeme
- Arkadaşlarla karşılaştırma
- Herkese açık tanıtım sayfası

## Yapım sırası

1. `qwen3-vl:8b-instruct` sürümünü mevcut deneme sitesinde karşılaştır.
2. Tarayıcıyı süren ve ölçüm yapan kısmı testleriyle yaz.
3. Nermin ve Mert’i ekle, sınırlarını ayarla.
4. Yerel ekranı ve raporu yap.
5. Üç siteyi kur, 36 turu çalıştır, sonuçları yaz.
6. Kendi sitelerinden birinde dene (BudgetAssist ya da GDG sitesi).

Deneme klasöründeki kod ürüne taşınmaz.

## Benzer projeler

Fikir yeni değil. [UXAgent](https://arxiv.org/abs/2504.09407) ve ux-validate benzer işler yapıyor, README’de ikisini de anacağız. Stuckpoint’in farkı, ölçülen sorunu modelin yorumundan ayırması ve kendi isabetini yayınlaması olacak.
