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

Tadqiqot oynasi birinchi navbatda barcha train videolari qamrovi tekshirilgan tajribani ko‘rsatadi. U mavjud bo‘lmaganda avvalgi tanlov ishlaydi. Avvalgi variantga nisbatan tahrir masofasi kamayib, uzunlik xatosi oshmasa tanlanadi. Solishtirish uchun har bir variant yonida sampling_validation.json bo‘lishi kerak. Asosiy GRU papkasi runs/attention-1797693831602417400, birinchi RGB varianti runs/rgb-attention-1798017704346898000. Yangi kompyuterga ko‘chirishda vaznlarni va tajriba hisobotlarini alohida ko‘chiring yoki yo‘llarni yangi tajriba nomlariga moslang.

## Barcha yaroqli train videolari bilan tajriba

Ikki arxivda 62 212 ta MP4 mavjud. Takroriy CRC tekshiruvi bitta old kamera faylini tikladi. Har bir rakursni qayta sanash natijasi quyida keltirilgan.

| Kamera | Fayl | Yaroqli | CRC xatosi | Video oqimisiz | Bir kadrli |
|---|---:|---:|---:|---:|---:|
| Old | 31 047 | 31 041 | 5 | 0 | 1 |
| Yon | 31 165 | 31 095 | 1 | 69 | 0 |

31 040 ta jumla ikkala rakursda, 56 tasi yagona yaroqli rakursda mavjud. 69 ta jumlada ikkala tomonda ham ishlatish mumkin bo‘lgan video yo‘q. 118 ta yo‘q old kamera fayli video soniga qo‘shilmagan. 30 684 jumla uchun harakat tokenlari mavjud. Qolgan 412 jumla matn enkoderini video faolligi orqali o‘qitadi.

Qisqa kliplarda qadam 1–3 kadrgacha kamayadi. Yorqinlik farqi 4/qadam ga ko‘paytiriladi. Bu taxminiy masshtablash juda qisqa videolarda xatoni oshirishi mumkin. Bir dona farqdan olingan standart og‘ish nol. Bo‘sh yoki bitta kadrli oqimlardan sun’iy harakat yaratilmaydi. Ushbu eksperiment kadrlar farqidan olingan 32 qiymatni har bir kamera uchun yordamchi maqsad sifatida ishlatadi. Model barcha piksellardan barmoq koordinatalarini mustaqil topishni o‘rganmaydi.

### Qayta bajarish

Avval token keshi, paired_rgb/val.jsonl, train.jsonl va extra.jsonl mavjudligini tekshiring. Mahalliy muhitdagi o‘qitish ishlari uchun loyiha Python muhitida PyAV, $py muhitida PyTorch kerak. Birinchi buyruqlar hali qayta ishlanmagan fayllarni o‘qiydi. complete_views_v2 katalogi mavjud bo‘lsa eski natijaga tegilmaydi. Yangi ma’lumotlar uchun alohida tajriba katalogidan foydalaning.

~~~powershell
Set-Location D:\SignBridge-UZ\research\token_data_v2
$av = "..\..\.venv\Scripts\python.exe"
$py = "$modelRoot\runtime\.venv\Scripts\python.exe"
& $py -B check_rgb_masks.py
& $py -B check_rgb_training.py
& $av -B adaptive_views.py
& $av -B assemble_rgb.py $py
& $py -B after_rgb.py
& $py -B verify_training.py
& $py -B compare_attention.py
~~~

Asosiy tekshiruvlar paired_rgb/complete_views_v2/summary.json va excluded.json ichida. Har bir davrning coverage-N.json fayli kamera belgilari va jumla identifikatorlarini saqlaydi. verify_training.py ularni ZIP tarkibi va rad etilgan yozuvlar bilan solishtiradi. Har bir kamera bir davrda aynan bir marta hisobga olinishi kerak. Yakuniy tekshiruv verified_coverage.json ga yoziladi. compare_attention.py 256 ta validation jumlasini 102 ta manba videosi bo‘yicha guruhlab, 5 000 marta qayta tanlaydi. Bir seed bo‘yicha hisoblangan interval yangi o‘qitishlardagi o‘zgaruvchanlikni ifodalamaydi.

254 ta yaroqli ikki rakursli validation namunada alohida faollik modellari RMSE ko‘rsatkichlari quyidagicha. Kichik qiymat afzal.

| Maqsad | O‘rtacha qiymat | Neyron tarmoq |
|---|---:|---:|
| Old kamera | 2,32454 | 2,32851 |
| Yon kamera | 1,49403 | 1,48546 |
| Ikkala kamera | 1,95399 | 1,94767 |

Old kamera bo‘yicha o‘rtacha qiymat kuchliroq chiqdi. Bu natijalar avatar tarjimasi to‘g‘riligini o‘lchamaydi.

### Uch davr yakuni

