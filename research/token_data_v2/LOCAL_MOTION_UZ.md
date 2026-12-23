# SignBridge UZ mahalliy harakat modeli

## Tajriba chegarasi

Inglizcha matnni attention GRU uch oqimga aylantiradi. Tana uchun 96, har bir qo‘l uchun 192 ta token turi bor. Temporal CNN har qadamga 4 ta kadr beradi. Har kadrda tana uchun 30, qo‘llar uchun 45 tadan, jag‘ va yuz uchun 13 ta qiymat bor. Ijro tezligi 24 kadr/s.

Matn modeli 30 684 ta How2Sign matn va tayyor harakat tokeni juftligida o‘qitiladi. CNN MaDiS dekoderlari yordamida hosil qilingan pozalarni o‘rganadi. Mahalliy generatsiyada faqat GRU va CNN vaznlari ishlaydi. O‘qitishdagi tayyor tokenlar va o‘qituvchi modelga bog‘liqlikni dissertatsiyada ko‘rsatish kerak.

## Video ma’lumotlari

Har to‘rtinchi kadrdan yorqinlik farqi 4×4 hududda hisoblanadi. Har tomondan o‘rtacha va standart og‘ish bilan 32 tadan qiymat olinadi. RGB yordamchi vazifasi shu o‘lchovlarni matn kodidan bashorat qilishni o‘rgatadi. Piksel o‘zgarishi qo‘lning aniq 3D koordinatasi yoki ASL ma’nosini bermaydi.

- Oddiy tajribada faqat token va davomiylik yo‘qotishi ishlatiladi.
- --rgb mavjud ikki kamerali namunalarda yordamchi MSE ni 0,1 vazn bilan qo‘shadi. matched.json ishlatilgan juftliklarni saqlaydi.
- --rgb --complete ikkala kamera bo‘yicha tekshiruv tugashini talab qiladi. all_views.json har namunaning mavjud kameralarini ko‘rsatadi. Yo‘q kamera yo‘qotish hisobiga kirmaydi. Tokeni yo‘q yaroqli videolar faqat yordamchi vazifada matn enkoderini o‘qitadi.
- after_rgb.py ikki kamera bo‘yicha tiklash natijalarini kutadi. Keyin to‘liq tajriba va validation bajariladi. Muvaffaqiyatdan so‘ng paired_rgb/attention.done ichida tajriba katalogi yoziladi. Kompyuter o‘chirilsa fon jarayonlarini qayta ishga tushirish kerak.

## Mahalliy ishga tushirish

PowerShell uchun $modelRoot ni MaDiS assets, source va runtime joylashgan papkaga belgilang. Ushbu buyruqlar mavjud tekshirilgan kesh va pilot manifestini talab qiladi. Vaznlar va datasetlar Git orqali uzatilmaydi.

~~~powershell
Set-Location D:\SignBridge-UZ\research\token_data_v2
$py = "$modelRoot\runtime\.venv\Scripts\python.exe"
$ck = "runs/attention-1797693831602417400/best.pt"
& $py -B attention_run.py --rgb --smoke-only
& $py -B attention_run.py --rgb
& $py -B after_rgb.py
~~~

Pilotni noldan olish uchun avval pose_targets.py $modelRoot va local_decoder.py ni shu Python bilan bajaring. Mavjud to‘liq tajriba davomida pilot vaznlarini o‘zgartirmang. full_decoder.py har 16 to‘plamda last.pt saqlaydi va uzilganda o‘sha joydan davom etadi.

~~~powershell
& $py -B full_decoder.py $modelRoot
& $py -B hand_validation.py
& $py -B generate_local.py --checkpoint $ck --evaluate --text "Today we are going to make a cup of tea."
~~~

Natija papkasi konsolda ko‘rsatiladi. Tanlangan GRU yoniga sampling_validation.json yoziladi. --decoder orqali muayyan CNN ni solishtirish mumkin. Avtomatik tanlovda to‘liq CNN ning vaznlari, pilot xeshi va 256 validation namunadagi MSE tekshiriladi. Faqat pilot va o‘rtacha qiymatdan past MSE bo‘lsa tadqiqot ko‘rigida ishlatiladi.

## Baholash

Validationdagi 256 jumlada tokenlarni deterministik tanlash takrorlanishga olib keldi. Tana, chap va o‘ng qo‘l uchun 0,66, 0,73 va 0,62 haroratlar shu validationda tanlandi. Seed 1729. Tahrir masofasi etalon uzunligiga bo‘linadi va 1 dan oshishi mumkin. Ko‘rsatkichlarni test natijasi sifatida keltirmang. Test to‘plami ochilmaydi. Ijrochilar bo‘yicha ajratish mustaqil tasdiqlanmagan.

hand_validation.py 32 ta validation klipida etalon tokenlardan hosil qilingan qo‘l burchaklari, birinchi va ikkinchi kadr farqlari xatosini hisoblaydi. U matn tarjimasini baholamaydi. ASL biladigan ishtirokchilar bilan matnsiz tushunarlilik tekshiruvi zarur.

Mahalliy ko‘rik http://127.0.0.1:5174/?tools=1&view=avatar orqali ochiladi. Asosiy video eksporti o‘zgarmagan.

## Mahalliy o‘lchovlar

Dekoder 384 namunali pilotdan boshlab barcha 30 684 tokenli misol ustidan bir marta o‘tdi. 256 validation namunada standartlashtirilgan MSE o‘rtacha poza uchun 0,88496, pilotda 0,48118, yakunda 0,34668 chiqdi. 32 ta pilot validation misolida chap qo‘l burchak komponentlari RMSE 0,14134 dan 0,11453 ga, o‘ng qo‘lniki 0,13939 dan 0,11274 ga kamaydi. Bular o‘qituvchi dekoderga nisbatan hisoblangan.

Dastlabki RGB tajribasida 30 684 matn va token juftligi, ulardan 15 782 tasida qo‘shimcha ikki kamerali MSE qo‘llandi. Uch davrdan keyin validationdagi kalibrlangan tahrir masofasi 1,10963 dan 1,10440 ga, uzunlik MAE 8,43359 dan 8,25781 tokenga o‘zgardi. Bu bitta seed va qayta ishlatilgan validation natijasi. Modelning ishora ma’nosini yetkazishi noma’lum.

Tadqiqot oynasi ayni manifest va 256 validation misolida sinovdan o‘tgan RGB variantlarni ko‘radi. Avvalgi variantga nisbatan tahrir masofasi kamayib, uzunlik xatosi oshmasa tanlanadi. Solishtirish uchun har bir variant yonida sampling_validation.json bo‘lishi kerak. Asosiy GRU papkasi runs/attention-1797693831602417400, birinchi RGB varianti runs/rgb-attention-1798017704346898000. Yangi kompyuterga ko‘chirishda vaznlarni va tajriba hisobotlarini alohida ko‘chiring yoki yo‘llarni yangi tajriba nomlariga moslang.
