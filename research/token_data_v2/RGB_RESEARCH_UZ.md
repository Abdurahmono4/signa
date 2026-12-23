# Matndan video harakati faolligini bashorat qilish

Tajriba alohida ishlaydi. MaDiS platformada saqlangan. Ushbu model tayyor vazn yoki token yorliqlarini ishlatmaydi. Namuna tanlash avvalgi token manifesti bilan cheklangan. Model vaqt ketma-ketligi yoki ASL tarjimasi yaratmaydi.

Har ikkala rakursda har to‘rtinchi kadr 48×32 kulrang tasvirga keltiriladi. 16 hududda ketma-ket tanlangan kadrlardagi mutlaq farqning o‘rtacha qiymati va standart og‘ishi jami 64 ko‘rsatkich beradi. Ko‘rsatkichlarga fon, kamera va yoritish ham ta’sir qiladi. Matn vektorlarining o‘rtachasi hamda ikki chiziqli qatlam ishlatiladi. So‘z tartibi hisobga olinmaydi.

## Oraliq natija

runs/rgb-snapshot-1798014817386097300 papkasida 13 684 train va 254 validation, 102 validation manbasi. 10 davrdan 3-davr saqlandi. RMSE o‘rtacha qiymat uchun 1.954824, Ridge uchun 1.951589, neyron tarmoq uchun 1.941123. Manbalarga teng vazn berilganda Ridge va neyron tarmoq orasidagi RMSE farqining 95% bootstrap oralig‘i −0.00654 dan 0.02650 gacha. 5000 qayta tanlash, seed 1729. Model tanlash va hisobot bir xil validation asosida. Test ochilmagan. Tarjimon shaxsi bo‘yicha mustaqillik tasdiqlanmagan.

## Qayta boshlash

Faqat oldingi jarayon to‘xtaganida shu katalogdan PowerShell orqali ishga tushiring. Eski parallel_rgb.py bilan bir vaqtda ishlatmang.

    $ml="$env:USERPROFILE/Documents/Codex/2026-10-16/ya/outputs/signa/backend/models/MaDiS/runtime/.venv/Scripts/python.exe"
    ..\..\.venv\Scripts\python.exe -B resume_all.py $ml

Jarayon tugaganda runs/rgb-complete-* papkasida result.json, best.pt, epochs.json, ids.json va comparison.json yaratiladi. Shikastlangan juftliklar chiqarib tashlanadi. Jurnaldagi noyob IDlar sanaladi. RGB arxivlari o‘zgarsa eski keshni ishlatmang.

## To‘liq tajribani davom ettirish

Avval extra_views.py yordamida realigned train CSV dagi token ro‘yxatidan tashqarida qolgan yozuvlarni tayyorlang. Keyin resume_all.py ishga tushiriladi. Ikkala jarayon alohida jurnallar bilan ishlaydi. Qo‘shimcha yozuvlar asosiy keshdan oldin tugashi kerak. Agar to‘liqlik tekshiruvi o‘tmasa, ikkala kesh tayyor bo‘lgach resume_all.py ni qayta ishga tushiring.

    ..\..\.venv\Scripts\python.exe -B extra_views.py

Har bir rakurs va ikkala rakurs uchun alohida modellar mos ravishda 32, 32 va 64 ko‘rsatkichni bashorat qiladi. Bir kamera buzilganida ikkinchisi qayta tekshiriladi. Keshlar, mahalliy manifest, checks.json va arxiv tekshiruvlari repozitoriyga kiritilmagan. Ular o‘qitish uchun kerak. Asosiy video tarjimoni MaDiS bo‘lib qoladi.