Mahalliy tajriba runs/rgb-attention-1798029175275320100 papkasida. Uchala davrda 31 096 jumlaga tegishli 62 136 kamera yozuvi ishlatilgani verify_training.py orqali ZIP ro‘yxati bilan tasdiqlandi. Kadrlar oldindan hisoblangan xususiyatlar ko‘rinishida qatnashdi. Eski ketma-ket skaner jurnali faqat bitta jarayonni ko‘rsatadi. Yakuniy to‘plam ikkala skaner yozuvlarini klip identifikatori bo‘yicha birlashtiradi. SHA-256 qiymati 0c040f457bd2f33d007c25c1f17ef4e2f63fb51a4dbda18d07f829be726e7800 bo‘lgan best.pt fayli tanlandi.

| Davr | Train loss | Validation loss | Greedy tahrir xatosi |
|---|---:|---:|---:|
| 1 | 4,44461 | 4,74430 | 1,14052 |
| 2 | 4,10111 | 4,72584 | 1,14515 |
| 3 | 4,02056 | 4,67534 | 1,10685 |

Train loss ustuni token va uzunlik yo‘qotishini bildiradi. RGB yordamchi yo‘qotishlari epochs.json ichida alohida. Uch davrning o‘qitish va validation vaqti 178,24 soniya. Video xususiyatlarini ajratish bunga kirmaydi.

Bir xil kalibrlangan tanlashda tahrir xatosi RGB ishlatilmagan modelda 1,10963, qisman RGB modelida 1,10440, to‘liq RGB modelida 1,09040. Davomiylik xatosi mos ravishda 8,43359, 8,25781 va 8,30078 token. Shu sabab oldingi ikkala mezonga asoslangan avtomatik tanlov qisman RGB modelini saqlaydi. Tadqiqot ko‘rigi esa qamrovi tekshirilgan to‘liq modelni namoyish qiladi. Asosiy video eksporti o‘zgarishsiz.

RGB ishlatilmagan variantga nisbatan 102 manba bo‘yicha o‘rtacha tahrir xatosi kamayishining 95 foizli bootstrap oralig‘i 0,01373–0,02970. Uzunlikdagi farq oralig‘i −0,00965 dan 0,49061 gacha. Bu validationdagi izlanish natijasi. Test ajratmasi ishlatilmadi. Semantik moslik hali baholanmagan.

## Asosiy video eksportiga ulanish

Server ishga tushganda tekshirilgan attention.done, verified_coverage.json va vaznlar topilsa, inglizcha video uchun mahalliy GRU va CNN ishlatiladi. SIGNBRIDGE_LOCAL_GRU=0 bilan eski MaDiS rejimini ochish mumkin. Mahalliy vaznlar tekshiruvdan o‘tmasa tizim xabar beradi. Asosiy xizmatni yangilash uchun serverni qayta ishga tushirish kerak. Oddiy start.bat 5174 va 8001 portlarini ishlatadi. Ixtiyoriy SIGNBRIDGE_ROLLING_UPGRADE=1 faqat avvalgi server ishlab turganda yangilangan mahalliy APIga vaqtincha o‘tishga xizmat qiladi. 8015 portdagi jarayon dastlabki serverning bazasi va skaneridan foydalanadi. Alohida QA portlari 5175 va 8014.

Bitta videoning barcha iboralari uchun vaznlar bir marta yuklanadi. Og‘iz va yuz xususiyatlari filtrlanmaydi. Kichik keskin teskari burilishlar bilak va barmoqlarda chegaralangan holda yumshatiladi. Ketma-ket bir yo‘nalishdagi harakat, statik poza, katta burilish va boshlanish/tugash kadrlari saqlanadi. Kesh kaliti model vaznlari va harakat kodiga bog‘liq. Lug‘atda yo‘q so‘z qatnashgan ibora subtitrda qoladi. Barcha iboralar rad etilsa avatar ijrosi berilmaydi.

~~~powershell
& $py -B check_video_hands.py
~~~

256 validation klipida etalon tokenlar mahalliy CNN yordamida dekodlandi. Barmoq burchak komponentlarining o‘rtacha uchinchi chekli farq normasi 0,09367 dan 0,08391 ga kamaydi. Birinchi farq ham 6,97 foiz kichraydi. Bu yumshatish ta’sirini bildiradi. Juda qisqa mazmunli harakat ham yumshashi mumkin. ASL tushunarliligi bo‘yicha xulosa uchun ekspert sinovi kerak.

Brauzer orqali ikki alohida MP4 yuklandi. Asosiy sahifa 2,239 s va 4,049 s kirishlarga H.264 va AAC formatida 1920×1080 video qaytardi. Har ikki faylda ham bitta ibora generatsiya qilindi. Tekshirilgan model local-gru-20824ccb8d6f9b66. Sinov qisqa inglizcha kliplar bilan chegaralangan.
