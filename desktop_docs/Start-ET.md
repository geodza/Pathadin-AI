# Pathadin Research 0.5.1 · Kiirjuhend

Windowsi kaasaskantava versiooni kasutamiseks paki ZIP-fail täielikult lahti ja käivita **Pathadin Workspace.exe**. Kaustad `app` ja `runtime` peavad jääma programmi kõrvale. Keele valimiseks vajuta ülaribal maakera ikooni ja vali **Eesti**.

## TestisAI Pyramid 9

Ava **Mudelid → Valmismudelid → TestisAI Pyramid 9** ja vajuta **Vali mudel**. Ava H&E preparaat ning kontrolli mõlema telje tegelikku kalibreeringut. Mudeli sisendi skaala 0,16 µm/piksel rakendub automaatselt. Liigu soovitud piirkonda, vajuta **Vali keskväli** ja käivita analüüs valitud piirkonnal. Tulemused kuvatakse viie rakuklassi kaupa lävendiga 0,36. Ainult mitteäriliseks uurimistööks. Kontrolli märgiseid käsitsi.

## Rakkude kontroll ja loendamine

1. Ava tulemus ja vajuta **Ctrl+Shift+E**. Rakugalerii näitab esmalt väiksema skooriga leide. Kinnita valitud rakud, muuda klassi või jäta need välja. Salvesta uus tulemus.
2. Vali algne V9 tulemus ühe terve ristkülikukujulise vaatevälja kohta (204,8 × 204,8 µm). Vajuta **Ctrl+Shift+T**. Kontrolli pakutud piirjooni. Kokkusulanud torukesed piiritle käsitsi. Vaatevälja serva ulatuvad osad on eraldi märgitud.
3. Vali soovitud rakutulemus ja vajuta **Ctrl+Shift+B**. Vali struktuurid ning ekspordi tabelid rakkude ja struktuuride kaupa. Kattuvatele aladele jäävad rakud loetakse eraldi. Muude kudede puhul kasuta oma ristkülikuid või hulknurki.
4. **Ctrl+Shift+L** avab kihtide halduri. **Ctrl+D** lisab järjehoidja. **Ctrl+K** otsib käske, preparaate, piirkondi, tulemusi ja järjehoidjaid. Salvesta vanema versiooni tööruum uue nimega.

## Esimene analüüs

1. Ava **Kogu** ja lisa preparaat. Vali vajadusel juhtumi tunnus. Metaandmete tabelisse saad lisada arvulisi väärtusi, teksti või valikuid.
2. Ava **Tööruum**. Kontrolli enne füüsiliste mõõtude kasutamist piksli suurust mõlemal teljel. Kui kalibreering puudub, sisesta ainult teadaolevad väärtused. Tee seda enne esimese tulemuse salvestamist.
3. Märgi ristkülik või joonista pliiatsiga piirkond. Ava **Juhitud mask**. Märgi vasaku hiirenupuga esiplaan ja parema nupuga taust. Paranda maski pintsliga ja salvesta uus tulemus.
4. Vali **Mudelid → Õpe → Õpeta maskide abil**. Märgi õppimiseks sobivad maskid. Kasuta kõigil väljadel sama esiplaani määratlust. Hoia kontrolliks eraldi juhtumid. Mudel õpib värvi ja kohaliku ümbruse põhjal.
5. Kasuta mudelit teisel ristkülikukujulisel väljal. Suurema ala jaoks vali **Analüüs → Kohalikud mudelid**. Kiirvaade toetab kuni 16 paani, analüüs kuni 4096 paani iga klassifitseerimis- või segmenteerimismudeli kohta ühel väljal.
6. Ava ülaribal nelja ruuduga menüü. **Maskide võrdlus** näitab kahe tulemuse erinevusi samas piirkonnas. **Morfoloogia** võimaldab valida objekti, kuvada selle mõõte ja otsida sarnase kujuga objekte teistelt väljadelt.

## Objektide loendamine suurel alal

Vali analüüsis automaatne segmenteerimine või värvilävi. Kalibreeritud pildi puhul on vähim pindala vaikimisi 20 µm². Vali oma uuringule sobiv väärtus ja kontrolli eelvaates sellele vastavat pikslite arvu. Kui kalibreering puudub, määra pindala algpildi pikslites. Loendamisel kasutatakse algset eraldusvõimet ja paanide piiril olevad objektid ühendatakse.

Kui varasema tulemuse juures on hoiatus pildi vähendamise kohta, ava sama ala, vali pindalaühik ja korda analüüsi. Kontrolli ka nullist suuremaid tulemusi. Morfomeetrias kasutatav salvestatud mask võib olla väiksema eraldusvõimega. [Loendamise juhend](Object-counting.md) · [QuPathi kontuuride import](QuPath-import.md)

## Töö salvestamine

**Ctrl+S** salvestab tööala faili laiendiga `.pathadin.json`. Fail sisaldab teid algsete piltideni. Säilita algfailid ja mudelid eraldi. Varasema tööala avamisel salvesta esmalt koopia uue nime all. Kui teine aken jõudis sama faili muuta, kasuta **Ctrl+Shift+S** ja vali uus nimi.

Töö toimub kohalikus arvutis. Kontrolli enne jagamist piltide, muutujate, pealkirjade ja eksporditud failide sisu. Andmed võivad sisaldada isikut tuvastavat teavet. Rakendus on ette nähtud teadustööks. Seda ei ole kliiniliseks kasutamiseks valideeritud.

[Põhijuhend inglise keeles](README.md) · [Mudelite treenimine](Pixel-training.md) · [Korduvkasutatavad töövood](Workflows.md)
