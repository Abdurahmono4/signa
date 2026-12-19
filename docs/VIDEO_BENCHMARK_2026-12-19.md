# Video yuklangandan MP4 tayyor bo‘lguncha

Windows, Ryzen 9 5900HX, CPU, Chrome va mahalliy Vite proksi orqali o‘lchandi.
Vaqt fayl tanlashdan oldin boshlandi va MP4 yuklash havolasi ko‘ringanda tugadi.
Faylni foydalanuvchi diskiga ko‘chirish vaqti kiritilmadi. Har bir kirish uchun bir martalik sinov.

| Kirish | Asl vaqt, s | Jami, s | MaDiS hisoblash, s (yuklash bilan) | 1920×1080 ichida asl tasvir |
|---|---:|---:|---:|---:|
| 640×360 | 3.61 | 86.115 | 65.010 | 1344×756 |
| 360×640 | 2.87 | 34.811 | 24.824 | 608×1080 |
| 480×640 | 2.95 | 35.054 | 24.946 | 810×1080 |
| 480×480 | 2.31 | 33.976 | 24.486 | 1080×1080 |

Birinchi sinovda modelni yuklash 41.567 s oldi. Qolgan uch sinovda model xotirada qoldi.
Videolar matni turlicha. Jadval tomonlar nisbati tezlikka sabab bo‘lganini anglatmaydi.
Boshqa hisoblash jarayonlari to‘xtatilmadi. 5 s maqsadga erishilmadi.

## Takrorlash usuli

1. Windows SAPI.SpVoice standart inglizcha ovozi bilan quyidagi gaplarni tartibda WAV qilib saqlang.
   - Please open the red notebook and turn to page nine.
   - Today we are going to make a cup of tea.
   - Wash your hands before you start cooking.
   - Now put the book on the table.
2. FFmpeg orqali o‘lchamni jadvalga moslab sinov videolarini yarating.

```sh
ffmpeg -f lavfi -i testsrc2=size=640x360:rate=30 -i speech.wav -vf drawbox=x=0:y=0:w=iw:h=ih:color=yellow:t=6 -shortest -c:v libx264 -preset veryfast -c:a aac sample.mp4
```

3. Oldingi natijalar bo‘lmagan alohida saqlash papkasida serverni ishga tushiring. Chrome orqali har safar yangi sahifa oching.
   Playwright orqali .drop input elementiga fayl berishdan oldin performance.now() ni yozib oling.
   Natija uchun yuklash havolasi ko‘ringanda farqni o‘lchang. Serverning inference.log faylidagi completed yozuvini tekshiring.
4. MP4 faylining birinchi kadridagi chap 1344 piksel ichida sariq chegara o‘lchamini tekshiring.
   Namunada R va G 190 dan yuqori, B 65 dan past piksellar olindi. Har bir natijada avatar va subtitr ham ko‘rildi.
   Bu tekshiruv ASL mazmunini yoki barcha qurilmalar tezligini baholamaydi.
