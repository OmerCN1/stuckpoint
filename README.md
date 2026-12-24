# Stuckpoint

Stuckpoint, yapay kişilere siteni gerçek bir tarayıcıda denetir ve nerede takıldıklarını gösterir. Siteyi yayınlamadan önce kendi bilgisayarında çalıştırırsın. Ücretsizdir; varsayılan modelde ekran görüntüleri bilgisayarından çıkmaz.

- **Nermin**, 68 yaşında ve az görüyor. Ekranı bulanık görür, 20 adım hakkı var.
- **Mert**, aceleci bir öğrenci. 10 adım hakkı var.

Görevin bitip bitmediğine model değil araç karar verir: yazdığın başarı işaretini sayfada arar. Bu kişiler gerçek insanların yerini tutmaz.

## Kurulum

[uv](https://docs.astral.sh/uv/) ve [Ollama](https://ollama.com) gerekir.

```bash
uv run playwright install chromium
```

```bash
ollama pull qwen3-vl:8b-instruct
```

## Başlatma

```bash
uv run stuckpoint
```

Ekran `http://127.0.0.1:8765` adresinde açılır. Denemeler `runs/` klasöründe durur.

Araç yalnızca kendi siten ya da denemeye iznin olan siteler içindir. Kişiler girdiğin sitenin adresinde kalır ve kişisel alanlara yalnızca sahte bilgi yazar.

## Başka bir model

`stuckpoint.example.toml` dosyasını `stuckpoint.local.toml` adıyla kopyala ve düzenle. Git bu dosyayı eklemez. Gemini ve OpenAI bağlantısı yazıldı ama henüz gerçek anahtarla test edilmedi. Dış bir model seçersen ekran görüntüleri o şirkete gider.

## Testler

```bash
uv run pytest
```

Testler kaydedilmiş model cevaplarıyla çalışır, model gerekmez.
